"""Ingest of vendor-supplied record files."""

from dates import parse_date


class ImportError_(Exception):
    """Raised when a vendor file cannot be trusted."""


def load_records(rows):
    """Validate and return vendor rows.

    A vendor file is rejected outright if any row carries an unusable date:
    a partial import would leave the ledger in a state nobody can reconcile.
    """
    loaded = []
    for index, row in enumerate(rows):
        try:
            parsed = parse_date(row["date"])
        except ValueError as error:
            raise ImportError_(f"row {index} has an invalid date") from error
        loaded.append({"date": parsed, "amount": row["amount"]})
    return loaded
