"""Date parsing shared by the report and import paths."""

from datetime import datetime


def parse_date(value):
    """Parse a YYYY-MM-DD string into a date.

    Raises ValueError if the value is not a valid date. Callers that want to
    tolerate missing dates should check before calling.
    """
    return datetime.strptime(value.strip(), "%Y-%m-%d").date()
