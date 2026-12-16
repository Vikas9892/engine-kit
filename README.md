# Promo Planner Agent — Submission

`plan(date)` proposes the promos Bombay Tiffin Co. can safely run that day on Swiggy and Zomato, with a
rationale per promo and flags for the owner to review. **Code computes every rupee; the model only ranks
pre-vetted safe options and writes the rationales**, and every reply it gives is validated.

- **What changed from the kit:** [CHANGES.md](CHANGES.md)
- **Design, rules and what changes between dates:** [docs/DESIGN.md](docs/DESIGN.md)

```bash
pip install -r requirements.txt
export PYTHONIOENCODING=utf-8               # Windows consoles: check.py prints ₹
python -m promo.plan 03/12/2026             # the plan as JSON
python check.py 03/12/2026                  # passes for 01/12, 02/12 and 03/12/2026
pytest -q                                   # 51 tests, model always mocked
PROMO_LLM_MOCK=1 python check.py 02/12/2026 # fully offline
```
Model keys (optional): `ANTHROPIC_API_KEY` is used first through the kit's own wrapper; OpenAI and Groq keys can go in a
git-ignored `llm.env` next to the project (`OPEN_AI_API_KEY=...`, `Groq_API_KEY=...`).
Without them the plan still comes out, using the code fallback.

---

# Original brief

# Promo Planner Agent — peer coding round (75 min)

## The situation
A Costonomy customer, **Bombay Tiffin Co. (Koramangala)**, sells on Swiggy and Zomato. Both platforms
rank restaurants higher when they run promotions, so the owner wants to run promos every day. But every
promo is restaurant-funded, and after platform commission some dishes barely make money. Last month he
ran "50% off" on Mutton Biryani for a week and lost money on every order.

Costonomy already knows his menu prices, his recipes, and what every ingredient cost him on each day
(from his purchase invoices). We want an agent that, **given one day**, tells him which promos he can
safely run that day, and why.

## Your task
Build `promo/plan.py` with one entry point:

```
plan(date: str) -> list[PromoRecommendation]
```

It should:

1. Work out, for every menu item, the **contribution margin on that date** on each platform
   (menu price, minus discount, minus commission and gateway fees on the discounted price, minus food cost).
2. Recommend a **set of promos** for the day from the catalogue in `data/platform_terms.json`. These are
   the mechanics the two apps actually offer restaurant partners:
   - **ITEM_PCT** — crossed-out price on selected dishes
   - **PERCENT_CAP** — "X% off up to ₹Y on orders above ₹Z", the most common order-level offer
   - **FLAT_OFF** — "₹Y off above ₹Z"
   - **BOGO**, **FREEBIE**, **DOTD** (Deal of the Day, one dish, home-feed placement)
   - **GOLD_EXTRA** — Zomato Gold members get an extra % *on top of* your other offers
   - **CO_FUNDED** — platform pays half; gated by rating
   - **ADS** — self-serve pay-per-click, a budget rather than a discount
   Each recommendation names the mechanic, its parameters, the dishes where relevant, and the platform(s).
3. **Never recommend a promo that loses money on any order where it applies.** For order-level offers
   that means the worst basket: exactly the minimum order value, made of your thinnest-margin dish, with
   Gold stacked on top if you also opted into Gold. The owner's floor is in `restaurant_policy`.
   Respect `never_discount`.
4. For every recommendation, give the owner a **one-paragraph rationale** he can read on his phone
   (what it costs him per order, what it is meant to do for visibility).
5. **Flag** anything a human should look at before going live: items whose cost is missing or has jumped,
   items that already lose money at full price, promos you chose not to recommend and why.
6. Nothing goes live from this code. The output is a proposal for the owner to approve.

You decide what the model decides and what the code decides. You decide the prompt, the loop, and how
you handle output you did not ask for. You can use any coding agent or tooling you normally use; we are
interested in how you work, not only in the file at the end.

## Files
| File | What it is |
|---|---|
| `data/menu.csv` | 16 menu items with the price listed on the platforms |
| `data/sku_purchases.csv` | Costonomy SKU sheet: what each ingredient cost on 1, 2 and 3 Dec 2026 |
| `data/recipes.csv` | Ingredient quantities per menu item, in the SKU's unit |
| `data/item_costs_by_day.csv` | Food cost per item per day, as Costonomy computes it from the two files above |
| `data/sales_last_30_days.csv` | Units sold per item per platform in November |
| `data/platform_terms.json` | Commission, fees, the promo types available, and the owner's policy |
| `promo/models.py` | `PromoRecommendation` and `Flag` dataclasses, with `validate()` |
| `promo/llm.py` | `chat(system, messages, tools)` — same wrapper as the earlier exercise |
| `check.py` | Recomputes the margin of every promo you output and fails on any loss. Run it; we will. |

## Setup
```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...
python -m promo.plan 03/12/2026      # prints the plan as JSON
python check.py 03/12/2026           # verifies the plan
```

## Output shape
See `promo/models.py`. Two recommendations might look like:

```json
{
  "promo_code": "ITEM_PCT", "items": ["m06", "m10"], "discount_pct": 30,
  "platforms": ["swiggy", "zomato"],
  "worst_case_margin_inr": 38.2, "worst_case_desc": "Egg Curry on Swiggy",
  "rationale": "Dal Tadka and Egg Curry cost under ₹45 to make and sell for ₹179-189, so ..."
},
{
  "promo_code": "PERCENT_CAP", "discount_pct": 20, "cap_inr": 75, "min_order_inr": 399,
  "platforms": ["swiggy"],
  "worst_case_margin_inr": 40.1, "worst_case_desc": "₹399 basket of Paneer Butter Masala on Swiggy",
  "rationale": "..."
}
```

`check.py` recomputes every worst case independently, including stacking: if your plan has both an
ITEM_PCT and a GOLD_EXTRA, it checks the Gold member who buys the discounted dish.

`flags` is a separate list: `{"item_id": "m16", "kind": "loses_money_at_full_price", "detail": "..."}`.

## What we're looking at
- Where the money arithmetic lives. If the model is doing the subtraction, we will ask why.
- Whether the plan changes between 1 Dec and 3 Dec, and whether you can say what changed.
- What you do with the item that has no cost on 2 Dec.
- Whether you noticed that order-level offers apply to *any* basket, not just the dishes you like.
- Whether the rationales say something the owner could not have read off the spreadsheet.
- How you handled a response from the model that didn't fit the output shape.

Finishing is not the bar. A plan for one date with correct margins, honest flags, and a working
`check.py` run beats a plan for all three dates with one promo that loses ₹15 an order.
