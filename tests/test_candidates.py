import pytest

from promo.candidates import CandidateGenerator
from tests.conftest import DATES


@pytest.mark.parametrize("date", DATES)
def test_every_variant_is_safe_alone_and_respects_policy(store, date):
    gen = CandidateGenerator(store, date)
    costs = store.costs_on(date)
    for c in gen.generate():
        for v in c.variants:
            assert gen.checker.problems([v]) == [], v
            assert "m13" not in v.items
            assert all(costs[i] is not None for i in v.items)
            assert len(v.items) <= store.policy["max_items_in_one_promo"]


def test_co_funded_never_offered(store):
    gen = CandidateGenerator(store, "03/12/2026")
    assert all(c.best.promo_code != "CO_FUNDED" for c in gen.generate())
    assert any(r.startswith("CO_FUNDED") for r in gen.rejected)


def test_tomato_spike_lowers_shorba_discount(store):
    def shorba_pct(date):
        cands = CandidateGenerator(store, date).generate()
        return max(c.best.discount_pct for c in cands
                   if c.best.promo_code == "ITEM_PCT" and "m07" in c.best.items and c.best.platforms == ["swiggy"])
    assert shorba_pct("03/12/2026") < 50   # tomato up 2.5x; 50% no longer safe
