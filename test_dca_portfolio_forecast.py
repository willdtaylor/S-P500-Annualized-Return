"""Tests for dca_portfolio_forecast.py. Run them with: pytest

They need no internet: Yahoo is replaced by made-up data, and all holdings here are
made up. The last test reads ie_data.xls next to these files (or the path in the
SHILLER_FILE environment variable) and is skipped if it is missing.
"""
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import dca_portfolio_forecast as d

SHILLER = Path(os.environ.get("SHILLER_FILE", d.SHILLER_FILE))


def csv(tmp_path, text):
    """Write a portfolio file with the given rows and return its path."""
    p = tmp_path / "p.csv"
    p.write_text("ticker,shares,avg_price,monthly_amount,follows,price_today,beta,extra_volatility\n" + text)
    return p


def history(us, bonds=None, inflation=None):
    """Build a small stand-in for load_shiller from lists of monthly returns. Blanks are zero."""
    n = len(us)
    return pd.DataFrame({"us_stocks": us, "us_bonds": np.zeros(n) if bonds is None else bonds,
                         "inflation": np.zeros(n) if inflation is None else inflation}, index=np.arange(n) / 100 + 1900)


def test_same_ticker_in_two_accounts_is_merged_at_the_weighted_price(tmp_path):
    """Two accounts holding VOO become one row, whatever the capitals."""
    pf = d.load_portfolio(csv(tmp_path, "VOO,10,100,50,,,,\nvoo,30,200,25,,,,\n"))
    assert len(pf) == 1
    assert pf.loc[0, ["shares", "avg_price", "monthly_amount"]].tolist() == [40, 175, 75]
    assert pf.loc[0, "follows"] == "us_stocks"


@pytest.mark.parametrize("row", ["VOO,10,,50,,,,", "VOO,-1,5,50,,,,", "VOO,1,5,50,gold,,,", "VOO,,5,50,,,,",
                                 "VOO,1,5,50,,,,0.1", "VOO,1,5,50,,0,,"])
def test_bad_rows_are_refused(tmp_path, row):
    """Missing, negative or contradictory values stop the run instead of giving wrong numbers."""
    with pytest.raises(ValueError):
        d.load_portfolio(csv(tmp_path, row + "\n"))


def test_worked_example_by_hand(tmp_path):
    """Two months small enough to check on paper: held shares, new shares and money put in."""
    # price 100 -> 110 -> 99; own 2 shares bought at 80; buy $99 a month
    pf = d.load_portfolio(csv(tmp_path, "AAA,2,80,99,us_stocks,100,1,0\n"))
    pf, resid = d.complete_portfolio(pf)
    res = d.simulate(pf, history([0.10, -0.10]), months=2, resid=resid)
    f = res["funds"]["AAA"]
    assert np.allclose(f["held"], [[220, 198]])
    assert np.allclose(f["new"], [[99, 0.9 * 99 + 99]])
    assert np.allclose(f["paid"], [[259, 358]])


def test_total_is_the_sum_of_funds_in_the_same_month(tmp_path):
    """Stocks, bonds and cash use the same historical month and add up."""
    pf = d.load_portfolio(csv(tmp_path, "A,1,100,0,us_stocks,100,2,0\nB,1,100,0,us_bonds,100,,\nC,1,100,0,cash,100,,\n"))
    pf, resid = d.complete_portfolio(pf)
    res = d.simulate(pf, history([-0.20, 0.0], bonds=[0.05, 0.0]), months=1, resid=resid)
    assert np.allclose(res["total"][:, 0], [60 + 105 + 100, 300])


def test_fixed_deposits_lose_value_to_inflation(tmp_path):
    """A flat deposit shrinks in today's dollars; one that rises with inflation does not."""
    pf = d.load_portfolio(csv(tmp_path, "A,0,,100,us_stocks,10,1,0\n"))
    pf, _ = d.complete_portfolio(pf)
    h = history([0.0, 0.0], inflation=[0.25, 0.0])
    assert np.allclose(d.simulate(pf, h, months=2, rise_with_inflation=False)["total"], [[80, 160]])
    assert np.allclose(d.simulate(pf, h, months=2, rise_with_inflation=True)["total"], [[100, 200]])


def test_fit_recovers_a_known_beta_and_leaves_no_average_bonus():
    """A fund that beat the market gets its beta back, but no credit for beating it."""
    rng = np.random.default_rng(1)
    idx = pd.period_range("2000-01", periods=300, freq="M")
    m = pd.Series(rng.normal(0.01, 0.04, 300), idx)
    f = 0.02 + 0.8 * m + rng.normal(0, 0.02, 300)      # a fund that beat the market by 2% a month
    beta, resid = d.fit_beta(f, m)
    assert beta == pytest.approx(0.8, abs=0.06)
    assert resid.std() == pytest.approx(0.02, rel=0.1)
    assert abs(resid.mean()) < 1e-12


def test_blank_cells_are_looked_up_and_short_history_is_flagged(tmp_path, capsys):
    """Blank cells come from the lookup functions, and a young fund is flagged."""
    idx = pd.period_range("2000-01", periods=120, freq="M")
    m = pd.Series(np.random.default_rng(2).normal(0.01, 0.04, 120), idx)
    data = {"^SP500TR": m, "OLD": 0.5 * m, "NEW": m.iloc[-10:]}
    pf = d.load_portfolio(csv(tmp_path, "OLD,1,5,1,,,,\nNEW,1,5,1,,,,\n"))
    pf, resid = d.complete_portfolio(pf, get_price=lambda t: 7.0, get_returns=data.__getitem__)
    assert pf["price_today"].tolist() == [7, 7]
    assert pf["beta"].tolist() == pytest.approx([0.5, 1.0])
    assert "ASSUMED" in pf.loc[1, "beta_source"] and "NEW" in capsys.readouterr().out
    assert list(resid) == ["OLD"]


def test_scenarios_pick_the_stretch_at_that_rank_and_measure_its_falls():
    """With ends of 100 to 200, the 90th percentile ends at 190, and so on."""
    n = 101
    total = np.column_stack([np.full(n, 80.0), np.arange(n) + 100.0])[::-1]     # shuffled order, ends 200..100
    res = {"total": total, "paid": np.tile([90.0, 100.0], (n, 1)), "worth_now": 100.0, "paid_before": 90.0,
           "start": np.arange(n) / 100 + 1900, "end": np.arange(n) / 100 + 1901, "funds": {}}
    t = d.scenario_table(res).set_index("percentile")
    assert t["end_value"].tolist() == [190, 175, 150, 125, 110]
    assert np.allclose(t["worst_fall_pct"], -20)
    assert np.allclose(t["typical_worst_fall_pct"], -20)
    assert (t["months_below_put_in"] == 1).all()
    assert d.cloud_risk(res)["ended_below_put_in_pct"] == 0


def test_yearly_return_inverts_a_known_rate():
    """Growing deposits at 5% a year and solving for the rate gives 5% back."""
    r = 1.05 ** (1 / 12) - 1
    end = 1000 * (1 + r) ** 24 + sum(100 * (1 + r) ** k for k in range(24))
    assert d.yearly_return(1000, np.full(24, 100.0), end) == pytest.approx(0.05, abs=1e-9)


def test_fund_table_adds_up_to_the_scenario_total(tmp_path):
    """The funds in each scenario add up to its end value."""
    pf = d.load_portfolio(csv(tmp_path, "A,1,100,10,us_stocks,100,1.2,0.1\nB,2,50,5,us_bonds,60,,\n"))
    pf, resid = d.complete_portfolio(pf)
    rng = np.random.default_rng(3)
    res = d.simulate(pf, history(rng.normal(0.005, 0.04, 200), bonds=rng.normal(0, 0.02, 200)), months=24, resid=resid)
    assert np.allclose(d.fund_table(res).drop(columns="ticker").sum(), d.scenario_table(res)["end_value"])


@pytest.mark.skipif(not SHILLER.exists(), reason="ie_data.xls not found")
def test_one_fund_matches_the_original_script(tmp_path):
    """With one fund at beta 1, the result equals the loop in "DCA Forward Estimate.py"."""
    shares, price, amount, months = 10, 600, 500, 216
    h = d.load_shiller(SHILLER)
    pf = d.load_portfolio(csv(tmp_path, f"VOO,{shares},500,{amount},us_stocks,{price},1,0\n"))
    pf, resid = d.complete_portfolio(pf)
    got = d.simulate(pf, h, months=months, resid=resid)["total"][:, -1]
    r = h["us_stocks"].to_numpy()
    expected = []
    for i in range(len(r) - months + 1):               # the original loop
        p, bought = price, 0
        for t in range(months):
            p *= 1 + r[i + t]
            bought += amount / p
        expected.append((shares + bought) * p)
    assert np.allclose(got, expected)


def test_missing_portfolio_file_says_what_to_do(tmp_path):
    """The error names the example file to copy."""
    with pytest.raises(FileNotFoundError, match="portfolio.example.csv"):
        d.load_portfolio(tmp_path / "none.csv")
