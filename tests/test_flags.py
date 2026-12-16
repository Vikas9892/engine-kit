import pytest

from promo.flags import FlagDetector
from tests.conftest import DATES


def kinds(store, date):
    return {(f.item_id, f.kind) for f in FlagDetector(store, date).detect()}


@pytest.mark.parametrize("date", DATES)
def test_rogan_josh_flagged_every_day(store, date):
    assert ("m16", "loses_money_at_full_price") in kinds(store, date)


def test_missing_mutton_on_2nd(store):
    k = kinds(store, "02/12/2026")
    assert {("m02", "missing_cost"), ("m16", "missing_cost"), ("m02", "stacking_risk")} <= k


def test_tomato_spike_on_3rd_only(store):
    assert ("m07", "cost_spike") in kinds(store, "03/12/2026")
    assert ("m07", "cost_spike") not in kinds(store, "01/12/2026")
