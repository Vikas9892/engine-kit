# Promo Planner — Design

## What it does
For one date, `plan(date) -> Plan` proposes which promos Bombay Tiffin Co. can safely run on Swiggy and
Zomato, with a one-paragraph rationale per promo and flags for a human to review. **Nothing goes live from
this code**: the output is a proposal for the owner to approve.

## Who decides what
| Decision | Made by | Why |
|---|---|---|
| Every rupee: margins, worst cases, promo cost per order | Code (`margin.py`, `stacking.py`) | Arithmetic must be exact and reproducible; `check.py` recomputes it |
| Which promos are safe at all | Code (`candidates.py`) | The model never sees an option that loses money on its own |
| Whether a set of promos is safe *together* | Code (`stacking.py`) | Stacking (item discount + order offer + Gold + BOGO) is where hidden losses are |
| Ranking the safe options | Model | Judgement about mix and visibility, not money |
| The rationale prose | Model, from code-computed facts | Every rupee amount it writes is checked against those facts |
| Flags | Code (`flags.py`) | Deterministic and auditable |

## Rules the code enforces
1. Margin = `price*(1-disc)*(1-gold)*(1-commission-gateway) - food_cost`. Fees apply on the *discounted* price.
   Floor: margin >= 5% of what the customer pays (`min_contribution_margin_pct_after_promo`).
2. Order-level offers (PERCENT_CAP, FLAT_OFF, FREEBIE, GOLD_EXTRA) apply to ANY basket. Worst case = a basket of
   exactly the minimum order value made of the thinnest-margin dish, with item discounts, Gold (Zomato) and
   BOGO dishes (at double food cost) stacked on top. GOLD_EXTRA's worst basket is ₹199.
3. `never_discount` (m13) is never in a promo. At most 6 dishes per promo, one Deal of the Day per day,
   ad spend <= ₹600/day. CO_FUNDED is never offered (rating 4.1 < 4.2 required).
4. A dish can be in only one dish-level promo (item discount, Deal of the Day or BOGO) per app.
5. One order-level offer per app is placed first; dish discounts that clash with it are softened, not the offer.
6. At most 8 promos per day.

## Which food cost is used (`costing.CostBook`)
- Promos are only offered on dishes with a **believable cost recorded today**. Missing, blank, no row,
  <= 0 or >= menu price all count as missing and are flagged `missing_cost`.
- Every margin uses the **planning cost**: the highest believable cost in the last 7 days, taken from the
  recorded daily costs and from the recipe priced at each ingredient's highest invoice price in that window.
  Future dates are never used. This guards against a one-off discounted invoice, a typo drop, older pricier
  stock still in the kitchen, and a missing ingredient purchase (only that ingredient is filled from its
  recent price; the rest use today's prices).
- Order-level worst baskets use the worse of today's recorded costs (`check.py`'s view) and planning costs.
- A dish that still sells but has no usable cost in the window blocks all order-level offers (`stacking_risk`).

## Model output handling (`selector.py`)
- Two calls: rank the candidate ids, then write rationales for the verified set. Both ask for JSON only.
- Each reply is parsed and checked: known ids, rationale present and <= 600 characters, every rupee amount
  appears in the facts, the promo's cost per order is stated, Zomato Gold is not mentioned unless it is on,
  no copied fact labels.
- A bad reply is retried once with the error. After that the code falls back (fixed priority for ranking,
  a template for rationales, per promo) and adds a flag saying so.
- Providers: the kit's Anthropic wrapper when `ANTHROPIC_API_KEY` is set, then OpenAI, then Groq
  (OpenAI-compatible), then the kit's offline mock. A provider with no
  credit, a bad key or an unknown model is skipped for the rest of the run; rate limits are retried with backoff.

## Architecture
```
promo/
  constants.py      paths, thresholds, model names, priorities (no logic)
  models.py         (kit, unchanged) PromoRecommendation, Flag, Plan
  llm.py            (kit, unchanged) Anthropic wrapper + offline mock
  llm_provider.py   chat(): OpenAI -> Groq -> kit mock; keys from llm.env
  data_loader.py    DataStore(data_dir): raw CSV/JSON; prices, fees, costs per dish, recipes, invoice prices
  costing.py        CostBook: today's believable cost, planning cost, previous cost, plain-words basis
  margin.py         pure margin formulas, identical to check.py
  stacking.py       StackChecker: worst case of each promo given the whole plan; greedy safe build with softening
  flags.py          FlagDetector: missing_cost, cost_spike, cost drops, loses_money_at_full_price, thin_margin, stacking_risk, policy
  candidates.py     CandidateGenerator: every catalogue option safe on its own, variants strongest-first
  describe.py       Describer: headlines, facts the model may quote, insights, template rationale
  prompts.py        prompt strings only
  selector.py       model ranks + writes rationales; parse, validate, retry once, fallback
  plan.py           thin orchestrator + CLI
tests/              pytest; the model is always mocked (PROMO_LLM_MOCK=1)
```
Flow: flags -> safe candidates -> model ranks -> one order offer per app first -> StackChecker builds a safe
set (softens or drops) -> model writes rationales from code facts -> `Plan`.

## What changes between dates
- **01/12**: baseline. The thinnest dish is Mutton Biryani (58% food cost), so order offers top out at
  20% off up to ₹50 above ₹399 (Swiggy) and 20% off up to ₹75 above ₹499 (Zomato). Mutton Rogan Josh loses
  money even at full price.
- **02/12**: no mutton purchase, so Mutton Biryani and Rogan Josh have no cost. They are excluded from promos
  and flagged; order offers are still sized with them, using mutton's 01/12 invoice price and 02/12 prices
  for the other ingredients.
- **03/12**: tomato is 2.5x, so Tomato Shorba's cost is up 43% (flagged) and its safe discount drops from 50%
  to 40%. Chicken and paneer also rise: Paneer Butter Masala drops from 30% to 20%, and Rogan Josh's loss
  grows from ₹11 to ₹15 a plate.
- Every day the plan also replays the brief's story: 50% off Mutton Biryani would lose ₹84–86 a plate, about
  ₹8,600–8,900 a week at November's sales; the most it can safely take is 10% off.
- Ads are rejected every day: at the average dish margin (₹66–72) a ₹400 budget needs 5.6–6.1 extra orders,
  and the clicks should bring about 5.

## Known limits
- If every invoice in the 7-day window was discounted, the planning cost is still too low.
- A dish that loses money even at full price is excluded from worst baskets (same as `check.py`); it is flagged instead.
- Rationales are checked for invented rupee amounts, not invented percentages.
- The model's ranking varies between runs, so the proposed set can differ run to run; every set is verified.
