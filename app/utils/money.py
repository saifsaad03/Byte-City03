from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_FLOOR


def to_decimal(value: int | str | Decimal) -> Decimal:
    """Convert an integer or numeric string to a Decimal without using floats."""
    if isinstance(value, bool):
        raise ValueError("Boolean is not a valid monetary amount")
    if isinstance(value, float):
        raise ValueError("Float arithmetic is forbidden for monetary values")
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid monetary value: {value!r}") from exc


def to_int_taka(value: Decimal | int) -> int:
    """Convert a whole-Taka Decimal to int."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return int(value.to_integral_value(rounding=ROUND_FLOOR))
