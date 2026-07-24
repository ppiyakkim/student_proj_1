"""Orchestrates Stages 0-6 of the European Compounder Screener."""

from __future__ import annotations

import statistics as stats
from pathlib import Path

import pandas as pd
import yaml

from data_source import MockDataSource
from metrics import compute_company_series, estimate_wacc, roiic_years_meeting_spread, steady_state_pe

OUT_DIR = Path("output")


def load_config(path: str = "config.yaml") -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def stage0_universe(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    latest_year = df["year"].max()
    latest = df[df["year"] == latest_year].copy()
    latest["listing_date"] = pd.to_datetime(latest["listing_date"])
    as_of = pd.Timestamp(f"{latest_year}-12-31")
    latest["listing_age_years"] = (as_of - latest["listing_date"]).dt.days / 365.25

    u = cfg["universe"]
    keep = (
        (latest["market_cap_eur"] >= u["min_market_cap_eur"])
        & (latest["adtv_eur"] >= u["min_adtv_eur"])
        & (latest["listing_age_years"] >= u["min_listing_age_years"])
        & (~latest["sector"].isin(u["excluded_sectors"]))
    )
    universe = latest.loc[keep, [
        "ticker", "name", "sector", "market_cap_eur", "adtv_eur", "listing_date",
    ]].reset_index(drop=True)
    return universe


def stage1_financial_health(df: pd.DataFrame, universe: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    latest_year = df["year"].max()
    latest = df[df["year"] == latest_year].set_index("ticker")
    fh = cfg["financial_health"]

    survivors = []
    for ticker in universe["ticker"]:
        row = latest.loc[ticker]
        debt_ebitda = row["total_debt"] / row["ebitda"] if row["ebitda"] else float("inf")
        coverage = row["ebit"] / row["interest_expense"] if row["interest_expense"] else float("inf")
        if fh["exclude_negative_ebitda"] and row["ebitda"] < 0:
            continue
        if debt_ebitda > fh["max_debt_to_ebitda"]:
            continue
        if coverage < fh["min_interest_coverage"]:
            continue
        survivors.append(ticker)
    return universe[universe["ticker"].isin(survivors)].reset_index(drop=True)


def stage2_roiic(df: pd.DataFrame, survivors: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, dict]:
    detail_rows = []
    series_by_ticker = {}
    for ticker in survivors["ticker"]:
        company_df = df[df["ticker"] == ticker].sort_values("year")
        series = compute_company_series(company_df, cfg)
        series_by_ticker[ticker] = series
        for y in series["years"]:
            detail_rows.append(dict(
                ticker=ticker, year=y,
                nopat_adj=series["nopat"][y],
                investment_flow=series["investment_flow"][y],
                roiic=series["roiic"].get(y),
                roiic_excluded=series["excluded"].get(y, False),
                rd_asset_balance=series["rd_asset"][y],
                lease_toggle=cfg["leases"]["strip_leases"],
            ))
    return pd.DataFrame(detail_rows), series_by_ticker


def stage3_spread_persistence(df: pd.DataFrame, survivors: pd.DataFrame, series_by_ticker: dict,
                               cfg: dict) -> pd.DataFrame:
    latest_year = df["year"].max()
    latest = df[df["year"] == latest_year].set_index("ticker")
    spread_cfg = cfg["spread_persistence"]

    # First pass: WACC for names that pass the CAPM R^2 gate, to seed sector medians.
    capm_waccs_by_sector: dict[str, list[float]] = {}
    for ticker in survivors["ticker"]:
        row = latest.loc[ticker].to_dict()
        row["wacc_bloomberg"] = None
        wacc_cfg = cfg["wacc"]
        if row["weekly_return_years"] >= wacc_cfg["min_weekly_return_years"] and \
           row["regression_r2"] >= wacc_cfg["min_regression_r2"]:
            capm = wacc_cfg["risk_free_rate"] + row["beta"] * wacc_cfg["equity_risk_premium_default"]
            capm_waccs_by_sector.setdefault(row["sector"], []).append(capm)
    sector_median_wacc = {s: stats.median(v) for s, v in capm_waccs_by_sector.items()}

    rows = []
    for ticker in survivors["ticker"]:
        row = latest.loc[ticker].to_dict()
        row["wacc_bloomberg"] = None
        wacc_val, wacc_source = estimate_wacc(row, cfg, sector_median_wacc)
        series = series_by_ticker[ticker]
        trailing_avg = series["trailing_avg_roiic"]
        spread = (trailing_avg - wacc_val) if trailing_avg is not None else None
        years_meeting = roiic_years_meeting_spread(
            series, wacc_val, spread_cfg["min_spread_pp"], spread_cfg["window_years"]
        )
        passes_spread = years_meeting >= spread_cfg["min_years_meeting_spread"]
        rows.append(dict(
            ticker=ticker, sector=row["sector"], wacc=wacc_val, wacc_source=wacc_source,
            trailing_avg_roiic=trailing_avg, spread=spread,
            years_meeting_spread=years_meeting, passes_spread_persistence=passes_spread,
            roiic_volatility=series["roiic_volatility"],
        ))
    out = pd.DataFrame(rows)

    # Volatility z-score relative to sector cohort (flag, don't hard-exclude).
    out["vol_zscore"] = float("nan")
    out["vol_flag"] = False
    for sector, grp in out.groupby("sector"):
        vols = grp["roiic_volatility"].dropna()
        if len(vols) < 2:
            continue
        median_v, sd_v = vols.median(), (vols.std(ddof=0) or 1e-9)
        for idx in grp.index:
            v = out.loc[idx, "roiic_volatility"]
            if pd.notna(v):
                z = (v - median_v) / sd_v
                out.loc[idx, "vol_zscore"] = z
                out.loc[idx, "vol_flag"] = z > spread_cfg["volatility_zscore_flag_threshold"]
    return out


def stage4_asset_growth(df: pd.DataFrame, tickers: list[str], cfg: dict) -> pd.DataFrame:
    ag_cfg = cfg["asset_growth"]
    window = ag_cfg["cagr_window_years"]
    rows = []
    for ticker in tickers:
        company_df = df[df["ticker"] == ticker].sort_values("year")
        years = company_df["year"].tolist()
        if len(years) <= window:
            cagr = None
        else:
            start = company_df[company_df["year"] == years[-1 - window]]["total_assets"].iloc[0]
            end = company_df[company_df["year"] == years[-1]]["total_assets"].iloc[0]
            cagr = (end / start) ** (1 / window) - 1 if start > 0 else None
        rows.append(dict(ticker=ticker, asset_growth_cagr=cagr))
    out = pd.DataFrame(rows)
    if ag_cfg["flag_top_quartile"] and out["asset_growth_cagr"].notna().any():
        q75 = out["asset_growth_cagr"].quantile(0.75)
        out["asset_growth_flag"] = out["asset_growth_cagr"] >= q75
    else:
        out["asset_growth_flag"] = False
    return out


def stage5_valuation(df: pd.DataFrame, tickers: list[str], wacc_by_ticker: dict[str, float]) -> pd.DataFrame:
    latest_year = df["year"].max()
    latest = df[df["year"] == latest_year].set_index("ticker")
    rows = []
    for ticker in tickers:
        row = latest.loc[ticker]
        actual_pe = row["price"] / row["eps"] if row["eps"] else None
        ss_pe = steady_state_pe(wacc_by_ticker[ticker])
        ratio = actual_pe / ss_pe if actual_pe is not None else None
        rows.append(dict(
            ticker=ticker, actual_pe=actual_pe, steady_state_pe=ss_pe, valuation_ratio=ratio,
            market_cap_eur=row["market_cap_eur"], adtv_eur=row["adtv_eur"],
        ))
    return pd.DataFrame(rows)


def run(config_path: str = "config.yaml", data_csv: str = "data/mock_financials.csv") -> pd.DataFrame:
    cfg = load_config(config_path)
    df = MockDataSource(data_csv).fetch_universe_financials()

    universe = stage0_universe(df, cfg)
    survivors = stage1_financial_health(df, universe, cfg)
    roiic_detail, series_by_ticker = stage2_roiic(df, survivors, cfg)
    spread_df = stage3_spread_persistence(df, survivors, series_by_ticker, cfg)
    spread_survivors = spread_df[spread_df["passes_spread_persistence"]]
    growth_df = stage4_asset_growth(df, spread_survivors["ticker"].tolist(), cfg)
    wacc_by_ticker = dict(zip(spread_df["ticker"], spread_df["wacc"]))
    val_df = stage5_valuation(df, spread_survivors["ticker"].tolist(), wacc_by_ticker)

    candidates = (
        survivors.merge(spread_df.drop(columns=["sector"]), on="ticker")
        .merge(growth_df, on="ticker", how="left")
        .merge(val_df, on="ticker", how="left", suffixes=("", "_val"))
    )
    candidates = candidates[candidates["passes_spread_persistence"]].copy()
    candidates = candidates.sort_values("valuation_ratio", ascending=True).reset_index(drop=True)
    candidates.insert(0, "rank", range(1, len(candidates) + 1))

    OUT_DIR.mkdir(exist_ok=True)
    universe.to_csv(OUT_DIR / "universe.csv", index=False)
    roiic_detail.to_csv(OUT_DIR / "roiic_detail.csv", index=False)
    candidates.to_csv(OUT_DIR / "candidates_ranked.csv", index=False)
    write_report(candidates, cfg)
    return candidates


def write_report(candidates: pd.DataFrame, cfg: dict) -> None:
    top_n = cfg["output"]["top_n_report"]
    lines = [
        "# Compounder Screener — Candidate Shortlist",
        "",
        "**Caveats:** this is a screening/ranking tool on today's universe, not a "
        "backtest — survivorship/look-ahead bias applies (see spec). Data below is "
        "synthetic demo data, not live Bloomberg output.",
        "",
        "| Rank | Ticker | Sector | Trailing ROIIC | WACC | Spread | Vol z | Asset CAGR | P/E ratio |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for _, r in candidates.head(top_n).iterrows():
        lines.append(
            f"| {r['rank']} | {r['ticker']} | {r['sector']} | "
            f"{r['trailing_avg_roiic']:.1%} | {r['wacc']:.1%} | {r['spread']:.1%} | "
            f"{r['vol_zscore']:.2f} | "
            f"{'' if pd.isna(r.get('asset_growth_cagr')) else format(r['asset_growth_cagr'], '.1%')}"
            f"{' (flag)' if r.get('asset_growth_flag') else ''} | "
            f"{r['valuation_ratio']:.2f} |"
        )
    (OUT_DIR / "report.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    result = run()
    print(result[["rank", "ticker", "sector", "trailing_avg_roiic", "wacc", "spread",
                   "valuation_ratio"]].to_string(index=False))
