"""Spec Stage 2 worked example: ROIIC[t] must use Investment[t-1], not Investment[t].

Hard-codes the exact toy table from the build spec and asserts the real
`metrics.roiic_from_series` function against it.
"""

import pytest

from metrics import roiic_from_series

YEARS = [2021, 2022, 2023, 2024]
NOPAT = {2021: 100, 2022: 110, 2023: 122, 2024: 128}
INVESTMENT = {2021: 50, 2022: 60, 2023: 55, 2024: 20}
# Invested capital large enough that the denominator floor never trips here.
INVESTED_CAPITAL = {2021: 1000, 2022: 1000, 2023: 1000, 2024: 1000}


def test_roiic_matches_spec_worked_example():
    roiic, excluded = roiic_from_series(NOPAT, INVESTMENT, INVESTED_CAPITAL, 0.01, YEARS)
    assert roiic[2022] == pytest.approx(0.20)
    assert roiic[2023] == pytest.approx(0.20)
    assert roiic[2024] == pytest.approx(0.10909, rel=1e-3)
    assert not any(excluded.values())


def test_roiic_does_not_use_same_year_investment():
    # Using Investment[t] instead of Investment[t-1] would give a different,
    # wrong answer for 2023 -- guard against that regression explicitly.
    roiic, _ = roiic_from_series(NOPAT, INVESTMENT, INVESTED_CAPITAL, 0.01, YEARS)
    wrong = (NOPAT[2023] - NOPAT[2022]) / INVESTMENT[2023]
    assert wrong != pytest.approx(roiic[2023])


def test_near_zero_denominator_is_excluded_not_computed():
    investment = {2021: 50, 2022: 0.1, 2023: 55, 2024: 20}
    invested_capital = {2021: 1000, 2022: 1000, 2023: 1000, 2024: 1000}
    roiic, excluded = roiic_from_series(NOPAT, investment, invested_capital, 0.01, YEARS)
    assert excluded[2023] is True
    assert roiic[2023] is None
