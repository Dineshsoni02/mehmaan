from __future__ import annotations

import ast
import random
from fractions import Fraction
from pathlib import Path

import pytest

import app.money
import app.orders
from app.money import PricedLine, divide_half_up, totals


def test_M_MON_01_total_with_options_is_exact() -> None:
    # 2 butter naan with extra butter (55 + 20), 1 dal makhani (240), 3 roti (25).
    lines = [PricedLine(7500, 2, 500), PricedLine(24000, 1, 500), PricedLine(2500, 3, 500)]
    t = totals(lines)
    assert t.subtotal_paise == 46500
    assert (t.cgst_paise, t.sgst_paise) == (1163, 1163)  # 1162.5 each, half rounds up
    assert (t.round_off_paise, t.total_paise) == (-26, 48800)
    assert all(type(v) is int for v in vars(t).values())


@pytest.mark.parametrize("bad", [(1.0, 1, 500), (100, 1.5, 500), (100, 1, 5.0), (True, 1, 0)])
def test_M_MON_01_floats_are_refused(bad: tuple[int, int, int]) -> None:
    with pytest.raises(TypeError):
        PricedLine(*bad)


def test_M_MON_01_no_float_or_true_division_in_the_money_path() -> None:
    for module in (app.money, app.orders):
        tree = ast.parse(Path(str(module.__file__)).read_text())
        for node in ast.walk(tree):
            assert not isinstance(node, ast.Div), f"{module.__name__} uses /"
            assert not (isinstance(node, ast.Constant) and isinstance(node.value, float))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in ("float", "round")


@pytest.mark.parametrize(
    ("amount", "rate", "half", "round_off", "total"),
    [
        (0, 500, 0, 0, 0),
        (19, 500, 0, -19, 0),  # 0.475 paise each
        (20, 500, 1, -22, 0),  # exactly half a paisa goes up
        (47, 500, 1, -49, 0),  # 49 paise goes down
        (48, 500, 1, 50, 100),  # 50 paise goes up
        (10000, 500, 250, 0, 10500),
        (10000, 0, 0, 0, 10000),
        (9999, 1800, 900, 1, 11800),
        (10000, 10000, 5000, 0, 20000),
    ],
)
def test_M_MON_02_tax_and_rounding_at_the_edges(
    amount: int, rate: int, half: int, round_off: int, total: int
) -> None:
    t = totals([PricedLine(amount, 1, rate)])
    assert (t.cgst_paise, t.sgst_paise, t.round_off_paise, t.total_paise) == (
        half,
        half,
        round_off,
        total,
    )


def test_M_MON_02_rule_holds_for_many_random_orders() -> None:
    """Compared with exact fractions, and independent of how lines are split or ordered."""
    rng = random.Random(7)
    for _ in range(2000):
        lines = [
            PricedLine(rng.randrange(0, 200_000), rng.randrange(1, 9), rng.choice((0, 500, 1800)))
            for _ in range(rng.randrange(1, 8))
        ]
        t = totals(lines)
        assert t.total_paise == t.subtotal_paise + t.cgst_paise + t.sgst_paise + t.round_off_paise
        assert t.total_paise % 100 == 0
        assert -49 <= t.round_off_paise <= 50
        exact = Fraction(sum(x.unit_paise * x.quantity * x.tax_rate_bp for x in lines), 20_000)
        assert abs(t.cgst_paise - exact) <= Fraction(3, 2)  # at most half a paisa per rate
        rng.shuffle(lines)
        singles = [
            PricedLine(x.unit_paise, 1, x.tax_rate_bp) for x in lines for _ in range(x.quantity)
        ]
        assert totals(lines) == totals(singles) == t


def test_divide_half_up() -> None:
    assert [divide_half_up(n, 10) for n in (0, 4, 5, 14, 15, 16)] == [0, 0, 1, 1, 2, 2]
