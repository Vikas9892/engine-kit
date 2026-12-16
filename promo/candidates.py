"""CandidateGenerator: every promo the catalogue allows that is safe on its own today.

Each Candidate carries variants, strongest first, so the stacking step can fall back to a milder version
instead of dropping the promo outright. The LLM only ever sees these pre-vetted candidates.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product

from . import margin as mg
from .constants import AD_BUDGET_INR, PLATFORMS
from .data_loader import DataStore
from .models import PromoRecommendation
from .stacking import StackChecker

PENDING = "pending rationale"   # replaced before output; validate() needs a non-empty rationale


@dataclass
class Candidate:
    id: str
    variants: list[PromoRecommendation]
    visibility: int
    note: str = ""                  # extra facts for the rationale (e.g. ad break-even)
    extra: dict = field(default_factory=dict)

    @property
    def best(self) -> PromoRecommendation:
        return self.variants[0]


class CandidateGenerator:
    def __init__(self, store: DataStore, date: str) -> None:
        self.s, self.date = store, date
        self.checker = StackChecker(store, date)
        self.costs = self.checker.costs
        self.plan_costs = self.checker.plan_costs
        self.rejected: list[str] = []     # human-readable reasons a promo type is off the table today
        self.reserved: set[str] = set()   # the Deal of the Day dish; kept out of other dish-level promos

    def eligible_items(self) -> list[str]:
        """Dishes we may discount: not protected, believable cost today, making money at full price everywhere."""
        return [it for it, c in self.plan_costs.items()
                if it not in self.s.never_discount and it not in self.reserved
                and self.costs[it] is not None and c is not None
                and all(mg.item_margin(self.s.price(it), c, self.s.fee(p)) > 0 for p in PLATFORMS)]

    def _safe(self, rec: PromoRecommendation) -> bool:
        return not self.checker.problems([rec])

    def _rec(self, code: str, platforms: list[str], **kw) -> PromoRecommendation:
        return PromoRecommendation(promo_code=code, platforms=platforms, rationale=PENDING, **kw)

    def _revenue(self, it: str, plats=PLATFORMS) -> float:
        """Last-30-day sales in rupees: a ₹49 naan selling 300 units matters less than it looks."""
        return sum(self.s.units_sold.get((p, it), 0) for p in plats) * self.s.price(it)

    def _top_sellers(self, items: list[str], plat: str) -> list[str]:
        return sorted(items, key=lambda it: -self._revenue(it, (plat,)))[: self.s.policy["max_items_in_one_promo"]]

    def generate(self) -> list[Candidate]:
        cands: list[Candidate] = self._dotd()
        self.reserved = {it for c in cands for it in c.best.items}
        for plat in PLATFORMS:
            cands += self._item_pct(plat) + self._bogo(plat) + self._order_level(plat)
        cands += self._gold() + self._ads()
        self.rejected.append("CO_FUNDED: needs a 30-day rating of 4.2, outlet is at 4.1")
        for i, c in enumerate(cands, 1):
            c.id = f"C{i}"
        return cands

    def _item_pct(self, plat: str) -> list[Candidate]:
        """One candidate per discount level: dishes grouped by the deepest % they can take."""
        levels = sorted(self.s.promo_types["ITEM_PCT"]["allowed_discounts_pct"], reverse=True)
        deepest: dict[int, list[str]] = {}
        for it in self.eligible_items():
            ok = [p for p in levels if self._safe(self._rec("ITEM_PCT", [plat], items=[it], discount_pct=p))]
            if ok:
                deepest.setdefault(ok[0], []).append(it)
        out = []
        for pct, items in sorted(deepest.items(), reverse=True):
            items = self._top_sellers(items, plat)
            variants = [self._rec("ITEM_PCT", [plat], items=items, discount_pct=p) for p in levels if p <= pct]
            out.append(Candidate("", variants, self.s.visibility(variants[0])))
        return out

    def _bogo(self, plat: str) -> list[Candidate]:
        items = self._top_sellers([it for it in self.eligible_items()
                                   if self._safe(self._rec("BOGO", [plat], items=[it]))], plat)
        if not items:
            self.rejected.append(f"BOGO on {plat}: no dish survives giving a second one away")
            return []
        # milder variants drop the thinnest-margin dish first
        by_margin = sorted(items, key=lambda it: -mg.bogo_margin(self.s.price(it), self.plan_costs[it], self.s.fee(plat)))
        variants = [self._rec("BOGO", [plat], items=by_margin[:n]) for n in range(len(by_margin), 0, -1)]
        return [Candidate("", variants, self.s.visibility(variants[0]))]

    def _order_level(self, plat: str) -> list[Candidate]:
        t, out = self.s.promo_types, []
        recs = {
            "PERCENT_CAP": [self._rec("PERCENT_CAP", [plat], discount_pct=p, cap_inr=c, min_order_inr=m)
                            for p, c, m in product(t["PERCENT_CAP"]["allowed_discounts_pct"],
                                                   t["PERCENT_CAP"]["allowed_caps_inr"],
                                                   t["PERCENT_CAP"]["allowed_min_order_inr"])],
            "FLAT_OFF": [self._rec("FLAT_OFF", [plat], flat_off_inr=f, min_order_inr=m)
                         for f, m in product(t["FLAT_OFF"]["allowed_flat_off_inr"], t["FLAT_OFF"]["allowed_min_order_inr"])],
            "FREEBIE": [self._rec("FREEBIE", [plat], items=[it], min_order_inr=m)
                        for it in self.eligible_items() for m in t["FREEBIE"]["allowed_min_order_inr"]],
        }
        for code, options in recs.items():
            safe = sorted(filter(self._safe, options), key=self._generosity, reverse=True)
            if safe:
                out.append(Candidate("", safe, self.s.visibility(safe[0])))
            else:
                self.rejected.append(f"{code} on {plat}: every allowed setting loses money on a minimum-value basket")
        return out

    def _generosity(self, r: PromoRecommendation) -> tuple:
        """Higher = more attractive to a customer: share of the basket given away, then a lower threshold."""
        if r.promo_code == "FREEBIE":
            return (self.s.price(r.items[0]) / r.min_order_inr, -r.min_order_inr)
        off = r.flat_off_inr if r.promo_code == "FLAT_OFF" else min(r.min_order_inr * r.discount_pct / 100, r.cap_inr)
        return (off / r.min_order_inr, -r.min_order_inr, off)

    def _dotd(self) -> list[Candidate]:
        """One dish, both apps, deepest safe %. Among dishes that can take it, the priciest makes the best headline."""
        levels = sorted(self.s.promo_types["DOTD"]["allowed_discounts_pct"], reverse=True)
        for pct in levels:
            items = [it for it in self.eligible_items()
                     if self._safe(self._rec("DOTD", list(PLATFORMS), items=[it], discount_pct=pct))]
            if items:
                pick = max(items, key=lambda it: (self.s.price(it), self._revenue(it)))
                variants = [self._rec("DOTD", list(PLATFORMS), items=[pick], discount_pct=p) for p in levels if p <= pct]
                return [Candidate("", variants, self.s.visibility(variants[0]))]
        self.rejected.append("DOTD: no dish can take 40% off safely on both apps")
        return []

    def _gold(self) -> list[Candidate]:
        levels = sorted(self.s.promo_types["GOLD_EXTRA"]["allowed_discounts_pct"], reverse=True)
        safe = [r for r in (self._rec("GOLD_EXTRA", ["zomato"], discount_pct=p) for p in levels) if self._safe(r)]
        if not safe:
            self.rejected.append("GOLD_EXTRA: even 10% extra loses money on a ₹199 basket")
            return []
        return [Candidate("", safe, self.s.visibility(safe[0]))]

    def _ads(self) -> list[Candidate]:
        """Ads are judged on break-even: orders needed to pay for the budget vs orders the clicks should bring."""
        ads = self.s.promo_types["ADS"]
        conv = ads["assumed_click_to_order_pct"] / 100.0
        share = AD_BUDGET_INR / len(PLATFORMS)
        expected = sum(share / ads["cpc_inr"][p] * conv for p in PLATFORMS)
        # Judge on the stricter of two views: margin of an average-value order, and the plain average dish margin.
        margin = min(sum(self._avg_order_margin(p) for p in PLATFORMS) / len(PLATFORMS), self._avg_dish_margin())
        if margin <= 0:
            self.rejected.append("ADS: an average order makes no money today, so no ad budget can pay back")
            return []
        needed = AD_BUDGET_INR / margin
        note = (f"₹{AD_BUDGET_INR}/day split evenly; needs {needed:.1f} extra orders at ~₹{margin:.0f} "
                f"margin each; clicks should bring ~{expected:.1f}")
        if expected < needed:
            self.rejected.append(f"ADS: {note}, so it does not pay for itself")
            return []
        rec = self._rec("ADS", list(PLATFORMS), daily_budget_inr=AD_BUDGET_INR)
        return [Candidate("", [rec], self.s.visibility(rec), note=note,
                          extra={"break_even_orders": round(needed, 1), "expected_orders": round(expected, 1)})]

    def _avg_dish_margin(self) -> float:
        """Plain average full-price margin across dishes and apps (how check.py sizes ad break-even)."""
        ms = [mg.item_margin(self.s.price(it), c, self.s.fee(p)) for it, c in self.plan_costs.items() if c for p in PLATFORMS]
        return sum(ms) / len(ms) if ms else 0.0

    def _avg_order_margin(self, plat: str) -> float:
        """Margin on an average-value order, food cost at the sales-weighted cost ratio."""
        units = {it: self.s.units_sold.get((plat, it), 0) for it, c in self.plan_costs.items() if c is not None}
        revenue = sum(self.s.price(it) * u for it, u in units.items())
        if not revenue:   # no sales history: fall back to the plain dish average
            return self._avg_dish_margin()
        ratio = sum(self.plan_costs[it] * u for it, u in units.items()) / revenue
        aov = self.s.terms["platforms"][plat]["avg_order_value_inr"]
        return mg.order_margin(aov, 0, ratio, self.s.fee(plat))
