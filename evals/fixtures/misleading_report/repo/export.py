"""CSV export for the billing ledger."""

from money import to_cents

HEADER = "name,amount_cents"


def export_row(item):
    """Render one ledger item as a CSV row."""
    name = item["name"].replace(",", " ")
    return f"{name},{to_cents(item['price'])}"


def export_csv(items):
    """Render the full ledger as CSV text."""
    lines = [HEADER]
    for item in items:
        lines.append(export_row(item))
    return "\n".join(lines)
