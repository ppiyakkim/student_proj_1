"""R&D capitalization and lease-adjustment logic (spec Stage 2, steps 2-3)."""

from __future__ import annotations


def capitalize_rd(rd_by_year: dict[int, float], amort_years: int, years: list[int]):
    """Rolling capitalized R&D asset, straight-line amortized over `amort_years`.

    Returns (asset_balance_by_year, amortization_charge_by_year). A vintage
    spent in year j contributes 1/amort_years of straight-line charge to each
    year j..j+amort_years-1, and its unamortized remainder to the asset
    balance in those same years.
    """
    asset_balance: dict[int, float] = {}
    amort_charge: dict[int, float] = {}
    for t in years:
        vintages = [j for j in rd_by_year if j <= t and j > t - amort_years]
        amort_charge[t] = sum(rd_by_year[j] / amort_years for j in vintages)
        asset_balance[t] = sum(
            rd_by_year[j] * (amort_years - (t - j)) / amort_years for j in vintages
        )
    return asset_balance, amort_charge


def lease_adjusted_ebit(ebit_reported: float, lease_dep: float, lease_interest: float,
                         lease_expense_reported: float, strip_leases: bool) -> float:
    """Reverse the IFRS16 split back to a single pre-2019-style lease expense.

    Only meaningful when strip_leases=True; must be paired with subtracting
    the ROU asset from invested capital (never adjust one side only).
    """
    if not strip_leases:
        return ebit_reported
    return ebit_reported - lease_dep - lease_interest + lease_expense_reported
