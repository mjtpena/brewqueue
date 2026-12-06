"""Exact integer-cents monetary value type (enforces rule BQ-012)."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

MAX_DOLLARS = Decimal("1000000000")


@dataclass(frozen=True, slots=True)
class Money:
    """Immutable monetary amount stored strictly as integer minor units."""

    cents: int
    currency: str = "AUD"

    def __post_init__(self) -> None:
        if type(self.cents) is not int:
            raise TypeError(
                f"BQ-012: Money got {self.cents!r}, not integer cents. "
                "Floats cannot hold most cents exactly. "
                'Fix: for dollars use Money.from_dollars("4.35"); '
                "for cents pass an int, e.g. Money(435). "
                "Never round a float. "
                "Docs: docs/rules/BQ-012.md"
            )

    @classmethod
    def from_dollars(cls, amount: str, currency: str = "AUD") -> "Money":
        """Parse a decimal dollar string such as '4.35' into exact cents."""
        if not isinstance(amount, str):
            raise TypeError(
                f"BQ-012: from_dollars needs a string such as "
                f'"4.35", got {amount!r}. Docs: docs/rules/BQ-012.md'
            )
        try:
            value = Decimal(amount)
        except InvalidOperation:
            raise ValueError(f"Not a dollar amount: {amount!r}") from None
        if not value.is_finite() or abs(value) >= MAX_DOLLARS:
            raise ValueError(f"Not a finite dollar amount: {amount!r}")
        scaled = value * 100
        if scaled != scaled.to_integral_value():
            raise ValueError(f"More than two decimal places: {amount}")
        return cls(int(scaled), currency=currency)

    def __add__(self, other: "Money") -> "Money":
        if self.currency != other.currency:
            raise ValueError(
                f"Cannot add {self.currency} and {other.currency}"
            )
        return Money(self.cents + other.cents, self.currency)

    def __sub__(self, other: "Money") -> "Money":
        if self.currency != other.currency:
            raise ValueError(
                f"Cannot subtract {other.currency} from {self.currency}"
            )
        return Money(self.cents - other.cents, self.currency)

    def format(self) -> str:
        """Render as a currency string such as '$4.50'."""
        sign = "-" if self.cents < 0 else ""
        abs_cents = abs(self.cents)
        return f"{sign}${abs_cents // 100}.{abs_cents % 100:02d}"
