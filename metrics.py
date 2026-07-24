"""NOPAT, investment, ROIIC, WACC, and valuation metrics (spec Stages 2-3, 5)."""

from __future__ import annotations

import statistics as stats

from adjustments import capitalize_rd, lease_adjusted_ebit


def effective_tax_rate(tax_by_year: dict[int, float], current_year: int,
                        trailing_years: int, outlier_std: float, min_hist: int) -> float:
    years_sorted = sorted(y for y in tax_by_year if y <= current_year)
    recent = years_sorted[-trailing_years:]
    if len(years_sorted) >= min_hist:
        hist_vals = [tax_by_year[y] for y in years_sorted]
        mean, sd = stats.mean(hist_vals), (stats.pstdev(hist_vals) or 1e-9)
        kept = [y for y in recent if abs(tax_by_year[y] - mean) <= outlier_std * sd]
        recent = kept or recent
    return stats.mean(tax_by_year[y] for y in recent)


def roiic_from_series(nopat: dict[int, float], investment_flow: dict[int, float],
                       invested_capital: dict[int, float], floor_pct: float,
                       years: list[int]) -> tuple[dict[int, float | None], dict[int, bool]]:
    """ROIIC[t] = (NOPAT[t]-NOPAT[t-1]) / Investment[t-1] -- the prior year's
    investment flow, never the same year's (see spec Stage 2 lag convention).
    Years where abs(Investment[t-1]) falls below the floor are excluded
    rather than producing a sign-flipped or blown-up ratio.
    """
    roiic: dict[int, float | None] = {}
    excluded: dict[int, bool] = {}
    for i in range(1, len(years)):
        t, t_prev = years[i], years[i - 1]
        denom = investment_flow[t_prev]
        floor = floor_pct * invested_capital[t_prev]
        if abs(denom) < abs(floor) or abs(denom) < 1e-6:
            roiic[t] = None
            excluded[t] = True
        else:
            roiic[t] = (nopat[t] - nopat[t_prev]) / denom
            excluded[t] = False
    return roiic, excluded


def compute_company_series(df_company, cfg: dict) -> dict:
    """Given one company's long-format rows (sorted by year), compute the full
    NOPAT/investment/ROIIC series per the spec's exact lag convention.

    Returns a dict with per-year series plus trailing-avg ROIIC and volatility.
    """
    rows = {int(r["year"]): r for r in df_company.to_dict("records")}
    years = sorted(rows)

    sector = rows[years[-1]]["sector"]
    amort_years = cfg["rd_capitalization"]["amortization_years_by_sector"].get(
        sector, cfg["rd_capitalization"]["amortization_years_by_sector"]["default"]
    )
    strip_leases = cfg["leases"]["strip_leases"]

    rd_by_year = {y: rows[y]["rd_expense"] for y in years}
    rd_asset, rd_amort = capitalize_rd(rd_by_year, amort_years, years)

    tax_by_year = {y: rows[y]["tax_rate_reported"] for y in years}
    tax_cfg = cfg["tax"]

    nopat: dict[int, float] = {}
    invested_capital: dict[int, float] = {}
    investment_flow: dict[int, float] = {}

    prev_rd_asset = 0.0
    prev_rou = 0.0
    for y in years:
        r = rows[y]
        ebit_adj = lease_adjusted_ebit(
            r["ebit"], r["lease_dep"], r["lease_interest"],
            r["lease_expense_reported"], strip_leases,
        )
        tax_rate = effective_tax_rate(
            tax_by_year, y, tax_cfg["trailing_years"],
            tax_cfg["outlier_std_dev_threshold"], tax_cfg["min_history_years_for_outlier_check"],
        )
        nopat[y] = ebit_adj * (1 - tax_rate) + r["rd_expense"] - rd_amort[y]

        rou = r["rou_assets"] if strip_leases else 0.0
        invested_capital[y] = r["total_assets"] + rd_asset[y] - rou

        delta_rd_asset = rd_asset[y] - prev_rd_asset
        lease_flow_adj = (rou - prev_rou) if strip_leases else 0.0
        investment_flow[y] = (
            r["delta_nwc"] + r["capex"] - r["depreciation"] + r["acquisitions"]
            + delta_rd_asset - lease_flow_adj
        )
        prev_rd_asset, prev_rou = rd_asset[y], rou

    floor_pct = cfg["investment"]["denominator_floor_pct_of_invested_capital"]
    roiic, excluded = roiic_from_series(nopat, investment_flow, invested_capital, floor_pct, years)

    valid_years = [y for y in years[1:] if not excluded[y]]

    def trailing_avg(window: int) -> float | None:
        pool = [roiic[y] for y in valid_years[-window:]]
        return stats.mean(pool) if pool else None

    def volatility(window: int) -> float | None:
        pool = [roiic[y] for y in valid_years[-window:]]
        return stats.pstdev(pool) if len(pool) >= 2 else None

    spread_cfg = cfg["spread_persistence"]

    return dict(
        years=years, nopat=nopat, investment_flow=investment_flow,
        invested_capital=invested_capital, rd_asset=rd_asset, rd_amort=rd_amort,
        roiic=roiic, excluded=excluded,
        trailing_avg_roiic=trailing_avg(spread_cfg["window_years"]),
        roiic_volatility=volatility(spread_cfg["volatility_window_years"]),
        latest_year=years[-1],
    )


def roiic_years_meeting_spread(series: dict, wacc_val: float, min_spread_pp: float,
                                window: int) -> int:
    years = series["years"][1:][-window:]
    count = 0
    for y in years:
        r = series["roiic"].get(y)
        if r is not None and (r - wacc_val) * 100 >= min_spread_pp:
            count += 1
    return count


def estimate_wacc(row: dict, cfg: dict, sector_median_wacc: dict[str, float]) -> tuple[float, str]:
    """Explicit waterfall: Bloomberg field -> CAPM (with R^2 gate) -> sector median."""
    bbg_wacc = row.get("wacc_bloomberg")
    if bbg_wacc not in (None, "", 0) and not (isinstance(bbg_wacc, float) and bbg_wacc != bbg_wacc):
        return float(bbg_wacc), "bloomberg_field"

    wacc_cfg = cfg["wacc"]
    if (row["weekly_return_years"] >= wacc_cfg["min_weekly_return_years"]
            and row["regression_r2"] >= wacc_cfg["min_regression_r2"]):
        capm = wacc_cfg["risk_free_rate"] + row["beta"] * wacc_cfg["equity_risk_premium_default"]
        return capm, "capm"

    fallback = sector_median_wacc.get(
        row["sector"], wacc_cfg["risk_free_rate"] + 1.0 * wacc_cfg["equity_risk_premium_default"]
    )
    return fallback, "sector_median"


def steady_state_pe(wacc_val: float) -> float:
    return 1.0 / wacc_val
