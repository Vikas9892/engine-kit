"""
=====================================================================
 CANDIDATE: THIS IS THE FILE YOU EDIT.
=====================================================================

Implement `plan(date) -> Plan`. See README.md for the brief and data files.

What you have:
  - promo.llm.chat(system, messages, tools=None)  -> call the model
  - promo.models.Plan / PromoRecommendation / Flag
  - data/*.csv and data/platform_terms.json

Run:  python -m promo.plan 03/12/2026
      python check.py 03/12/2026
"""
from __future__ import annotations
import json, sys
from pathlib import Path

from .llm import chat
from .models import Plan, PromoRecommendation, Flag

DATA = Path(__file__).resolve().parent.parent / "data"

SYSTEM_PROMPT = """You help a restaurant owner choose daily promotions on Swiggy and Zomato.
TODO: write the real prompt.
"""


def plan(date: str) -> Plan:
    raise NotImplementedError("Implement me: promo/plan.py")


if __name__ == "__main__":
    date = sys.argv[1] if len(sys.argv) > 1 else "03/12/2026"
    print(json.dumps(plan(date).to_dict(), indent=2, ensure_ascii=False))
