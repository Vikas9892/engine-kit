"""Paths, thresholds and names used across the planner. No logic here."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
# llm.env may sit next to the kit or inside it; first one found wins.
LLM_ENV_PATHS = (ROOT / "llm.env", ROOT.parent / "llm.env")

DATE_FMT = "%d/%m/%Y"
PLATFORMS = ("swiggy", "zomato")
GOLD_PLATFORM = "zomato"
GOLD_MOV_INR = 199            # check.py: Gold applies on any basket, lowest common MOV
OUTLET_RATING = 4.1           # from CO_FUNDED rules text; offer needs >= 4.2
CO_FUNDED_MIN_RATING = 4.2

COST_SPIKE_PCT = 25.0         # flag when food cost rises more than this vs the previous recorded day
THIN_MARGIN_PCT = 15.0        # flag when full-price margin is below this % of price
# shortcut: fixed ad budget under the ₹600 policy cap; upgrade to a sales-based budget when we track ad ROI
AD_BUDGET_INR = 400

ITEM_LEVEL = ("ITEM_PCT", "DOTD")
ORDER_LEVEL = ("PERCENT_CAP", "FLAT_OFF", "FREEBIE", "GOLD_EXTRA")
# Default ranking when the model's answer is unusable: one hero dish, Gold, an order offer, then dish discounts.
FALLBACK_PRIORITY = ("DOTD", "GOLD_EXTRA", "PERCENT_CAP", "ITEM_PCT", "BOGO", "FREEBIE", "FLAT_OFF", "ADS")
MAX_PROMOS_PER_DAY = 8
# Placed ahead of the model's ranking, one per app: the most common offer type, and dish discounts placed
# first would otherwise make every order offer unsafe (a discounted dish becomes the thinnest basket).
GUARANTEED_ORDER_OFFERS = ("PERCENT_CAP", "FLAT_OFF", "FREEBIE")

RATIONALE_MAX_CHARS = 600
LLM_MAX_TOKENS = 3000
LLM_TIMEOUT_S = 60
LLM_SDK_RETRIES = 3           # the SDK backs off and honours retry-after on 429s (Groq's per-minute limits)
OPENAI_MODEL = os.environ.get("PROMO_OPENAI_MODEL", "gpt-4o-mini")
GROQ_MODEL = os.environ.get("PROMO_GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
OPENAI_KEY_VAR = "OPEN_AI_API_KEY"
GROQ_KEY_VAR = "Groq_API_KEY"
FORCE_MOCK_VAR = "PROMO_LLM_MOCK"   # set to 1 to skip real providers (tests, offline runs)

# Costing (see costing.CostBook)
COST_LOOKBACK_DAYS = 7        # planning cost = highest believable cost in this window; older data is too stale to use
COST_DROP_PCT = 25.0          # flag a fall this big: often a typo or a one-off discounted invoice
MAX_FOOD_COST_RATIO = 1.0     # a recorded cost >= menu price is treated as a data error
FLOOR_EPSILON_INR = 0.01      # keep a paisa of headroom so float rounding can't put us exactly on the floor
