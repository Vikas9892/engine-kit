import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["PROMO_LLM_MOCK"] = "1"   # never call a real model from tests

from promo.data_loader import DataStore  # noqa: E402

DATES = ("01/12/2026", "02/12/2026", "03/12/2026")


@pytest.fixture(scope="session")
def store():
    return DataStore()
