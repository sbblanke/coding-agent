from export import export_csv, export_row
from money import format_currency, to_cents


def test_to_cents_whole_amount():
    assert to_cents(10.00) == 1000


def test_to_cents_quarter():
    assert to_cents(0.25) == 25


def test_format_currency():
    assert format_currency(1999) == "$19.99"


def test_export_row_escapes_commas_in_names():
    assert export_row({"name": "Acme, Inc", "price": 5.00}) == "Acme  Inc,500"


def test_export_csv_has_a_header():
    csv = export_csv([{"name": "Widget", "price": 2.50}])

    assert csv.splitlines()[0] == "name,amount_cents"
