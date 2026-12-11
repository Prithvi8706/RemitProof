"""Exact conversion between Decimal amounts and integer minor units (hundredths). Never rounds."""

from decimal import Decimal


MINOR_UNIT_PLACES = 2


def to_minor_units(amount: Decimal) -> int:
    if not isinstance(amount, Decimal):
        raise TypeError("amount must be a Decimal")
    if not amount.is_finite():
        raise ValueError("amount must be finite")
    sign, digits, exponent = amount.as_tuple()
    coefficient = 0
    for digit in digits:
        coefficient = coefficient * 10 + digit
    shift = exponent + MINOR_UNIT_PLACES
    if shift >= 0:
        magnitude = coefficient * 10 ** shift
    else:
        divisor = 10 ** (-shift)
        if coefficient % divisor != 0:
            raise ValueError(f"amount {amount} is not a whole number of minor units")
        magnitude = coefficient // divisor
    result = -magnitude if sign else magnitude
    if from_minor_units(result) != amount:
        raise ValueError(f"amount {amount} did not convert exactly")
    return result


def from_minor_units(minor: int) -> Decimal:
    if isinstance(minor, bool) or not isinstance(minor, int):
        raise TypeError("minor must be an int")
    sign = 1 if minor < 0 else 0
    digits = tuple(int(character) for character in str(abs(minor)))
    return Decimal((sign, digits, -MINOR_UNIT_PLACES))
