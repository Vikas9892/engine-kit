"""
plan(date) -> Plan: today's promo proposal for the owner to approve. Nothing goes live from this code.

Pipeline (code does every rupee; the model only ranks and explains):
  flags -> safe candidates -> model ranks them -> one order offer per app moved first
  -> code stacks them safely -> model writes rationales

Run:  python -m promo.plan 03/12/2026
      python check.py 03/12/2026
"""
from __future__ import annotations

import json
import sys

from .candidates import CandidateGenerator
from .constants import MAX_PROMOS_PER_DAY
from .data_loader import DataStore
from .describe import Describer
from .flags import FlagDetector
from .models import Flag, Plan
from .selector import Selector, order_level_first


def plan(date: str, store: DataStore | None = None, selector: Selector | None = None) -> Plan:
    store = store or DataStore()
    date = store.normalize_date(date)
    describer = Describer(store, date)
    selector = selector or Selector(describer)
    flags = FlagDetector(store, date).detect()

    gen = CandidateGenerator(store, date)
    cands = gen.generate()
    checker = gen.checker
    standalone = {c.id: checker.build([c.variants])[0][0][1] for c in cands}

    ranked = order_level_first(selector.pick(cands, standalone, flags), cands)
    accepted, dropped = checker.build([c.variants for c in ranked], limit=MAX_PROMOS_PER_DAY)
    final = [rec for _, rec, _ in accepted]
    chosen = [(rec, _note(describer, ranked[gi], why), checker.promo_cost(rec, final)) for gi, rec, why in accepted]
    recs = selector.explain(chosen)

    flags += [Flag("", "rejected_promo", reason) for reason in gen.rejected]
    flags += [Flag("", "rejected_promo", f"Not added: {describer.headline(ranked[gi].best)}. "
                                         f"With the promos above it, {why}.")
              for gi, why in dropped]
    return Plan(date=date, recommendations=recs, flags=flags + selector.flags)


def _note(describer: Describer, cand, softened_because: str) -> str:
    """Facts for the rationale beyond the promo itself: ad maths, and why a stronger version was not used."""
    parts = [cand.note] if cand.note else []
    if softened_because:
        parts.append(f"The stronger version ({describer.headline(cand.best)}) was not used because, "
                     f"with today's other promos, {softened_because}")
    return ". ".join(parts)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")   # ₹ on Windows consoles
    date = sys.argv[1] if len(sys.argv) > 1 else "03/12/2026"
    print(json.dumps(plan(date).to_dict(), indent=2, ensure_ascii=False))
