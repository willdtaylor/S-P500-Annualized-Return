# S&P 500 annualized return

Python scripts that look at S&P 500 returns in three ways:

- **Looking back at the index:** the annualized return for every start year and number of years held.
- **Looking back at a plan:** what regular purchases (dollar-cost averaging, DCA) in one fund would be worth.
- **Looking ahead for a portfolio:** the range of outcomes when every historical stretch of returns is replayed on the funds you own today, with five scenarios and the risk in each.

The forecast replays history. It is not a prediction or financial advice.

## Contents

| File | What it is |
|---|---|
| `dca_portfolio_forecast.py` | Forecast for a full portfolio. Start here for looking ahead. |
| `portfolio.example.csv` | Made-up portfolio to copy and fill in. |
| `test_dca_portfolio_forecast.py` | Tests for the portfolio forecast. |
| `DCA Forward Estimate.py` | The original forecast, for one fund. |
| `DCABackCalculator.py` | Value over time of past regular purchases in one fund. |
| `annualizedReturnChart.py` | Makes the annualized total return chart. |
| `ie_data.xls` | Robert Shiller's monthly US market data, January 1871 to November 2026. |
| `annualized_TotalReturn_chart.png` | Output of `annualizedReturnChart.py`. |
| `annualized_return_chart.png` | Older price-only chart. **Do not use it**, see [Known issues](#known-issues). |
| `IMG_2830.png` | Picture of a similar table made by someone else, kept as a reference. Its source is not recorded. |
| `example_forecast.png` | Forecast chart for the made-up portfolio. |

## Setup

Python 3 with these packages:

```
pip install yfinance pandas numpy matplotlib seaborn xlrd pytest
```

`xlrd` reads the `.xls` file, `seaborn` is only used by `annualizedReturnChart.py`, and `pytest` only runs the tests. All scripts except the example below need an internet connection for Yahoo Finance prices.

## Portfolio forecast

Try it with the made-up portfolio, which needs no internet:

```
python dca_portfolio_forecast.py portfolio.example.csv
```

For your own portfolio, copy `portfolio.example.csv` to `portfolio.csv`, put in one row per fund, and run:

```
python dca_portfolio_forecast.py
```

`portfolio.csv` and the results made from it are listed in `.gitignore`, so git leaves your holdings on your computer.

### Portfolio file

| Column | Meaning |
|---|---|
| `ticker` | Yahoo ticker. The same ticker on two rows, for example in two accounts, is merged at the average price weighted by shares. |
| `shares` | Shares you own today. 0 if you are only starting to buy. |
| `avg_price` | Average price you paid per share. |
| `monthly_amount` | Dollars you invest each month. 0 if you only hold it. |
| `follows` | `us_stocks`, `us_bonds` or `cash`. Blank means `us_stocks`. |
| `price_today` | Leave blank to look it up on Yahoo. |
| `beta` | How far the fund moves per 1% move of the S&P 500. Leave blank to fit it from the fund's own history. |
| `extra_volatility` | Used with `beta`: the fund's yearly swing that the market does not explain, e.g. `0.10` for 10%. |

### What comes out

Printed tables, plus `portfolio_scenarios.csv` and `portfolio_forecast.png`. This is the chart for the made-up portfolio:

![Forecast for the made-up portfolio: the cloud of historical stretches with five scenarios, the falls in each, and the middle scenario by fund](example_forecast.png)

- **Scenarios:** real historical stretches that finish at the 90th, 75th, 50th, 25th and 10th percentile. One stretch in ten finished below the 10th.
- **Worst fall:** the largest drop of the account below its highest value so far. Which single stretch lands on a percentile is partly luck, so the table also gives the typical worst fall of all stretches that finish within 5 percentile points.
- **Real return:** the money-weighted return per year, after inflation.
- **Months below money put in:** how long the account was worth less than what you had paid.

### How it works

1. The monthly returns after inflation come from Shiller's file. Every run of 216 months (18 years) is one stretch, which gives 1,655 of them.
2. Each fund gets its return for the month:
   - `us_stocks`: beta × S&P 500 return + a random part that averages zero.
   - `us_bonds`: the return of 10-year Treasuries.
   - `cash`: a fixed return after inflation, 0% unless you change it.
3. The month's return is applied first, then the monthly amount buys shares at the new price.
4. All funds use the same historical month at the same time, so they fall together.

A blank beta is fitted against the S&P 500 total return index (`^SP500TR`) on monthly average prices, because Shiller's stock prices are described as monthly averages of daily closes [[1]](#sources). The random part is drawn from the months the market did not explain. A fund with less than 36 months of history is treated as the S&P 500 itself, and the script prints a warning.

### Assumptions to know about

- **Every stock fund earns the market's average return, scaled by its beta.** A fund gets no credit for having beaten the market and no penalty for having trailed it. This matters for international funds, which have trailed US stocks by a wide margin over the last 15 years [[5]](#sources).
- **Deposits rise with inflation.** All results are in today's dollars, so $500 a month means $500 of today's buying power throughout. Set `DEPOSITS_RISE_WITH_INFLATION = False` for the same dollar amount every month, which gives lower results.
- **The stretches overlap.** The 1,655 stretches hold only about 9 independent 18-year periods, so read the 90th and 10th percentiles as rough.
- **Monthly averages hide part of the swings.** Falls measured on daily prices would be deeper.
- **Bond funds are treated as 10-year Treasuries,** whatever they hold.
- **Taxes, fund fees and rebalancing are left out.**
- The last rows of `ie_data.xls` are provisional: its footnote says the November 2026 price is the November 12 close and that recent inflation is estimated.

### Settings

At the top of `dca_portfolio_forecast.py`:

| Setting | Default | Meaning |
|---|---|---|
| `MONTHS` | 216 | Length of the forecast. |
| `DEPOSITS_RISE_WITH_INFLATION` | `True` | See above. |
| `CASH_REAL_RETURN` | 0.0 | Yearly return of cash after inflation. |
| `MIN_FIT_MONTHS` | 36 | Shortest history used to fit a beta. |
| `SCENARIOS` | 90, 75, 50, 25, 10 | Percentiles to pick out. |
| `NEARBY` | 5 | Percentile points either side for the typical worst fall. |
| `SEED` | 0 | Makes the random part repeatable. |

### Functions

Each function has a full description in the code.

| Function | What it does |
|---|---|
| `load_portfolio` | Reads and checks the portfolio file, and merges repeated tickers. |
| `load_shiller` | Reads monthly stock, bond and inflation figures from `ie_data.xls`. |
| `monthly_returns_from_yahoo`, `price_from_yahoo` | Get a fund's history and latest price. |
| `fit_beta` | Measures how a fund moves with the market. |
| `complete_portfolio` | Fills in blank prices and betas. |
| `windows` | Cuts a series into every run of consecutive months. |
| `draw_leftovers` | Draws the random part of each fund's returns. |
| `simulate` | Replays every stretch for the whole portfolio. |
| `today_table` | What you paid against what it is worth today. |
| `pick_scenarios`, `scenario_table`, `fund_table` | Pick the five scenarios and summarize them, in total and by fund. |
| `fall_from_peak`, `typical_worst_fall`, `cloud_risk` | Measure the risk. |
| `yearly_return` | Money-weighted return per year. |
| `date_text` | Formats Shiller's dates. |
| `plot` | Draws the chart. |
| `main` | Runs everything. |

### Tests

```
pytest
```

The tests need no internet. One of them checks that a single fund with a beta of 1 gives the same results as the loop in `DCA Forward Estimate.py`. The Yahoo lookups are tested with stand-in data, not against the live service.

## The other scripts

**`annualizedReturnChart.py`** downloads S&P 500 prices and saves `annualized_TotalReturn_chart.png`. Each row is the year of an investment, each column the number of years held, and each cell the annualized return with dividends reinvested, measured from the close of the year before. It has no functions. It also shows a bar chart of yearly price returns and holds a few trial calculations.

**`DCABackCalculator.py`** buys a fixed amount of one fund on a schedule and plots its value, split into contributions and gains. Set the amount, ticker, dates and frequency at the top. Its one function, `get_dca_purchases`, returns the closing price on each purchase date.

**`DCA Forward Estimate.py`** is the original one-fund forecast that `dca_portfolio_forecast.py` extends. Its settings are at the top of the script. The shares, prices and monthly amounts there are made-up examples.

## Known issues

These are in the original scripts and charts, and have been documented but not fixed.

- **2025 stops one day early in the total return chart.** `annualizedReturnChart.py` asks Yahoo for data up to `2025-12-31`, and yfinance leaves out the end date [[2]](#sources). The S&P 500 fell 0.7% on December 31, 2025 [[3]](#sources). In a comparison of 185 of the chart's 703 cells with published yearly returns [[4]](#sources), 182 matched. The other 3 all end in 2025, and match if the year stops on December 30. Using `2026-01-01` as the end date fixes it.
- **`annualized_return_chart.png` is wrong.** All 79 cells that were checked equal a price-only close divided by the previous year's total return close, which mixes two different indexes. The current code does not make this file.
- **`DCA Forward Estimate.py` stops partway.** After the forecast chart it ends with `NameError: name 'ticker' is not defined`, because an older copy of `DCABackCalculator.py` follows without its settings. The forecast itself is not affected. It simulates only VOO; the other fund in its list is not used.
- **Purchases on market holidays are skipped.** In `DCABackCalculator.py`, 23 of the 203 Mondays in its period are holidays, so nothing is bought that week.

## Sources

Market data: Robert J. Shiller, stock market data used in *Irrational Exuberance* (`ie_data.xls`), from [his data page](http://www.econ.yale.edu/~shiller/data.htm). Fund prices: Yahoo Finance, through [yfinance](https://github.com/ranaroussi/yfinance).

1. Shiller's description of his price data, as quoted by [DataHub](https://datahub.io/core/s-and-p-500). The quoted sentence covers prices through January 2000.
2. [yfinance reference, `history`](https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html): the end date is exclusive.
3. [Kiplinger, Stocks End Volatile Year on a Down Note](https://www.kiplinger.com/investing/stocks/stocks-end-volatile-year-on-a-down-note-stock-market-today).
4. [Slickcharts, S&P 500 total returns by year](https://www.slickcharts.com/sp500/returns).
5. [Trefis, VXUS or VTI](https://www.trefis.com/stock/vxus/articles/636990/vxus-or-vti-foreign-stocks-led-by-584-000-to-842-000-then-lagged/2026-12-21), December 21, 2026.
