"""StackChecker: worst-case margin of each promo *given everything else in the plan*.

Mirrors check.py: item-level prices feed order-level worst baskets, and Gold stacks on every Zomato offer.
Stricter than check.py: dishes are costed with CostBook's planning cost (highest believable cost in the window),
and order-level worst baskets are checked under BOTH today's recorded costs and planning costs, keeping the worse.
"""
from __future__ import annotations

from dataclasses import replace

from . import margin as mg
from .constants import GOLD_MOV_INR, GOLD_PLATFORM, ITEM_LEVEL
from .costing import CostBook
from .data_loader import DataStore
from .models import PromoRecommendation

# (worst margin, description of that order, problems in plain English, what the discounts cost on that order)
Result = tuple[float | None, str, list[str], float | None]


def _keeps(m: float) -> str:
    return f"would keep only ₹{m:.0f}" if m >= 0 else f"would lose ₹{-m:.0f}"


class StackChecker:
    def __init__(self, store: DataStore, date: str) -> None:
        self.s = store
        self.book = CostBook(store, date)
        self.costs = self.book.today          # promos only on dishes with a believable cost today
        self.plan_costs = self.book.planning  # >= today's; what every margin is computed with
        self.prices = {it: store.price(it) for it in store.menu}
        # a dish that still sells but has no usable cost makes every order-level worst case unknowable
        self.uncostable = sorted(it for it, c in self.plan_costs.items() if c is None and it not in store.never_discount)

    @staticmethod
    def context(recs: list[PromoRecommendation]) -> tuple[dict[str, float], float]:
        """(deepest item discount per dish, Gold %) that a customer can combine across the plan."""
        item_disc: dict[str, float] = {}
        for r in recs:
            if r.promo_code in ITEM_LEVEL:
                for it in r.items:
                    item_disc[it] = max(item_disc.get(it, 0), r.discount_pct)
        gold = max([r.discount_pct for r in recs if r.promo_code == "GOLD_EXTRA"] or [0])
        return item_disc, gold

    def evaluate(self, rec: PromoRecommendation, plan: list[PromoRecommendation]) -> Result:
        item_disc, gold_pct = self.context(plan)
        probs = rec.validate()
        if rec.promo_code == "DOTD" and sum(r.promo_code == "DOTD" for r in plan) > 1:
            probs.append("only one Deal of the Day is allowed per day")
        others = [r for r in plan if r is not rec and r.promo_code in ITEM_LEVEL + ("BOGO",)]
        for it in rec.items:
            # check.py does not model BOGO on an already-discounted dish; we just never allow the overlap
            if rec.promo_code in ITEM_LEVEL + ("BOGO",) and any(
                    it in o.items and set(o.platforms) & set(rec.platforms) for o in others):
                probs.append(f"{self.s.name(it)} is already in another dish promo on that app")
            if it in self.s.never_discount:
                probs.append(f"{self.s.name(it)} is on the never-discount list")
            if self.costs.get(it) is None:
                probs.append(f"{self.s.name(it)} has no reliable food cost today")
        if probs:
            return None, "", probs, None
        if rec.promo_code == "ADS":
            return None, "", [], None
        worst = (float("inf"), "", 0.0)   # (margin, description, margin on the same order with no discount)
        for plat in rec.platforms:
            gold = gold_pct if plat == GOLD_PLATFORM else 0
            fee, tag = self.s.fee(plat), (f" + Gold {gold}%" if gold else "")
            who = " for a Gold member" if gold else ""
            if rec.promo_code in ITEM_LEVEL or rec.promo_code == "BOGO":
                for it in rec.items:
                    p, c = self.prices[it], self.plan_costs[it]
                    if rec.promo_code == "BOGO":
                        m, base = mg.bogo_margin(p, c, fee, gold), mg.paid_price(p, 0, gold)
                        desc = f"BOGO {self.s.name(it)} on {plat}{tag}"
                    else:
                        m, base = mg.item_margin(p, c, fee, rec.discount_pct, gold), mg.paid_price(p, rec.discount_pct, gold)
                        desc = f"{self.s.name(it)} on {plat}{tag}"
                    if not mg.passes_floor(m, base, self.s.floor):
                        probs.append(f"{self.s.name(it)} on {plat.capitalize()} {_keeps(m)}{who}, "
                                     f"under the ₹{self.s.floor * base:.0f} minimum")
                    worst = min(worst, (m, desc, mg.item_margin(p, c, fee)))
            else:
                if self.uncostable:
                    probs.append("order offers cannot be sized safely: no usable cost for "
                                 + ", ".join(self.s.name(i) for i in self.uncostable))
                    continue
                bogo = {i for r in plan if r.promo_code == "BOGO" and plat in r.platforms for i in r.items}
                try:   # worse of check.py's view (today's costs) and ours (planning costs, BOGO dishes cost double)
                    it, ratio = max((mg.thinnest_viable(self.prices, costs, fee, self.s.never_discount, item_disc)
                                     for costs in (self.costs, self._bogo_doubled(bogo))), key=lambda t: t[1])
                except ValueError as e:
                    probs.append(str(e))
                    continue
                mov, disc, free = self._order_terms(rec, gold)
                m = mg.order_margin(mov, disc, ratio, fee, free)
                tag = tag if rec.promo_code != "GOLD_EXTRA" else ""
                if not mg.passes_floor(m, mov, self.s.floor):
                    probs.append(f"a ₹{mov} order of {self.s.name(it)} on {plat.capitalize()} {_keeps(m)}{who}, "
                                 f"under the ₹{self.s.floor * mov:.0f} minimum")
                worst = min(worst, (m, f"₹{mov} basket of {self.s.name(it)} on {plat}{tag}", mg.order_margin(mov, 0, ratio, fee)))
        if worst[0] == float("inf"):
            return None, "", probs, None
        return round(worst[0], 1), worst[1], probs, round(worst[2] - worst[0], 1)

    def _bogo_doubled(self, bogo: set[str]) -> dict[str, float | None]:
        """A basket filled with BOGO dishes costs the kitchen two plates per paid plate. check.py misses this."""
        return {it: (c * 2 if c is not None and it in bogo else c) for it, c in self.plan_costs.items()}

    def _order_terms(self, rec: PromoRecommendation, gold: float) -> tuple[float, float, float]:
        """(basket, rupees off, free-dish cost) at the worst basket for an order-level offer."""
        if rec.promo_code == "GOLD_EXTRA":
            return GOLD_MOV_INR, GOLD_MOV_INR * rec.discount_pct / 100.0, 0
        mov = rec.min_order_inr
        disc = {"PERCENT_CAP": lambda: min(mov * rec.discount_pct / 100.0, rec.cap_inr),
                "FLAT_OFF": lambda: rec.flat_off_inr}.get(rec.promo_code, lambda: 0)()
        free = self.plan_costs[rec.items[0]] if rec.promo_code == "FREEBIE" else 0
        return mov, disc + mov * gold / 100.0, free   # a Gold member uses the order offer too

    def problems(self, plan: list[PromoRecommendation]) -> list[str]:
        return [p for r in plan for p in self.evaluate(r, plan)[2]]

    def promo_cost(self, rec: PromoRecommendation, plan: list[PromoRecommendation]) -> float | None:
        """Rupees the discounts take off the restaurant's margin on this promo's worst order."""
        return self.evaluate(rec, plan)[3]

    def build(self, groups: list[list[PromoRecommendation]], limit: int | None = None) -> tuple[list[tuple[int, PromoRecommendation, str]], list[tuple[int, str]]]:
        """Greedy: take groups in priority order; from each, the strongest variant that keeps the WHOLE plan safe.
        Returns ([(group index, accepted rec with worst case filled in, why a stronger variant was skipped or "")],
                 [(group index, why it was dropped)])."""
        plan: list[PromoRecommendation] = []
        taken: list[tuple[int, str]] = []
        dropped: list[tuple[int, str]] = []
        for gi, variants in enumerate(groups):
            if limit is not None and len(plan) >= limit:
                dropped.append((gi, f"the day already has {limit} promos"))
                continue
            reason = ""
            for v in variants:
                probs = self.problems(plan + [v])
                if not probs:
                    plan.append(v)
                    taken.append((gi, reason))
                    break
                reason = reason or "; ".join(dict.fromkeys(probs[:2]))   # owner-readable, short
            else:
                dropped.append((gi, reason))
        return [(gi, self._with_worst(r, plan), why) for (gi, why), r in zip(taken, plan)], dropped

    def _with_worst(self, rec: PromoRecommendation, plan: list[PromoRecommendation]) -> PromoRecommendation:
        w, desc, _, _ = self.evaluate(rec, plan)
        return replace(rec, worst_case_margin_inr=w, worst_case_desc=desc or None)
