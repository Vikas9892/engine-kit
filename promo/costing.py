"""CostBook: which food cost to plan with, and why.

Planning cost of a dish = the HIGHEST believable cost in the last COST_LOOKBACK_DAYS (never future days):
  - its recorded daily costs (after sanity checks), and
  - its recipe priced at each ingredient's highest invoice price in that window.
This protects against a one-off discounted invoice, older pricier stock still in the kitchen, and a missing
ingredient purchase (the recipe fills the gap using that ingredient's recent price, today's for the rest).
Promos are only ever offered on dishes whose cost is recorded and believable TODAY.
"""
from __future__ import annotations

from datetime import timedelta

from .constants import COST_LOOKBACK_DAYS, MAX_FOOD_COST_RATIO
from .data_loader import DataStore


class CostBook:
    def __init__(self, store: DataStore, date: str) -> None:
        self.s, self.date = store, date
        self.day = store.parse_date(date)
        self.since = self.day - timedelta(days=COST_LOOKBACK_DAYS)
        raw = store.costs_on(date)
        self.issues: dict[str, str] = {}          # dish -> why today's cost is not usable
        self.today: dict[str, float | None] = {it: self._sane(it, c, today=True) for it, c in raw.items()}
        self.planning: dict[str, float | None] = {it: self._planning(it) for it in store.menu}

    def _sane(self, it: str, c: float | None, today: bool = False) -> float | None:
        if c is None:
            if today:
                self.issues[it] = (self.s.cost_note(self.date, it) or "cost left blank") if self.s.has_cost_row(self.date, it) \
                    else "dish has no row in the cost sheet"
            return None
        if c <= 0 or c >= self.s.price(it) * MAX_FOOD_COST_RATIO:
            if today:
                self.issues[it] = f"recorded cost ₹{c:g} is not believable for a ₹{self.s.price(it):.0f} dish"
            return None
        return c

    def _window_dates(self) -> list[str]:
        return [d for d in self.s.dates() if self.since <= self.s.parse_date(d) <= self.day]

    def recipe_cost(self, it: str) -> float | None:
        """Recipe priced at each ingredient's highest price in the window; None if any ingredient has no price."""
        total = 0.0
        for sku, qty in self.s.recipes.get(it, []):
            prices = [p for d, p in self.s.sku_prices.get(sku, []) if self.since <= d <= self.day and p > 0]
            if not prices:
                return None
            total += qty * max(prices)
        return total if self.s.recipes.get(it) else None

    def _planning(self, it: str) -> float | None:
        recorded = [c for d in self._window_dates() if (c := self._sane(it, self.s.costs_on(d)[it])) is not None]
        options = recorded + [c for c in [self.recipe_cost(it)] if c is not None]
        return max(options) if options else None

    def previous(self, it: str) -> tuple[str, float] | None:
        """(date, cost) of the latest believable cost strictly before today, any age (for spike/drop flags)."""
        for d in reversed([d for d in self.s.dates() if self.s.parse_date(d) < self.day]):
            if (c := self._sane(it, self.s.costs_on(d)[it])) is not None:
                return d, c
        return None

    def basis(self, it: str) -> str:
        """Plain-words note when we plan with a cost other than today's recorded one."""
        t, p = self.today.get(it), self.planning.get(it)
        if p is None:
            return f"no believable cost in the last {COST_LOOKBACK_DAYS} days"
        if t is None:
            return f"planned at ₹{p:.0f}, the highest cost for it in the last {COST_LOOKBACK_DAYS} days"
        if p - t >= 0.5:
            return f"planned at ₹{p:.0f}, the highest cost in the last {COST_LOOKBACK_DAYS} days, not today's ₹{t:.0f}"
        return ""
