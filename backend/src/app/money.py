"""All money arithmetic. Integer paise in, integer paise out, no float and no Decimal.

The rule, for prices shown before tax:
1. A line is (price + options) x quantity.
2. Lines with the same tax rate are added up, then taxed once. GST is split into two
   equal halves, CGST and SGST, each rounded to the nearest paisa (half rounds up).
3. An offer's discount comes off before tax, shared over the tax rates by amount.
4. The order total is rounded to the nearest rupee (50 paise rounds up). The difference
   is kept as `round_off`, so the parts always add up to the total.

Whether this matches how a given restaurant must bill is for its accountant to confirm.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class PricedLine:
    unit_paise: int
    quantity: int
    tax_rate_bp: int

    def __post_init__(self) -> None:
        for name in ("unit_paise", "quantity", "tax_rate_bp"):
            value = getattr(self, name)
            if type(value) is not int:  # bool and float are both refused
                raise TypeError(f"{name} must be an int, got {type(value).__name__}")
            if value < 0:
                raise ValueError(f"{name} must not be negative")

    @property
    def total_paise(self) -> int:
        return self.unit_paise * self.quantity


@dataclass(frozen=True)
class Totals:
    subtotal_paise: int
    discount_paise: int
    cgst_paise: int
    sgst_paise: int
    round_off_paise: int
    total_paise: int


def divide_half_up(numerator: int, denominator: int) -> int:
    """Nearest whole number for non-negative input; exactly half goes up."""
    return (2 * numerator + denominator) // (2 * denominator)


def percent_of(amount_paise: int, basis_points: int) -> int:
    return divide_half_up(amount_paise * basis_points, 10_000)


def totals(lines: Iterable[PricedLine], discount_paise: int = 0) -> Totals:
    by_rate: dict[int, int] = {}
    for line in lines:
        by_rate[line.tax_rate_bp] = by_rate.get(line.tax_rate_bp, 0) + line.total_paise
    subtotal = sum(by_rate.values())
    if type(discount_paise) is not int or not 0 <= discount_paise <= subtotal:
        raise ValueError("discount must be whole paise, and at most the subtotal")
    # Each rate takes its part of the running total, so the parts are whole paise, add up to
    # the discount exactly, and are never more than the amount they come off.
    seen = taken = 0
    for rate, amount in sorted(by_rate.items()):
        seen += amount
        upto = discount_paise * seen // max(subtotal, 1)
        by_rate[rate] = amount - (upto - taken)
        taken = upto
    # A rate of 500 basis points is 5%, so each half is amount x 500 / 20000.
    half = sum(divide_half_up(amount * rate, 20_000) for rate, amount in by_rate.items())
    exact = subtotal - discount_paise + 2 * half
    total = divide_half_up(exact, 100) * 100
    return Totals(subtotal, discount_paise, half, half, total - exact, total)
