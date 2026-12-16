"""Edge cases in the cost data, each built by breaking a copy of the kit's CSVs."""
import csv
import shutil

import pytest

from promo.costing import CostBook
from promo.data_loader import DataStore
from promo.flags import FlagDetector
from promo.plan import plan
from promo.stacking import StackChecker
from tests.conftest import ROOT

D1, D2, D3 = "01/12/2026", "02/12/2026", "03/12/2026"


@pytest.fixture
def data(tmp_path):
    shutil.copytree(ROOT / "data", tmp_path / "data")
    return tmp_path / "data"


def edit(path, fn, drop=lambda r: False):
    """Rewrite a CSV: fn(row) mutates a row in place; drop(row) removes it."""
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    fields = list(rows[0])
    rows = [r for r in rows if not drop(r)]
    for r in rows:
        fn(r)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows(rows)


def set_cost(data, date, item, value):
    edit(data / "item_costs_by_day.csv", lambda r: r.update(food_cost=value) if (r["date"], r["item_id"]) == (date, item) else None)


def set_sku(data, date, sku, price):
    edit(data / "sku_purchases.csv", lambda r: r.update({"Item Price": price}) if (r["Date"], r["Item Name"]) == (date, sku) else None)


def kinds(store, date, item):
    return {f.kind for f in FlagDetector(store, date).detect() if f.item_id == item}


def assert_plan_safe(store, date):
    p = plan(date, store)
    assert StackChecker(store, date).problems(p.recommendations) == []
    return p


def test_last_invoice_discounted_uses_higher_recent_cost(data):
    """Mutton bought cheap on 01/12 (one-off deal), missing on 02/12: plan with the normal price, not the deal."""
    set_sku(data, D1, "Mutton with Bone", "500")
    set_cost(data, D1, "m02", "150")          # what Costonomy recorded from the discounted invoice
    s = DataStore(data)
    assert CostBook(s, D2).planning["m02"] < 226    # only the discounted day is in the past: cannot know better
    s.sku_prices["Mutton with Bone"].append((s.parse_date("30/11/2026"), 780.0))   # a normal-price invoice the day before
    assert CostBook(s, D2).planning["m02"] == pytest.approx(226.3, abs=0.1)


def test_todays_discounted_invoice_does_not_deepen_discounts(data):
    set_cost(data, D3, "m06", "10")           # Dal Tadka cost collapses today (typo or one-off deal)
    s = DataStore(data)
    book = CostBook(s, D3)
    assert book.today["m06"] == 10 and book.planning["m06"] > 30
    assert "other" in kinds(s, D3, "m06")     # drop flagged
    assert_plan_safe(s, D3)


@pytest.mark.parametrize("bad", ["0", "-5", "999"])
def test_unbelievable_cost_treated_as_missing(data, bad):
    set_cost(data, D3, "m10", bad)
    s = DataStore(data)
    assert CostBook(s, D3).today["m10"] is None
    assert "missing_cost" in kinds(s, D3, "m10")
    p = assert_plan_safe(s, D3)
    assert all("m10" not in r.items for r in p.recommendations)


def test_dish_with_no_row_is_flagged_not_ignored(data):
    edit(data / "item_costs_by_day.csv", lambda r: None, drop=lambda r: (r["date"], r["item_id"]) == (D3, "m05"))
    s = DataStore(data)
    assert "missing_cost" in kinds(s, D3, "m05")
    assert_plan_safe(s, D3)


def test_unknown_dish_in_cost_sheet_does_not_crash(data):
    with open(data / "item_costs_by_day.csv", "a", encoding="utf-8") as f:
        f.write(f"{D3},m99,50,\n")
    s = DataStore(data)
    assert any(f.item_id == "m99" for f in FlagDetector(s, D3).detect())
    assert_plan_safe(s, D3)


def test_no_history_blocks_order_level_offers(data):
    """Missing on the FIRST date and the ingredient was never bought: worst basket is unknowable."""
    set_cost(data, D1, "m02", "")
    edit(data / "sku_purchases.csv", lambda r: None, drop=lambda r: r["Item Name"] == "Mutton with Bone" and r["Date"] == D1)
    s = DataStore(data)
    assert "stacking_risk" in kinds(s, D1, "m02")
    p = assert_plan_safe(s, D1)
    assert not [r for r in p.recommendations if r.promo_code in ("PERCENT_CAP", "FLAT_OFF", "FREEBIE", "GOLD_EXTRA")]


def test_no_future_prices_leak_into_the_past(data):
    set_sku(data, D3, "Mutton with Bone", "5000")   # absurd later price must not affect 02/12
    s = DataStore(data)
    assert CostBook(s, D2).planning["m02"] == pytest.approx(226.3, abs=0.1)


def test_missing_ingredient_priced_from_recipe_with_todays_other_prices(data):
    """02/12: only mutton is missing; the rest of the recipe uses 02/12 prices (a bit above 01/12's total)."""
    s = DataStore(data)
    assert CostBook(s, D2).planning["m02"] > s.costs_on(D1)["m02"]


@pytest.mark.parametrize("text", ["3/12/2026", "2026-12-03", " 03/12/2026 "])
def test_date_formats(store, text):
    assert plan(text, store).date == D3


def test_unknown_date_is_a_clear_error(store):
    with pytest.raises(ValueError, match="no cost data"):
        plan("15/12/2026", store)


def test_everything_missing_gives_empty_plan_not_crash(data):
    edit(data / "item_costs_by_day.csv", lambda r: r.update(food_cost="") if r["date"] == D1 else None)
    edit(data / "sku_purchases.csv", lambda r: None, drop=lambda r: True)
    s = DataStore(data)
    p = plan(D1, s)
    assert p.recommendations == [] and any(f.kind == "missing_cost" for f in p.flags)


def test_bogo_dishes_count_double_in_order_level_baskets(store):
    """BOGO Butter Chicken + an order offer: a basket of BOGO curries costs two plates per paid plate
    (67% of price, worse than Mutton Biryani's 58%)."""
    from promo.models import PromoRecommendation as R
    bogo = R("BOGO", ["swiggy"], "x", items=["m05"])
    offer = R("PERCENT_CAP", ["swiggy"], "x", discount_pct=10, cap_inr=50, min_order_inr=199)
    chk = StackChecker(store, D1)
    alone = chk.evaluate(offer, [offer])[0]
    stacked = chk.evaluate(offer, [bogo, offer])
    assert stacked[0] < alone and "Butter Chicken" in stacked[1]
