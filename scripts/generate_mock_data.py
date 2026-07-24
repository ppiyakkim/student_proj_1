"""Generates the synthetic demo dataset at data/mock_financials.csv.

This is NOT real financial data for any of the named companies. It is a
deterministic, hand-built fixture shaped to exercise every filter and
adjustment in the spec (good compounders, a bank to exclude, an over-levered
name, a negative-EBITDA name, and an M&A-driven roll-up). Re-run this script
to regenerate the CSV if the shape needs to change.
"""

from __future__ import annotations

import csv
from pathlib import Path

YEARS = list(range(2016, 2025))  # 9 years of history

OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "mock_financials.csv"

FIELDS = [
    "ticker", "name", "sector", "currency", "year",
    "ebit", "tax_rate_reported", "rd_expense",
    "capex", "depreciation", "delta_nwc", "acquisitions",
    "rou_assets", "lease_dep", "lease_interest", "lease_expense_reported",
    "total_debt", "ebitda", "interest_expense", "total_assets",
    "market_cap_eur", "adtv_eur", "listing_date",
    "shares_out", "price", "eps", "beta", "weekly_return_years", "regression_r2",
]


def compounder_series(base_ebit, ebit_growth, rd_pct, capex_pct, sector,
                       ticker, name, currency, market_cap, adtv, shares):
    """Build a clean, low-volatility compounder: steady EBIT growth, modest
    capex/R&D relative to EBIT, small working-capital swings, no M&A."""
    rows = []
    ebit = base_ebit
    total_assets = base_ebit * 6.0
    for i, yr in enumerate(YEARS):
        rd_expense = ebit * rd_pct
        capex = ebit * capex_pct
        depreciation = capex * 0.5
        delta_nwc = ebit * 0.06
        acquisitions = 0.0
        rou_assets = ebit * 0.15
        lease_expense = ebit * 0.025
        lease_dep = lease_expense * 0.55
        lease_interest = lease_expense * 0.10
        ebitda = ebit + depreciation
        total_debt = ebitda * 1.2
        interest_expense = total_debt * 0.02
        total_assets *= (1 + ebit_growth * 0.8)
        price = market_cap / shares
        eps = (ebit * 1_000_000 * 0.76) / shares  # ebit is in EUR millions; shares is a raw count
        rows.append(dict(
            ticker=ticker, name=name, sector=sector, currency=currency, year=yr,
            ebit=round(ebit, 2), tax_rate_reported=0.24,
            rd_expense=round(rd_expense, 2), capex=round(capex, 2),
            depreciation=round(depreciation, 2), delta_nwc=round(delta_nwc, 2),
            acquisitions=acquisitions, rou_assets=round(rou_assets, 2),
            lease_dep=round(lease_dep, 2), lease_interest=round(lease_interest, 2),
            lease_expense_reported=round(lease_expense, 2),
            total_debt=round(total_debt, 2), ebitda=round(ebitda, 2),
            interest_expense=round(interest_expense, 2),
            total_assets=round(total_assets, 2),
            market_cap_eur=round(market_cap * (1 + 0.05 * i), 2),
            adtv_eur=adtv, listing_date="2000-01-01",
            shares_out=shares, price=round(price, 2), eps=round(eps, 2),
            beta=0.95, weekly_return_years=8, regression_r2=0.35,
        ))
        ebit *= (1 + ebit_growth)
    return rows


def bank_series():
    rows = []
    for yr in YEARS:
        rows.append(dict(
            ticker="BANKCO", name="Banco Continental", sector="Banks",
            currency="EUR", year=yr, ebit=500, tax_rate_reported=0.25,
            rd_expense=0, capex=50, depreciation=40, delta_nwc=0, acquisitions=0,
            rou_assets=100, lease_dep=10, lease_interest=2,
            lease_expense_reported=12, total_debt=20000, ebitda=540,
            interest_expense=400, total_assets=150000,
            market_cap_eur=8_000_000_000, adtv_eur=5_000_000,
            listing_date="1998-01-01", shares_out=1_000_000_000,
            price=8.0, eps=0.38, beta=1.1, weekly_return_years=8, regression_r2=0.3,
        ))
    return rows


def levered_series():
    """Passes universe filters but fails Stage 1 (debt/EBITDA too high, weak coverage)."""
    rows = []
    ebit = 120.0
    for yr in YEARS:
        ebitda = ebit + 30
        total_debt = ebitda * 5.5  # breaches 3.5x threshold
        interest_expense = total_debt * 0.045
        rows.append(dict(
            ticker="LEVERCO", name="Leverage Industries", sector="Capital Goods",
            currency="EUR", year=yr, ebit=round(ebit, 2), tax_rate_reported=0.26,
            rd_expense=5, capex=40, depreciation=30, delta_nwc=5, acquisitions=0,
            rou_assets=80, lease_dep=8, lease_interest=2, lease_expense_reported=10,
            total_debt=round(total_debt, 2), ebitda=round(ebitda, 2),
            interest_expense=round(interest_expense, 2), total_assets=1800,
            market_cap_eur=1_200_000_000, adtv_eur=2_000_000,
            listing_date="2005-01-01", shares_out=100_000_000,
            price=12.0, eps=0.9, beta=1.3, weekly_return_years=8, regression_r2=0.25,
        ))
        ebit *= 1.02
    return rows


def loss_series():
    """Negative EBITDA in the trailing period -> excluded in Stage 1."""
    rows = []
    for yr in YEARS:
        ebit = -50 if yr >= 2023 else 80
        ebitda = ebit + 20
        rows.append(dict(
            ticker="LOSSCO", name="Lossmaker Group", sector="Capital Goods",
            currency="EUR", year=yr, ebit=ebit, tax_rate_reported=0.24,
            rd_expense=10, capex=30, depreciation=25, delta_nwc=5, acquisitions=0,
            rou_assets=60, lease_dep=6, lease_interest=1, lease_expense_reported=8,
            total_debt=400, ebitda=ebitda, interest_expense=25, total_assets=1500,
            market_cap_eur=1_100_000_000, adtv_eur=1_800_000,
            listing_date="2003-01-01", shares_out=90_000_000,
            price=9.0, eps=0.3, beta=1.2, weekly_return_years=8, regression_r2=0.22,
        ))
    return rows


def rollup_series():
    """Passes health + ROIIC/spread but has top-quartile asset growth via
    heavy acquisitions -> flagged (not excluded) in Stage 4."""
    rows = []
    ebit = 150.0
    total_assets = 1200.0
    for yr in YEARS:
        acquisitions = 300.0  # large, M&A-driven
        total_assets *= 1.28  # aggressive growth via M&A
        ebitda = ebit + 40
        rows.append(dict(
            ticker="ROLLUP", name="Rollup Holdings", sector="Capital Goods",
            currency="EUR", year=yr, ebit=round(ebit, 2), tax_rate_reported=0.23,
            rd_expense=8, capex=60, depreciation=45, delta_nwc=15,
            acquisitions=acquisitions, rou_assets=90, lease_dep=9,
            lease_interest=2, lease_expense_reported=11, total_debt=round(ebitda * 3.0, 2),
            ebitda=round(ebitda, 2), interest_expense=round(ebitda * 3.0 * 0.025, 2),
            total_assets=round(total_assets, 2), market_cap_eur=2_500_000_000,
            adtv_eur=3_000_000, listing_date="2001-01-01", shares_out=120_000_000,
            price=20.0, eps=1.1, beta=1.15, weekly_return_years=8, regression_r2=0.3,
        ))
        ebit *= 1.09
    return rows


def decent_but_pricier_series(ticker, name, sector, base_ebit, ebit_growth, market_cap, shares):
    """A solid-but-unremarkable compounder: passes health + spread/persistence,
    but is priced expensively relative to its own quality, so it should rank
    below the flagship fixture names once sorted by valuation ratio."""
    return compounder_series(
        base_ebit=base_ebit, ebit_growth=ebit_growth, rd_pct=0.015, capex_pct=0.035,
        sector=sector, ticker=ticker, name=name, currency="EUR",
        market_cap=market_cap, adtv=5_000_000, shares=shares,
    )


def build_padding_universe():
    """Extra names so candidates_ranked.csv has enough breadth for 'top
    quartile' to be a meaningful cut, not a tautology over 5 rows."""
    specs = [
        ("PADA", "Padding Industrials A", "Capital Goods", 400, 0.065, 24_000_000_000, 150_000_000),
        ("PADB", "Padding Industrials B", "Capital Goods", 250, 0.06, 17_000_000_000, 120_000_000),
        ("PADC", "Padding Consumer C", "Household & Personal Products", 300, 0.055, 21_000_000_000, 140_000_000),
        ("PADD", "Padding Consumer D", "Household & Personal Products", 200, 0.06, 14_500_000_000, 100_000_000),
        ("PADE", "Padding Software E", "Software & Services", 150, 0.08, 20_000_000_000, 80_000_000),
        ("PADF", "Padding Software F", "Software & Services", 180, 0.07, 18_000_000_000, 90_000_000),
        ("PADG", "Padding Pharma G", "Pharmaceuticals, Biotechnology & Life Sciences", 350, 0.06, 29_000_000_000, 160_000_000),
        ("PADH", "Padding Semis H", "Semiconductors & Semiconductor Equipment", 280, 0.065, 25_000_000_000, 130_000_000),
        ("PADI", "Padding Industrials I", "Capital Goods", 320, 0.055, 20_500_000_000, 145_000_000),
        ("PADJ", "Padding Consumer J", "Household & Personal Products", 220, 0.06, 16_500_000_000, 110_000_000),
    ]
    rows = []
    for ticker, name, sector, base_ebit, growth, mcap, shares in specs:
        rows += decent_but_pricier_series(ticker, name, sector, base_ebit, growth, mcap, shares)
    return rows


def build():
    rows = []
    rows += compounder_series(1800, 0.11, 0.055, 0.09, "Semiconductors & Semiconductor Equipment",
                               "ASML", "ASML Holding", "EUR", 280_000_000_000, 400_000_000, 393_000_000)
    rows += compounder_series(3200, 0.09, 0.14, 0.06, "Pharmaceuticals, Biotechnology & Life Sciences",
                               "NOVOB", "Novo Nordisk", "DKK", 380_000_000_000, 350_000_000, 4_500_000_000)
    rows += compounder_series(350, 0.10, 0.02, 0.03, "Capital Goods",
                               "HLMA", "Halma plc", "GBP", 9_500_000_000, 20_000_000, 240_000_000)
    rows += compounder_series(120, 0.10, 0.01, 0.02, "Capital Goods",
                               "DPLM", "Diploma plc", "GBP", 4_800_000_000, 8_000_000, 90_000_000)
    rows += compounder_series(500, 0.07, 0.005, 0.025, "Capital Goods",
                               "BNZL", "Bunzl plc", "GBP", 10_500_000_000, 15_000_000, 300_000_000)
    rows += bank_series()
    rows += levered_series()
    rows += loss_series()
    rows += rollup_series()
    rows += build_padding_universe()
    return rows


def main():
    rows = build()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
    print(f"wrote {len(rows)} rows to {OUT_PATH}")


if __name__ == "__main__":
    main()
