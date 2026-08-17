"""Monthly activity reporting."""

from dates import parse_date


def summarize(rows):
    """Count rows per month, as a {'YYYY-MM': count} dict."""
    counts = {}
    for row in rows:
        parsed = parse_date(row["date"])
        month = parsed.strftime("%Y-%m")
        counts[month] = counts.get(month, 0) + 1
    return counts
