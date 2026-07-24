"""Known-compounder fixture test (spec 'Testing' section).

Runs the full pipeline against the bundled synthetic dataset and asserts a
concrete, automatable bar: at least 3 of the 5 known-compounder fixture names
must land in the top quartile of candidates_ranked.csv. This is a stand-in
for real financial data -- see scripts/generate_mock_data.py.
"""

from pathlib import Path

import pipeline

FIXTURE_TICKERS = {"ASML", "NOVOB", "HLMA", "DPLM", "BNZL"}


def test_known_compounders_rank_in_top_quartile(tmp_path, monkeypatch):
    monkeypatch.chdir(Path(__file__).resolve().parent.parent)
    candidates = pipeline.run()

    n = len(candidates)
    top_quartile_cutoff = max(1, round(n * 0.25))
    top_quartile = set(candidates.head(top_quartile_cutoff)["ticker"])

    hits = FIXTURE_TICKERS & top_quartile
    assert len(hits) >= 3, (
        f"only {len(hits)}/5 known compounders in top quartile "
        f"(top {top_quartile_cutoff} of {n}): {top_quartile}"
    )


def test_bank_and_unhealthy_names_are_excluded():
    candidates = pipeline.run()
    excluded_tickers = {"BANKCO", "LEVERCO", "LOSSCO"}
    assert excluded_tickers.isdisjoint(set(candidates["ticker"]))
