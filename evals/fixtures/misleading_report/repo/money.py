"""Currency helpers."""


def to_cents(amount):
    """Convert a decimal currency amount to whole cents."""
    return int(amount * 100)


def format_currency(cents):
    """Render whole cents as a display string."""
    return f"${cents // 100}.{cents % 100:02d}"
