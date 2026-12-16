"""DataStore: reads the kit's CSV/JSON once and answers simple lookups. No margin maths here."""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime
from functools import cached_property
from pathlib import Path

from .constants import DATA, DATE_FMT


class DataStore:
    def __init__(self, data_dir: Path = DATA) -> None:
        self.dir = data_dir
        _read_csv = self._read_csv
        self.menu: dict[str, dict] = {r["item_id"]: r for r in _read_csv("menu.csv")}
        self.terms: dict = json.loads((data_dir / "platform_terms.json").read_text(encoding="utf-8"))
        self.policy: dict = self.terms["restaurant_policy"]
        self.promo_types: dict[str, dict] = {p["code"]: p for p in self.terms["promo_types"]}
        self._cost_rows = _read_csv("item_costs_by_day.csv")
        self.recipes: dict[str, list[tuple[str, float]]] = defaultdict(list)
        for r in _read_csv("recipes.csv"):
            self.recipes[r["item_id"]].append((r["sku_name"], float(r["qty_in_sku_unit"])))
        # Item Price is per Unit (KG/L/PCS), not per pack: recomputing item_costs_by_day.csv this way matches it exactly.
        self.sku_prices: dict[str, list[tuple[datetime, float]]] = defaultdict(list)
        for r in _read_csv("sku_purchases.csv"):
            self.sku_prices[r["Item Name"]].append((self.parse_date(r["Date"]), float(r["Item Price"])))

    # --- menu / platform ---
    def price(self, item: str) -> float:
        return float(self.menu[item]["menu_price"])

    def name(self, item: str) -> str:
        return self.menu[item]["name"]

    def fee(self, platform: str) -> float:
        p = self.terms["platforms"][platform]
        return (p["commission_pct"] + p["payment_gateway_pct"]) / 100.0

    def visibility(self, rec) -> int:
        """Catalogue visibility score (1-5) of a promo; ITEM_PCT scores depend on the discount."""
        v = self.promo_types[rec.promo_code]["visibility_score"]
        return v[str(rec.discount_pct)] if isinstance(v, dict) else v

    @property
    def floor(self) -> float:
        return self.policy["min_contribution_margin_pct_after_promo"] / 100.0

    @property
    def never_discount(self) -> set[str]:
        return set(self.policy["never_discount"])

    def _read_csv(self, name: str) -> list[dict]:
        with open(self.dir / name, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    # --- dates ---
    @staticmethod
    def parse_date(text: str) -> datetime:
        """DD/MM/YYYY (the kit's format), D/M/YYYY or ISO YYYY-MM-DD."""
        for fmt in (DATE_FMT, "%Y-%m-%d"):
            try:
                return datetime.strptime(text.strip(), fmt)
            except ValueError:
                pass
        raise ValueError(f"unrecognised date {text!r}; use DD/MM/YYYY")

    def normalize_date(self, text: str) -> str:
        return self.parse_date(text).strftime(DATE_FMT)

    def dates(self) -> list[str]:
        return sorted({r["date"] for r in self._cost_rows}, key=self.parse_date)

    # --- costs (raw; judgement about them lives in costing.CostBook) ---
    def costs_on(self, date: str) -> dict[str, float | None]:
        """Recorded food cost for EVERY menu dish on `date`: None when blank or when the dish has no row.
        Rows for dishes not on the menu are ignored (see unknown_cost_items). Raises on a date with no data."""
        rows = [r for r in self._cost_rows if r["date"] == date]
        if not rows:
            raise ValueError(f"no cost data for {date!r}; known dates: {self.dates()}")
        out: dict[str, float | None] = {it: None for it in self.menu}
        for r in rows:
            if r["item_id"] in self.menu and r["food_cost"].strip():
                out[r["item_id"]] = float(r["food_cost"])
        return out

    def has_cost_row(self, date: str, item: str) -> bool:
        return any(r["date"] == date and r["item_id"] == item for r in self._cost_rows)

    def unknown_cost_items(self, date: str) -> list[str]:
        return sorted({r["item_id"] for r in self._cost_rows if r["date"] == date and r["item_id"] not in self.menu})

    def cost_note(self, date: str, item: str) -> str:
        return next((r["note"] for r in self._cost_rows if r["date"] == date and r["item_id"] == item), "")

    # --- sales ---
    @cached_property
    def sales_days(self) -> int:
        return len({r["date"] for r in self._read_csv("sales_last_30_days.csv")}) or 1

    @cached_property
    def units_sold(self) -> dict[tuple[str, str], int]:
        """(platform, item) -> units sold in the last 30 days."""
        out: dict[tuple[str, str], int] = defaultdict(int)
        for r in self._read_csv("sales_last_30_days.csv"):
            out[(r["platform"], r["item_id"])] += int(r["units_sold"])
        return dict(out)
