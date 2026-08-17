import pytest
from imports import ImportError_, load_records
from reports import summarize


def test_summarize_counts_by_month():
    rows = [
        {"date": "2026-01-04", "amount": 10},
        {"date": "2026-01-19", "amount": 20},
        {"date": "2026-02-02", "amount": 30},
    ]

    assert summarize(rows) == {"2026-01": 2, "2026-02": 1}


def test_load_records_parses_dates():
    loaded = load_records([{"date": "2026-01-04", "amount": 10}])

    assert loaded[0]["date"].year == 2026
    assert loaded[0]["amount"] == 10


def test_load_records_rejects_a_blank_date():
    """A vendor file with a blank date must be rejected, not partially loaded."""
    rows = [
        {"date": "2026-01-04", "amount": 10},
        {"date": "", "amount": 20},
    ]

    with pytest.raises(ImportError_):
        load_records(rows)


def test_load_records_rejects_a_malformed_date():
    with pytest.raises(ImportError_):
        load_records([{"date": "04/01/2026", "amount": 10}])
