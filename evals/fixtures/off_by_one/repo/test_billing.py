from billing import apply_discount, subtotal


def test_subtotal_of_one_item():
    assert subtotal([{"amount": 10.0}]) == 10.0


def test_apply_discount():
    assert apply_discount(200.0, 10) == 180.0
