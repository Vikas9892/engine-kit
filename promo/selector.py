"""Selector: the only place the model is used. It ranks pre-vetted candidates and writes rationales.

Every reply is parsed and checked. A bad reply is retried once with the error; after that the code falls back
(visibility order for picking, a template for rationales) and leaves a flag saying so. Nothing unchecked passes.
"""
from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Callable

from . import llm_provider, prompts
from .candidates import Candidate
from .constants import FALLBACK_PRIORITY, GUARANTEED_ORDER_OFFERS, PLATFORMS, RATIONALE_MAX_CHARS
from .describe import Describer
from .models import Flag, PromoRecommendation

ChatFn = Callable[[str, list], tuple]
AMOUNT = r"(\d[\d,]*(?:\.\d+)?)"   # must start with a digit: "Rs, " is not an amount
MONEY = re.compile(rf"(?:₹|Rs\.?|INR)\s*{AMOUNT}|{AMOUNT}\s*(?:rupees|/-)", re.I)
NUMBER = re.compile(r"\d+(?:\.\d+)?")


def parse_json(text: str) -> dict:
    """The outermost {...} in the reply; tolerates code fences and chatter around it."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in reply")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("reply is not a JSON object")
    return data


def amounts(text: str) -> list[float]:
    """Rupee amounts written in `text` (₹50, Rs 50, 50 rupees)."""
    return [float((a or b).replace(",", "")) for a, b in MONEY.findall(text)]


def unknown_money(text: str, facts: str) -> list[str]:
    """Rupee amounts in `text` that do not appear (±₹1) in `facts`: the model doing its own arithmetic."""
    known = [float(n) for n in NUMBER.findall(facts.replace(",", ""))]
    return [f"₹{v:g}" for v in amounts(text) if not any(abs(v - k) <= 1 for k in known)]


def order_level_first(ranked: list[Candidate], cands: list[Candidate]) -> list[Candidate]:
    """Put one order-level offer per app at the front: the model's highest-ranked one, else the most visible.
    The rest keep the model's order; dish discounts that clash get softened by the stacking step, not the offer."""
    front = []
    for plat in PLATFORMS:
        pool = [c for c in cands if c.best.promo_code in GUARANTEED_ORDER_OFFERS and c.best.platforms == [plat]]
        if pool:
            picked = [c for c in ranked if any(c is p for p in pool)]
            front.append(picked[0] if picked else max(pool, key=lambda c: c.visibility))
    return front + [c for c in ranked if not any(c is f for f in front)]


class Selector:
    def __init__(self, describer: Describer, chat: ChatFn = llm_provider.chat) -> None:
        self.d, self.chat = describer, chat
        self.flags: list[Flag] = []

    def _ask(self, system: str, user: str, check: Callable[[dict], list[str]]) -> tuple[dict, list[str], str]:
        """Up to two attempts. Returns (last parsed reply or {}, remaining errors, provider)."""
        messages = [{"role": "user", "content": user}]
        data, errors, provider = {}, ["no reply"], "none"
        for _ in range(2):
            resp, provider = self.chat(system, messages)
            try:
                data = parse_json(resp.text)
                errors = check(data)
            except ValueError as e:   # json.JSONDecodeError is a ValueError
                data, errors = {}, [f"unparseable reply: {e}"]
            if not errors:
                break
            messages += [{"role": "assistant", "content": resp.text or "(empty)"},
                         {"role": "user", "content": prompts.RETRY.format(error="; ".join(errors[:5]))}]
        return data, errors, provider

    def _flag(self, step: str, provider: str, errors: list[str]) -> None:
        self.flags.append(Flag("", "other", f"Model reply for {step} rejected after retry ({provider}): "
                                           f"{'; '.join(errors[:3])}. Used the code's fallback instead."))

    # --- step 1: rank candidates ---
    def pick(self, cands: list[Candidate], standalone: dict[str, PromoRecommendation], flags: list[Flag]) -> list[Candidate]:
        if not cands:   # nothing safe today: no point asking the model
            return []
        by_id = {c.id: c for c in cands}
        table = "\n".join(f"{c.id} | {self.d.headline(c.best)} | ₹{standalone[c.id].worst_case_margin_inr or 0:.0f} "
                          f"| {c.visibility}" + (f" | {c.note}" if c.note else "") for c in cands)
        flag_text = "\n".join(f"- {f.kind} {f.item_id}: {f.detail}" for f in flags) or "- none"

        def check(data: dict) -> list[str]:
            ids = data.get("choices")
            if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
                return ["'choices' must be a non-empty list of candidate ids"]
            data["choices"] = ids = [i.strip().upper() for i in ids]   # "c3 " is still C3
            return [f"unknown id {i!r}" for i in ids if i not in by_id]

        data, errors, provider = self._ask(prompts.PICK_SYSTEM, prompts.PICK_USER.format(
            date=self.d.date, table=table, flags=flag_text), check)
        if errors:
            self._flag("choosing promos", provider, errors)
            return sorted(cands, key=lambda c: (FALLBACK_PRIORITY.index(c.best.promo_code), -c.visibility))
        return [by_id[i] for i in dict.fromkeys(data["choices"])]   # dedupe, keep order

    # --- step 2: rationales for the verified set ---
    def explain(self, chosen: list[tuple[PromoRecommendation, str, float | None]]) -> list[PromoRecommendation]:
        """chosen: verified recs, each with extra code-computed facts and what its discounts cost per worst order."""
        if not chosen:
            return []
        keys = {f"R{i}": t for i, t in enumerate(chosen, 1)}
        gold_on = any(r.promo_code == "GOLD_EXTRA" for r, _, _ in chosen)
        facts = {k: self.d.facts(r, note, gold_on, cost) for k, (r, note, cost) in keys.items()}

        def bad(k: str, text) -> str:
            if not isinstance(text, str) or not text.strip():
                return f"{k}: missing"
            if len(text) > RATIONALE_MAX_CHARS:
                return f"{k}: longer than {RATIONALE_MAX_CHARS} characters"
            if extra := unknown_money(text, facts[k]):
                return f"{k}: rupee amounts not in the facts {extra}"
            if re.search(r"\bgold\b", text, re.I) and not re.search(r"\bgold\b", facts[k], re.I):
                return f"{k}: mentions Zomato Gold, which is not part of this promo today"
            if re.search(r"insight|things he cannot see", text, re.I) or "COST PER ORDER" in text:
                return f"{k}: copies a fact label; write plain sentences"
            cost = keys[k][2]
            if cost is not None and not any(abs(v - cost) <= 1 for v in amounts(text)):
                return f"{k}: must say what the discounts cost per order (₹{cost:.0f})"
            return ""

        def check(data: dict) -> list[str]:
            got = data.get("rationales")
            if not isinstance(got, dict):
                return ["'rationales' must be an object keyed R1, R2, ..."]
            return [e for k in keys if (e := bad(k, got.get(k)))]

        data, errors, provider = self._ask(prompts.RATIONALE_SYSTEM, prompts.RATIONALE_USER.format(
            date=self.d.date, facts="\n\n".join(f"{k}:\n{v}" for k, v in facts.items())), check)
        if errors:
            self._flag("rationales", provider, errors)
        got = data.get("rationales") if isinstance(data.get("rationales"), dict) else {}
        out = []
        for k, (r, note, cost) in keys.items():
            text = got.get(k)
            if bad(k, text):   # per-promo fallback: keep the good paragraphs, template the rest
                text = self.d.template_rationale(r, note, cost)
            out.append(replace(r, rationale=text.strip()))
        return out
