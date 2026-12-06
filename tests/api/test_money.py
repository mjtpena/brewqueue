"""Unit tests for the Money integer-cents type (BQ-012)."""

import pytest

from api.discounts import apply_percentage_discount
from api.money import Money


def test_money_rejects_float() -> None:
    with pytest.raises(TypeError, match="BQ-012"):
        Money(4.35)  # type: ignore[arg-type]


def test_money_from_dollars_exact() -> None:
    price = Money.from_dollars("4.35")
    assert price.cents == 435
    assert price.format() == "$4.35"


def test_money_discount_uses_integer_cents() -> None:
    flat_white = Money.from_dollars("4.50")
    discounted = apply_percentage_discount(flat_white, 10)
    assert discounted.cents == 405
    assert discounted.format() == "$4.05"


def test_money_rejects_more_than_two_decimals() -> None:
    with pytest.raises(ValueError, match="More than two decimal places"):
        Money.from_dollars("4.355")


def test_money_teaching_message_never_suggests_parsing_a_float() -> None:
    # Money(435.0) must not suggest from_dollars("435.0"): that is $435.00.
    with pytest.raises(TypeError) as excinfo:
        Money(435.0)  # type: ignore[arg-type]
    message = str(excinfo.value)
    assert 'Money.from_dollars("4.35")' in message
    assert "Money(435)" in message
    assert "435.0\")" not in message


@pytest.mark.parametrize(
    "raw", ["Infinity", "-Infinity", "NaN", "sNaN", "4,35", "", "four", "1e12"]
)
def test_money_from_dollars_rejects_non_amounts_with_value_error(raw: str) -> None:
    with pytest.raises(ValueError):
        Money.from_dollars(raw)


def test_money_from_dollars_requires_a_string() -> None:
    with pytest.raises(TypeError, match="BQ-012"):
        Money.from_dollars(4.35)  # type: ignore[arg-type]
