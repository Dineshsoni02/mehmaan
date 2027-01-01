"""All money arithmetic. Integer paise in, integer paise out, no float and no Decimal.

The rule, for prices shown before tax:
1. A line is (price + options) x quantity.
2. Lines with the same tax rate are added up, then taxed once. GST is split into two
   equal halves, CGST and SGST, each rounded to the nearest paisa (half rounds up).
3. The order total is rounded to the nearest rupee (50 paise rounds up). The difference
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
    cgst_paise: int
    sgst_paise: int
    round_off_paise: int
    total_paise: int


def divide_half_up(numerator: int, denominator: int) -> int:
    """Nearest whole number for non-negative input; exactly half goes up."""
    return (2 * numerator + denominator) // (2 * denominator)


def totals(lines: Iterable[PricedLine]) -> Totals:
    by_rate: dict[int, int] = {}
    for line in lines:
        by_rate[line.tax_rate_bp] = by_rate.get(line.tax_rate_bp, 0) + line.total_paise
    subtotal = sum(by_rate.values())
    # A rate of 500 basis points is 5%, so each half is amount x 500 / 20000.
    half = sum(divide_half_up(amount * rate, 20_000) for rate, amount in by_rate.items())
    exact = subtotal + 2 * half
    total = divide_half_up(exact, 100) * 100
    return Totals(subtotal, half, half, total - exact, total)
