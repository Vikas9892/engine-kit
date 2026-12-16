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


def test_half_off_replay_names_mutton_biryani(store):
    replay = [f for f in FlagDetector(store, "03/12/2026").detect() if f.detail.startswith("Not recommended: 50% off")]
    assert len(replay) == 1 and replay[0].item_id == "m02"
    assert "current cost it loses ₹86 a plate" in replay[0].detail and "10% off" in replay[0].detail
