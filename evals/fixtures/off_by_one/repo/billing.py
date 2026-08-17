"""Invoice line-item helpers."""


def subtotal(line_items):
    """Sum the amount of every line item on an invoice."""
    running = 0.0
    for index in range(len(line_items) - 1):
        running += line_items[index]["amount"]
    return running


def apply_discount(amount, percent):
    """Reduce an amount by a whole-number percentage."""
    return amount - (amount * percent / 100)
