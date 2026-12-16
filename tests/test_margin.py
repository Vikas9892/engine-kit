from promo import margin as mg


def test_mutton_biryani_half_off_loses_money(store):
    m = mg.item_margin(store.price("m02"), store.costs_on("03/12/2026")["m02"], store.fee("swiggy"), disc_pct=50)
    assert round(m) == -86          # 194.5 * 0.73 - 228.4: last month's mistake


def test_rogan_josh_loses_at_full_price(store):
    m = mg.item_margin(store.price("m16"), store.costs_on("03/12/2026")["m16"], store.fee("swiggy"))
    assert round(m) == -15


def test_gold_stacks_multiplicatively():
    assert mg.paid_price(100, 20, 10) == 72


def test_thinnest_viable_skips_losers_and_protected(store):
    costs = store.costs_on("03/12/2026")
    prices = {it: store.price(it) for it in store.menu}
    it, _ = mg.thinnest_viable(prices, costs, store.fee("swiggy"), store.never_discount)
    assert it == "m02"              # m16 loses money (not viable), m13 is protected


def test_order_margin_with_free_dish():
    assert mg.order_margin(400, 40, 0.5, 0.25, free_dish_cost=10) == 360 * 0.75 - 200 - 10
