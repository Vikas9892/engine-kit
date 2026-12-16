"""Pure margin maths. Same formulas as check.py, so what we claim is what the grader recomputes.

All amounts in rupees per order. `fee` is commission + gateway as a fraction, charged on what the customer pays.
"""
from __future__ import annotations

from .constants import FLOOR_EPSILON_INR


def paid_price(price: float, disc_pct: float = 0, gold_pct: float = 0) -> float:
    """Item-level discount first, then Gold on top (they multiply, as on the apps)."""
    return price * (1 - disc_pct / 100.0) * (1 - gold_pct / 100.0)


def item_margin(price: float, cost: float, fee: float, disc_pct: float = 0, gold_pct: float = 0) -> float:
    return paid_price(price, disc_pct, gold_pct) * (1 - fee) - cost


def bogo_margin(price: float, cost: float, fee: float, gold_pct: float = 0) -> float:
    """Customer pays for one, restaurant cooks two; commission only on the paid unit."""
    return paid_price(price, 0, gold_pct) * (1 - fee) - 2 * cost


def order_margin(basket: float, discount: float, fc_ratio: float, fee: float, free_dish_cost: float = 0) -> float:
    """Basket of `basket` list rupees, `discount` off, food cost = fc_ratio * basket, plus any free dish."""
    return (basket - discount) * (1 - fee) - basket * fc_ratio - free_dish_cost


def passes_floor(margin: float, base: float, floor: float) -> bool:
    """Owner's rule: keep at least `floor` (e.g. 5%) of what the order is worth."""
    return margin >= floor * base + FLOOR_EPSILON_INR


def thinnest_viable(prices: dict[str, float], costs: dict[str, float | None], fee: float,
                    excluded: set[str], item_disc: dict[str, float] | None = None) -> tuple[str, float]:
    """(item, food-cost ratio) of the dish with the highest cost/price that still makes money at its
    (possibly item-discounted) price. A worst-case basket is assumed to be made only of this dish."""
    best: tuple[str, float] | None = None
    for it, c in costs.items():
        if c is None or it in excluded:
            continue
        p = prices[it] * (1 - (item_disc or {}).get(it, 0) / 100.0)
        if p * (1 - fee) - c <= 0:
            continue
        if best is None or c / p > best[1]:
            best = (it, c / p)
    if best is None:
        raise ValueError("no dish makes money at its listed price; cannot size order-level offers")
    return best
