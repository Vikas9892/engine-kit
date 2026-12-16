"""FlagDetector: things about the menu and its cost data a human should look at before any promo goes live."""
from __future__ import annotations

from . import margin as mg
from .constants import COST_DROP_PCT, COST_SPIKE_PCT, PLATFORMS, THIN_MARGIN_PCT
from .costing import CostBook
from .data_loader import DataStore
from .models import Flag


class FlagDetector:
    def __init__(self, store: DataStore, date: str) -> None:
        self.s, self.date = store, date
        self.book = CostBook(store, date)

    def detect(self) -> list[Flag]:
        flags: list[Flag] = []
        for it in self.s.menu:
            today = self.book.today[it]
            flags += self._missing(it) if today is None else self._change(it, today)
            flags += self._margin(it)
        flags += [Flag(it, "other", f"Cost sheet has a row for {it}, which is not on the menu; ignored.")
                  for it in self.s.unknown_cost_items(self.date)]
        flags += [Flag(it, "policy", f"{self.s.name(it)} is on the owner's never-discount list; left out of every promo.")
                  for it in sorted(self.s.never_discount)]
        return flags

    def _missing(self, it: str) -> list[Flag]:
        name = self.s.name(it)
        out = [Flag(it, "missing_cost", f"{name}: {self.book.issues.get(it, 'no cost')}. Left out of every promo "
                                        "today; please record the purchase before discounting it.")]
        if self.book.planning[it] is not None:
            out.append(Flag(it, "stacking_risk", f"{name} still sells today, so order-level offers were sized with it "
                                                 f"({self.book.basis(it)}), not ignored."))
        elif it not in self.s.never_discount:
            out.append(Flag(it, "stacking_risk", f"{name} still sells today but has {self.book.basis(it)}, so no "
                                                 "order-level offer can be sized safely; none are proposed."))
        return out

    def _change(self, it: str, cost: float) -> list[Flag]:
        prev = self.book.previous(it)
        if not prev:
            return []
        pct = (cost - prev[1]) / prev[1] * 100
        note = self.s.cost_note(self.date, it)
        what = (f"{self.s.name(it)} food cost ₹{prev[1]:.0f} on {prev[0]} -> ₹{cost:.0f} today ({pct:+.0f}%)"
                + (f": {note}" if note else ""))
        if pct > COST_SPIKE_PCT:
            return [Flag(it, "cost_spike", what + ". Check the invoice before discounting it.")]
        if -pct > COST_DROP_PCT:   # a drop is usually a typo or a one-off discounted invoice
            return [Flag(it, "other", what + ". Unusual drop: check the invoice; promos were sized on the higher "
                                             "recent cost, not this one.")]
        return []

    def _margin(self, it: str) -> list[Flag]:
        used = self.book.planning[it]
        if used is None:
            return []
        price, basis = self.s.price(it), (f" ({self.book.basis(it)})" if self.book.basis(it) else "")
        margins = {p: mg.item_margin(price, used, self.s.fee(p)) for p in PLATFORMS}
        worst_plat = min(margins, key=margins.get)
        m = margins[worst_plat]
        if m < 0:
            return [Flag(it, "loses_money_at_full_price",
                         f"{self.s.name(it)} loses ₹{-m:.0f} per plate on {worst_plat} even at full price ₹{price:.0f}"
                         f"{basis}. Review its price or recipe; never discount it.")]
        if m / price * 100 < THIN_MARGIN_PCT and it not in self.s.never_discount:
            return [Flag(it, "thin_margin", f"{self.s.name(it)} keeps only ₹{m:.0f} ({m / price * 100:.0f}%) per plate "
                                            f"on {worst_plat} at full price{basis}; little room to discount.")]
        return []
