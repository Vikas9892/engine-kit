"""Turns promos and numbers into plain text: the facts the LLM may quote, and the template rationale
used when the LLM is unavailable or its answer is rejected. All numbers here are computed by code."""
from __future__ import annotations

from .costing import CostBook
from .data_loader import DataStore
from .models import PromoRecommendation
from .constants import PLATFORMS, RATIONALE_MAX_CHARS

VISIBILITY = {5: "top placement", 4: "strong placement", 3: "a listing on the offers rail",
              2: "a small visibility bump", 1: "a minimal visibility bump"}


class Describer:
    def __init__(self, store: DataStore, date: str) -> None:
        self.s, self.date = store, date
        self.book = CostBook(store, date)
        self.costs = self.book.today

    def names(self, items: list[str]) -> str:
        return ", ".join(self.s.name(i) for i in items)

    def headline(self, r: PromoRecommendation) -> str:
        where = " + ".join(p.capitalize() for p in r.platforms)
        c = r.promo_code
        text = {
            "ITEM_PCT": lambda: f"{r.discount_pct}% off {self.names(r.items)}",
            "DOTD": lambda: f"Deal of the Day: {r.discount_pct}% off {self.names(r.items)}",
            "BOGO": lambda: f"Buy 1 Get 1 on {self.names(r.items)}",
            "PERCENT_CAP": lambda: f"{r.discount_pct}% off up to ₹{r.cap_inr} on orders above ₹{r.min_order_inr}",
            "FLAT_OFF": lambda: f"₹{r.flat_off_inr} off on orders above ₹{r.min_order_inr}",
            "FREEBIE": lambda: f"Free {self.names(r.items)} on orders above ₹{r.min_order_inr}",
            "GOLD_EXTRA": lambda: f"Zomato Gold: extra {r.discount_pct}% off for Gold members",
            "ADS": lambda: f"Ads: ₹{r.daily_budget_inr}/day budget",
        }[c]()
        return f"{text} ({where})"

    def sales_rank(self, it: str) -> tuple[int, int]:
        """(rank by units sold on both apps in the last 30 days, units)."""
        units = {i: sum(self.s.units_sold.get((p, i), 0) for p in PLATFORMS) for i in self.s.menu}
        ranked = sorted(units, key=lambda i: -units[i])
        return ranked.index(it) + 1, units[it]

    def insights(self, r: PromoRecommendation, note: str, gold_on: bool) -> list[str]:
        """Things the owner cannot read off his menu sheet. All computed here, none by the model."""
        out = []
        for it in r.items:
            rank, units = self.sales_rank(it)
            out.append(f"{self.s.name(it)} is the #{rank} seller of {len(self.s.menu)} dishes ({units} plates in 30 days)")
            prev, cost = self.book.previous(it), self.costs[it]
            if prev and cost is not None and abs(cost - prev[1]) >= 1:
                out.append(f"{self.s.name(it)} food cost moved from ₹{prev[1]:.0f} on {prev[0]} to ₹{cost:.0f} today")
            if basis := self.book.basis(it):
                out.append(f"{self.s.name(it)}: {basis}")
        if gold_on and "zomato" in r.platforms and r.promo_code != "GOLD_EXTRA":
            out.append(f"Zomato Gold is on today and {self.s.policy['zomato_gold_order_share_pct']}% of Zomato orders "
                       "are Gold members; their extra discount stacks on this promo and is already in the worst case")
        if r.min_order_inr:
            for plat in r.platforms:
                aov = self.s.terms["platforms"][plat]["avg_order_value_inr"]
                side = "already above" if aov >= r.min_order_inr else "below"
                out.append(f"His average {plat.capitalize()} order is ₹{aov}, {side} the ₹{r.min_order_inr} minimum, "
                           + ("so most orders qualify" if aov >= r.min_order_inr else "so it nudges customers to add a dish"))
        if r.promo_code == "GOLD_EXTRA":
            out.append(f"{self.s.policy['zomato_gold_order_share_pct']}% of Zomato orders come from Gold members")
        if note:
            out.append(note)
        return out

    def cost_line(self, r: PromoRecommendation, cost: float | None) -> str:
        if cost is None or r.worst_case_margin_inr is None:
            return ""
        return (f"On the worst order ({r.worst_case_desc}) the discounts cost you ₹{cost:.0f}: you keep "
                f"₹{r.worst_case_margin_inr:.0f} instead of ₹{r.worst_case_margin_inr + cost:.0f} at full price")

    def facts(self, r: PromoRecommendation, note: str = "", gold_on: bool = False, cost: float | None = None) -> str:
        lines = [f"Promo: {self.headline(r)}", f"Visibility score: {self.s.visibility(r)}/5"]
        if line := self.cost_line(r, cost):
            lines.append("COST PER ORDER: " + line)
        known = [f"{self.s.name(it)} menu ₹{self.s.price(it):.0f}, food cost ₹{self.costs[it]:.0f}" for it in r.items]
        if known:
            lines.append("Already on his menu sheet (do not present as news): " + "; ".join(known))
        lines.append("Things he cannot see on his sheet:")
        lines += ["- " + i for i in self.insights(r, note, gold_on)]
        return "\n".join(lines)

    def template_rationale(self, r: PromoRecommendation, note: str = "", cost: float | None = None) -> str:
        parts = [f"{self.headline(r)}."]
        if line := self.cost_line(r, cost):
            parts.append(line + ", after commission and food cost.")
        parts.append(f"It buys {VISIBILITY.get(self.s.visibility(r), 'visibility')} on the app.")
        if note:
            parts.append(note.rstrip(".") + ".")
        text = ""
        for part in parts:   # whole sentences only, never cut mid-sentence
            if len(text) + len(part) + 1 > RATIONALE_MAX_CHARS:
                break
            text = f"{text} {part}".strip()
        return text
