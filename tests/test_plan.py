import subprocess
import sys

import pytest

from promo.candidates import CandidateGenerator
from promo.describe import Describer
from promo.plan import plan
from promo.selector import Selector
from tests.conftest import DATES, ROOT


@pytest.mark.parametrize("date", DATES)
def test_check_py_passes_offline(date):
    r = subprocess.run([sys.executable, "check.py", date], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "unflagged" not in r.stdout


@pytest.mark.parametrize("date", DATES)
def test_adversarial_ranking_still_safe(store, date):
    """A model that asks for EVERYTHING, deepest dish discounts first, still cannot produce a losing plan."""
    class Greedy(Selector):
        def pick(self, cands, standalone, flags):
            return sorted(cands, key=lambda c: c.best.promo_code != "ITEM_PCT")
    p = plan(date, store, Greedy(Describer(store, date)))
    checker = CandidateGenerator(store, date).checker
    assert checker.problems(p.recommendations) == []
    assert all(r.rationale and len(r.rationale) <= 600 for r in p.recommendations)


@pytest.mark.parametrize("date", DATES)
def test_order_offer_survives_a_model_that_ranks_dish_discounts_first(store, date):
    class DishFirst(Selector):
        def pick(self, cands, standalone, flags):
            return sorted(cands, key=lambda c: c.best.promo_code != "ITEM_PCT")
    p = plan(date, store, DishFirst(Describer(store, date)))
    order_apps = {pl for r in p.recommendations if r.promo_code in ("PERCENT_CAP", "FLAT_OFF", "FREEBIE") for pl in r.platforms}
    assert order_apps == {"swiggy", "zomato"}


def test_dropped_and_softened_reasons_are_plain_english(store):
    p = plan("03/12/2026", store)
    texts = [f.detail for f in p.flags] + [r.rationale for r in p.recommendations]
    assert not [t for t in texts if "@" in t or "PERCENT_CAP" in t or "below floor" in t]
