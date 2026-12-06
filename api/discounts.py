"""Discount helpers built strictly on the Money integer-cents type."""

from api.money import Money


def apply_percentage_discount(price: Money, percent: int) -> Money:
    """Return the discounted Money amount, rounded down to whole cents."""
    if not 0 <= percent <= 100:
        raise ValueError(f"percent must be between 0 and 100, got {percent}")
    discounted_cents = (price.cents * (100 - percent)) // 100
    return Money(discounted_cents, currency=price.currency)
