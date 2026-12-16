# Changes from the kit

Everything below was added on top of the kit as provided (first commit). Kit files left **unchanged**:
`check.py`, `promo/models.py`, `promo/llm.py`, everything in `data/`. Design and rules: [docs/DESIGN.md](docs/DESIGN.md).

## Result
`python check.py <date>` passes for all three dates: no promo loses money and every expected flag is present.

| Date | `check.py` | Expected flags found |
|---|---|---|
| 01/12/2026 | 0 losing promos | m16 loses money at full price |
| 02/12/2026 | 0 losing promos | m02 and m16 missing cost, m16 loses money at full price |
| 03/12/2026 | 0 losing promos | m07 cost spike, m16 loses money at full price |

This holds with a live model and fully offline (`PROMO_LLM_MOCK=1`). The test suite (`pytest -q`) has 51 tests.

## Commit 2 — Deterministic engine (no model involved)
| File | What it does |
|---|---|
| `promo/constants.py` | All thresholds and settings in one place |
| `promo/data_loader.py` | Reads the CSV/JSON once. Returns a cost for **every** menu dish (None when blank or when the row is missing), ignores rows for dishes not on the menu, parses dates in several formats |
| `promo/costing.py` | Decides which food cost to plan with: today's believable cost for eligibility; the highest believable cost of the last 7 days (recorded or rebuilt from the recipe) for margins. Never uses future dates |
| `promo/margin.py` | Pure margin formulas, identical to `check.py` |
| `promo/stacking.py` | Worst-case margin of each promo **given the whole plan** (item discounts, order offers, Gold, BOGO stacked). Builds the plan greedily, softening or dropping anything that would break the 5% floor; reasons are written in plain English |
| `promo/flags.py` | Flags missing costs, cost spikes and unusual drops, dishes that lose money at full price, thin margins, stacking risks, policy exclusions, unknown dishes in the cost sheet |
| `promo/candidates.py` | Every catalogue option that is safe on its own (per app), each with milder variants. Deal of the Day dish is kept out of other dish promos. Ads only if they break even. CO_FUNDED rejected (rating) |

## Commit 3 — Model step and `plan()`
| File | What it does |
|---|---|
| `promo/llm_provider.py` | Same `chat()` shape as the kit, backed by OpenAI then Groq, then the kit's mock. Keys from `llm.env` (git-ignored). Skips a provider for the run when it has no credit or a bad key |
| `promo/prompts.py` | Prompt text only |
| `promo/describe.py` | Promo headlines, the facts the model may quote (cost per worst order, sales rank, cost changes, average order vs minimum, why a promo was softened), template rationale |
| `promo/selector.py` | Model ranks the safe candidates, then writes rationales. Every reply is parsed and validated; one retry with the error; then a code fallback plus a flag |
| `promo/plan.py` | The pipeline: flags -> candidates -> model ranks -> one order offer per app first -> safe build -> rationales -> `Plan` |
| `requirements.txt`, `.gitignore` | `openai`, `python-dotenv`; `llm.env` never committed |
| `tests/` | Margins, flags, candidates, selector (bad JSON, unknown ids, invented rupees, missing cost line, Gold mentions), full plans for all dates (including a model that ranks everything in the worst order), and cost-data edge cases |

## Commit 5 — Graders' key first, and last month's mistake in today's numbers
| File | What it does |
|---|---|
| `promo/llm_provider.py` | If `ANTHROPIC_API_KEY` is set (as in the brief's setup), the kit's own `chat()` is tried first, then OpenAI, Groq and the mock |
| `promo/flags.py` | Replays the brief's story with the data: the dish where a week of 50% off would lose the most (Mutton Biryani: about ₹8,900 a week at November's sales), and the deepest discount it can safely take today (10%) |

## Edge cases handled (each has a test)
| Case | Handling |
|---|---|
| Missing food cost (m02/m16 on 02/12) | No promo on the dish; flagged; order offers still sized with it from recent invoices |
| Last invoice was discounted | Highest believable cost in the last 7 days is used |
| Today's invoice is suspiciously cheap | Planning uses the higher recent cost; the drop is flagged |
| Cost is 0, negative or above the menu price | Treated as missing and flagged |
| Dish has no row in the cost sheet | Flagged `missing_cost`, not silently skipped |
| Unknown dish in the cost sheet | Ignored and flagged, no crash |
| Dish with no cost history at all | Order-level offers blocked (worst case unknowable) and flagged |
| Later prices leaking into an earlier date | Never: only dates up to the plan date are used |
| BOGO dishes inside an order-offer basket | Counted at double food cost (`check.py` does not model this) |
| Deep dish discount making order offers unsafe | One order offer per app goes first; the dish discount is softened |
| Float rounding right on the floor | One paisa of headroom on every floor check |
| Dates like `3/12/2026` or `2026-12-03` | Accepted; an unknown date raises a clear error |
| Model returns prose, bad JSON, unknown ids, lowercase ids | Parsed tolerantly, retried once, then code fallback + flag |
| Model invents rupee amounts, skips the cost per order, mentions Gold when it is off | Rationale rejected, retried, then template |
| No safe promo at all | Empty plan with flags; the model is not called |

## How to run
```bash
pip install -r requirements.txt
# optional: llm.env next to the project with OPEN_AI_API_KEY=... and/or Groq_API_KEY=...
export PYTHONIOENCODING=utf-8      # Windows consoles: check.py prints ₹
python -m promo.plan 03/12/2026    # prints the plan as JSON
python check.py 03/12/2026         # verifies it
pytest -q
PROMO_LLM_MOCK=1 python check.py 02/12/2026   # fully offline
```
