"""Forward estimate for a whole portfolio of monthly (DCA) investments.

Extends "DCA Forward Estimate.py" from one fund to a full portfolio. It starts
from the shares you own today and what you paid for them, adds a monthly amount
per fund, and replays every historical stretch of market returns in Shiller's
ie_data.xls. From all those stretches it picks five real ones by where they
finish (90th, 75th, 50th, 25th and 10th percentile; 10th means one stretch in ten
finished lower) and reports the risk along the way for each.

Usage
    python dca_portfolio_forecast.py                         uses portfolio.csv
    python dca_portfolio_forecast.py portfolio.example.csv   uses another file

Input
    ie_data.xls     Shiller's workbook, next to this file.
    portfolio.csv   One row per fund. The columns are:
        ticker            Yahoo ticker. The same ticker twice, for example in two
                          accounts, is merged into one fund.
        shares            shares you own today (0 if you are only starting to buy)
        avg_price         average price you paid per share
        monthly_amount    what you invest each month (0 if you only hold it)
        follows           us_stocks, us_bonds or cash (blank means us_stocks)
        price_today       optional: leave blank to look it up on Yahoo
        beta              optional: leave blank to fit it from the fund's history
        extra_volatility  optional, used with beta: yearly swing not explained by
                          the US market, e.g. 0.10 for 10%

Output, written next to this file
    portfolio_forecast.png    the cloud, the five scenarios and their falls
    portfolio_scenarios.csv   the scenario table
    The same tables are also printed.

How each fund gets its returns
    us_stocks  beta x S&P 500 return + the fund's own random part. The random part
               averages zero, so no fund is assumed to beat (or lag) the market
               because it did so recently.
    us_bonds   Shiller's 10-year Treasury total return.
    cash       CASH_REAL_RETURN per year after inflation.
All funds use the same historical month at the same time, so they fall together.

All results are in today's dollars. This replays history; it is not a prediction,
and it leaves out taxes, fund fees and rebalancing.
"""
from pathlib import Path

import numpy as np
import pandas as pd

# ---------- settings ----------

HERE = Path(__file__).parent if "__file__" in globals() else Path.cwd()
SHILLER_FILE = HERE / "ie_data.xls"
PORTFOLIO_FILE = HERE / "portfolio.csv"
MONTHS = 216                       # 18 years, as in the original script
DEPOSITS_RISE_WITH_INFLATION = True  # False = the same dollar amount every month
CASH_REAL_RETURN = 0.0             # per year, after inflation
MIN_FIT_MONTHS = 36                # shortest history used to fit beta
SCENARIOS = (90, 75, 50, 25, 10)   # percentiles of the final value to pick out
NEARBY = 5                          # percentile points either side, for each scenario's typical risk
SEED = 0                           # makes the random part repeatable

COLUMNS = ["ticker", "shares", "avg_price", "monthly_amount", "follows",
           "price_today", "beta", "extra_volatility"]
FOLLOWS = ("us_stocks", "us_bonds", "cash")


# ---------- inputs ----------

def load_portfolio(path):
    """Read the portfolio file, check it, and merge repeated tickers.

    Parameters
    ----------
    path : str or Path
        CSV file with the columns described at the top of this script.

    Returns
    -------
    pandas.DataFrame
        One row per ticker with the columns in COLUMNS. When a ticker is listed more
        than once, shares and monthly amounts are added up and avg_price becomes the
        average weighted by shares. Optional cells left blank stay NaN.

    Raises
    ------
    FileNotFoundError
        If the file does not exist.
    ValueError
        If a required column or number is missing, a value is out of range, or two rows
        for the same ticker disagree.
    """
    if not Path(path).exists():
        raise FileNotFoundError(f"{path} not found: copy portfolio.example.csv to portfolio.csv and fill it in")
    df = pd.read_csv(path, skipinitialspace=True)
    df.columns = df.columns.str.strip()
    missing = [c for c in COLUMNS[:4] if c not in df]
    if missing:
        raise ValueError(f"{path} is missing: {', '.join(missing)}")
    for c in COLUMNS:
        if c not in df:
            df[c] = np.nan
    df["ticker"] = df["ticker"].astype(str).str.strip().str.upper()
    df["follows"] = df["follows"].astype(object).where(df["follows"].notna(), "us_stocks")
    df["follows"] = df["follows"].astype(str).str.strip().str.lower()
    numeric = [c for c in COLUMNS if c not in ("ticker", "follows")]
    df[numeric] = df[numeric].apply(pd.to_numeric)

    for _, row in df.iterrows():
        t = row["ticker"]
        if row["follows"] not in FOLLOWS:
            raise ValueError(f"{t}: follows must be one of {', '.join(FOLLOWS)}")
        if pd.isna(row["shares"]) or pd.isna(row["monthly_amount"]):
            raise ValueError(f"{t}: shares and monthly_amount need a number (0 is fine)")
        if row["shares"] < 0 or row["monthly_amount"] < 0:
            raise ValueError(f"{t}: shares and monthly_amount can't be negative")
        if row["shares"] > 0 and not row["avg_price"] > 0:
            raise ValueError(f"{t}: avg_price is needed because you own shares")
        if pd.notna(row["price_today"]) and row["price_today"] <= 0:
            raise ValueError(f"{t}: price_today must be above zero")
        if pd.notna(row["extra_volatility"]) and pd.isna(row["beta"]):
            raise ValueError(f"{t}: extra_volatility needs beta as well")

    rows = []
    for t, g in df.groupby("ticker", sort=False):
        for c in ("follows", "price_today", "beta", "extra_volatility"):
            if g[c].dropna().nunique() > 1:
                raise ValueError(f"{t} appears twice with a different {c}")
        shares = g["shares"].sum()
        paid = (g["shares"] * g["avg_price"].fillna(0)).sum()
        row = {c: (g[c].dropna().iloc[0] if g[c].notna().any() else np.nan) for c in COLUMNS}
        row.update(ticker=t, shares=shares, monthly_amount=g["monthly_amount"].sum(),
                   avg_price=paid / shares if shares > 0 else np.nan)
        rows.append(row)
    return pd.DataFrame(rows, columns=COLUMNS)


def load_shiller(path):
    """Read monthly returns and inflation from Shiller's workbook.

    Parameters
    ----------
    path : str or Path
        Location of ie_data.xls. Only the "Data" sheet is used.

    Returns
    -------
    pandas.DataFrame
        One row per month, indexed by Shiller's date (1871.02 is February 1871), with:
        us_stocks : S&P Composite total return after inflation
        us_bonds  : 10-year Treasury total return after inflation
        inflation : change in the consumer price index
        All are fractions, so 0.01 is 1%.
    """
    raw = pd.read_excel(path, sheet_name="Data", header=None, skiprows=8)
    raw = raw.apply(pd.to_numeric, errors="coerce")
    raw = raw[raw[0].notna()]
    # Column letters in the sheet: A date, E CPI, J real total return price, S real total bond returns
    levels = pd.DataFrame({"date": raw[0], "inflation": raw[4],
                           "us_stocks": raw[9], "us_bonds": raw[18]}).dropna()
    out = levels[["us_stocks", "us_bonds", "inflation"]].pct_change()
    out.index = levels["date"].round(2)
    return out.dropna()


def monthly_returns_from_yahoo(ticker):
    """Get a fund's monthly returns from Yahoo, built the way Shiller builds his.

    Daily closes (adjusted for dividends and splits) are averaged by month before the
    change is taken, because Shiller's prices are monthly averages. The first month
    and the current month are left out, since they are usually incomplete.

    Parameters
    ----------
    ticker : str
        Yahoo ticker, e.g. "VXUS" or "^SP500TR".

    Returns
    -------
    pandas.Series
        Monthly returns as fractions, before inflation, indexed by month.

    Raises
    ------
    ValueError
        If Yahoo returns no prices.
    """
    import yfinance as yf
    close = yf.Ticker(ticker).history(period="max", auto_adjust=True)["Close"].dropna()
    if close.empty:
        raise ValueError(f"Yahoo returned no prices for {ticker}")
    close.index = close.index.tz_localize(None)
    monthly = close.groupby(close.index.to_period("M")).mean()
    this_month = pd.Timestamp.today().to_period("M")
    monthly = monthly[monthly.index < this_month].iloc[1:]  # full months only
    return monthly.pct_change().dropna()


def price_from_yahoo(ticker):
    """Get the latest closing price of a ticker from Yahoo.

    Raises ValueError if Yahoo returns nothing; fill in price_today in that case.
    """
    import yfinance as yf
    close = yf.Ticker(ticker).history(period="5d")["Close"].dropna()
    if close.empty:
        raise ValueError(f"Yahoo returned no price for {ticker}: fill in price_today")
    return float(close.iloc[-1])


# ---------- how each fund moves with the market ----------

def fit_beta(fund, market):
    """Measure how a fund moves with the market, by least squares.

    Parameters
    ----------
    fund, market : pandas.Series
        Monthly returns with matching indexes. Only shared months are used.

    Returns
    -------
    (float, pandas.Series) or None
        beta : the fund's move per 1% move of the market
        resid : the part of each month the market does not explain. It averages zero,
            because the fund's past out- or underperformance is removed on purpose.
        None if there are fewer than MIN_FIT_MONTHS shared months.
    """
    both = pd.concat([fund, market], axis=1, join="inner").dropna()
    if len(both) < MIN_FIT_MONTHS:
        return None
    f, m = both.iloc[:, 0], both.iloc[:, 1]
    beta = ((f - f.mean()) * (m - m.mean())).sum() / ((m - m.mean()) ** 2).sum()
    resid = (f - f.mean()) - beta * (m - m.mean())
    return float(beta), resid


def complete_portfolio(pf, get_price=price_from_yahoo, get_returns=monthly_returns_from_yahoo):
    """Fill in the blank prices and betas of a portfolio.

    A beta given in the file is used as it is. A blank one is fitted against the
    S&P 500 total return index (^SP500TR). A fund with too little history is treated
    as the S&P 500 itself, and a warning is printed.

    Parameters
    ----------
    pf : pandas.DataFrame
        Output of load_portfolio.
    get_price, get_returns : callable
        Functions that take a ticker and return its price or its monthly returns. They
        default to Yahoo and can be swapped, which is how the tests run offline.

    Returns
    -------
    (pandas.DataFrame, dict)
        The table with price_today, beta and extra_volatility filled in, plus a
        beta_source column; and the unexplained monthly returns of each fitted fund.
    """
    pf, resid, market = pf.copy(), {}, None
    pf["beta_source"] = ""
    for i, row in pf.iterrows():
        t = row["ticker"]
        if pd.isna(row["price_today"]):
            pf.loc[i, "price_today"] = get_price(t)
        if row["follows"] != "us_stocks":
            continue
        if pd.notna(row["beta"]):
            pf.loc[i, "beta_source"] = "from portfolio.csv"
            pf.loc[i, "extra_volatility"] = 0.0 if pd.isna(row["extra_volatility"]) else row["extra_volatility"]
            continue
        if market is None:
            market = get_returns("^SP500TR")
        fit = fit_beta(get_returns(t), market)
        if fit is None:
            pf.loc[i, ["beta", "extra_volatility", "beta_source"]] = [1.0, 0.0, "ASSUMED: history too short"]
            print(f"WARNING {t}: under {MIN_FIT_MONTHS} months of history, treated as the S&P 500 itself")
        else:
            pf.loc[i, "beta"], resid[t] = fit
            pf.loc[i, "extra_volatility"] = resid[t].std() * 12 ** 0.5
            pf.loc[i, "beta_source"] = f"fitted on {len(resid[t])} months"
    return pf, resid


# ---------- the simulation ----------

def windows(x, months):
    """Return every run of `months` consecutive values of x, one per row.

    A series of N values gives N - months + 1 rows, each starting one month later.
    """
    return np.lib.stride_tricks.sliding_window_view(np.asarray(x, float), months)


def draw_leftovers(pf, resid, shape, rng):
    """Draw the random part of each fund's returns, the part the market does not explain.

    Fitted funds draw from their own past leftovers. They share the same drawn months
    when their histories overlap enough, so two technology stocks still move together.
    Funds with a beta typed into the file use a normal distribution with their
    extra_volatility instead.

    Parameters
    ----------
    pf : pandas.DataFrame
        Output of complete_portfolio.
    resid : dict or None
        Unexplained monthly returns per ticker, from complete_portfolio.
    shape : tuple of int
        (stretches, months) to draw.
    rng : numpy.random.Generator
        Source of randomness.

    Returns
    -------
    dict
        Ticker to an array of the given shape. Funds without a random part are left out.
    """
    out = {}
    if resid:
        table = pd.DataFrame(resid)
        common = table.dropna()
        if len(common) >= MIN_FIT_MONTHS:
            pick = rng.integers(0, len(common), shape)
            out = {t: common[t].to_numpy()[pick] for t in common}
        else:
            for t in table:
                x = table[t].dropna().to_numpy()
                out[t] = x[rng.integers(0, len(x), shape)]
    for _, row in pf.iterrows():
        t = row["ticker"]
        if t not in out and row["follows"] == "us_stocks" and row["extra_volatility"] > 0:
            out[t] = rng.normal(0, row["extra_volatility"] / 12 ** 0.5, shape)
    return out


def simulate(pf, shiller, months=MONTHS, resid=None, rise_with_inflation=DEPOSITS_RISE_WITH_INFLATION, seed=SEED):
    """Replay every historical stretch of `months` months for the whole portfolio.

    Each month the fund prices move first, then that month's deposit buys shares at the
    new price, as in the original script.

    Parameters
    ----------
    pf : pandas.DataFrame
        Output of complete_portfolio.
    shiller : pandas.DataFrame
        Output of load_shiller.
    months : int
        Length of the forecast.
    resid : dict or None
        Unexplained monthly returns per ticker, from complete_portfolio.
    rise_with_inflation : bool
        True if deposits rise with inflation, so they keep their value in today's
        dollars. False if the same dollar amount goes in every month, so each deposit
        is worth less over time.
    seed : int
        Makes the random part repeatable.

    Returns
    -------
    dict
        All arrays are (stretches, months) in today's dollars unless noted.
        total : value of the portfolio
        paid : money put in so far, including what today's shares cost
        funds : per ticker, a dict of held (shares owned today), new (shares bought from
            now on) and paid
        start, end : first and last month of each stretch, one value per stretch
        paid_before : what today's shares cost, one number
        worth_now : what today's shares are worth, one number

    Raises
    ------
    ValueError
        If the history is shorter than `months` or a price is missing.
    """
    if len(shiller) < months:
        raise ValueError(f"The history has {len(shiller)} months, fewer than the {months} asked for")
    if pf["price_today"].isna().any():
        raise ValueError("price_today is missing: run complete_portfolio first")
    us = windows(shiller["us_stocks"], months)
    bonds = windows(shiller["us_bonds"], months)
    prices_rise = np.cumprod(1 + windows(shiller["inflation"], months), axis=1)
    deposit_value = np.ones_like(us) if rise_with_inflation else 1 / prices_rise
    leftovers = draw_leftovers(pf, resid, us.shape, np.random.default_rng(seed))

    funds = {}
    for _, row in pf.iterrows():
        t = row["ticker"]
        if row["follows"] == "us_bonds":
            r = bonds
        elif row["follows"] == "cash":
            r = np.full_like(us, (1 + CASH_REAL_RETURN) ** (1 / 12) - 1)
        else:
            r = row["beta"] * us + leftovers.get(t, 0.0)
        price = row["price_today"] * np.cumprod(1 + np.maximum(r, -0.99), axis=1)
        deposits = row["monthly_amount"] * deposit_value
        new_shares = np.cumsum(deposits / price, axis=1)      # bought at each month's price
        paid_before = row["shares"] * (0 if pd.isna(row["avg_price"]) else row["avg_price"])
        funds[t] = {"held": row["shares"] * price,             # shares you own today
                    "new": new_shares * price,                 # shares bought from now on
                    "paid": paid_before + np.cumsum(deposits, axis=1)}
    dates = np.asarray(shiller.index)
    return {"start": dates[:len(us)], "end": dates[months - 1:], "funds": funds,
            "paid_before": (pf["shares"] * pf["avg_price"].fillna(0)).sum(),
            "worth_now": (pf["shares"] * pf["price_today"]).sum(),
            "total": sum(f["held"] + f["new"] for f in funds.values()),
            "paid": sum(f["paid"] for f in funds.values())}


# ---------- results ----------

def today_table(pf):
    """Compare what you paid with what it is worth today, per fund and in total.

    Takes the output of complete_portfolio and returns a DataFrame with paid, worth_now,
    gain (dollars) and gain_pct. gain_pct is blank for a fund you do not own yet.
    """
    t = pf[["ticker", "shares", "avg_price", "price_today"]].copy()
    t["paid"] = pf["shares"] * pf["avg_price"].fillna(0)
    t["worth_now"] = pf["shares"] * pf["price_today"]
    total = {"ticker": "TOTAL", "paid": t["paid"].sum(), "worth_now": t["worth_now"].sum()}
    t = pd.concat([t, pd.DataFrame([total])], ignore_index=True)
    t["gain"] = t["worth_now"] - t["paid"]
    t["gain_pct"] = (100 * t["gain"] / t["paid"]).where(t["paid"] > 0)
    return t


def pick_scenarios(res, percentiles=SCENARIOS):
    """Find the real historical stretch at each percentile of the final value.

    Parameters
    ----------
    res : dict
        Output of simulate.
    percentiles : sequence of int
        Percentiles to pick, 0 to 100.

    Returns
    -------
    dict
        Percentile to the row number of that stretch in the arrays of res.
    """
    order = np.argsort(res["total"][:, -1], kind="stable")
    return {p: int(order[round(p / 100 * (len(order) - 1))]) for p in percentiles}


def fall_from_peak(res):
    """Measure how far the account sits below its highest value so far.

    Returns an array (stretches, months) from 0 (at a new high) down to -1 (all lost).
    Today's value counts as the first high. Deposits are included, so they soften the
    falls compared with those of the market itself.
    """
    value = np.column_stack([np.full(len(res["total"]), res["worth_now"]), res["total"]])
    peak = np.maximum.accumulate(value, axis=1)
    return (value / np.where(peak > 0, peak, 1) - (peak > 0))[:, 1:]


def typical_worst_fall(res, percentile, nearby=NEARBY):
    """Median worst fall of all the stretches that finish near a percentile.

    Which single stretch lands exactly on a percentile is partly luck, and so is its
    worst fall. This is the steadier number to plan around.

    Parameters
    ----------
    res : dict
        Output of simulate.
    percentile : float
        Where the scenario finishes, 0 to 100.
    nearby : float
        How many percentile points either side to include.

    Returns
    -------
    float
        The fall as a fraction, e.g. -0.30.
    """
    end = res["total"][:, -1]
    lo, hi = np.percentile(end, [max(percentile - nearby, 0), min(percentile + nearby, 100)])
    return float(np.median(fall_from_peak(res)[(end >= lo) & (end <= hi)].min(axis=1)))


def yearly_return(start, deposits, end):
    """Yearly return that turns today's value plus the deposits into the end value.

    This is the money-weighted return (internal rate of return), found by bisection. It
    is after inflation when the inputs are in today's dollars.

    Parameters
    ----------
    start : float
        Value today.
    deposits : array
        Deposit made at the end of each month.
    end : float
        Value after the last deposit.

    Returns
    -------
    float
        Return per year as a fraction, e.g. 0.05.
    """
    n = len(deposits)
    left = np.arange(n - 1, -1, -1)           # months each deposit stays invested
    lo, hi = -0.5, 0.5
    for _ in range(100):
        r = (lo + hi) / 2
        too_low = start * (1 + r) ** n + (deposits * (1 + r) ** left).sum() < end
        lo, hi = (r, hi) if too_low else (lo, r)
    return (1 + r) ** 12 - 1


def date_text(d):
    """Turn a Shiller date into text: 1871.02 becomes "1871-02"."""
    return f"{d:.2f}".replace(".", "-")


def scenario_table(res, percentiles=SCENARIOS):
    """Summarize the result and the risk of each scenario.

    Takes the output of simulate and returns a DataFrame with one row per percentile:
        percentile              where the stretch finishes among all of them
        history                 the months that were replayed
        end_value               value at the end
        put_in                  what today's shares cost plus all deposits
        gain                    end_value - put_in
        real_return_pct         money-weighted return per year, after inflation
        worst_fall_pct          largest fall from a high in this stretch
        typical_worst_fall_pct  the same for stretches that finish nearby
        months_below_put_in     months the account was worth less than the money put in
    """
    fall, rows = fall_from_peak(res), []
    for p, i in pick_scenarios(res, percentiles).items():
        value, paid = res["total"][i], res["paid"][i]
        deposits = np.diff(paid, prepend=res["paid_before"])
        rows.append({"percentile": p, "history": f"{date_text(res['start'][i])} to {date_text(res['end'][i])}",
                     "end_value": value[-1], "put_in": paid[-1], "gain": value[-1] - paid[-1],
                     "real_return_pct": 100 * yearly_return(res["worth_now"], deposits, value[-1]),
                     "worst_fall_pct": 100 * fall[i].min(),
                     "typical_worst_fall_pct": 100 * typical_worst_fall(res, p),
                     "months_below_put_in": int((value < paid).sum())})
    return pd.DataFrame(rows)


def fund_table(res, percentiles=SCENARIOS):
    """Show what each fund is worth at the end of each scenario.

    Takes the output of simulate and returns a DataFrame with one row per fund and one
    column per percentile. Each column adds up to that scenario's end_value.
    """
    picks = pick_scenarios(res, percentiles)
    t = pd.DataFrame({f"{p}th": [f["held"][i, -1] + f["new"][i, -1] for f in res["funds"].values()]
                      for p, i in picks.items()})
    t.insert(0, "ticker", list(res["funds"]))
    return t


def cloud_risk(res):
    """Measure risk across every stretch, not only the scenarios picked out.

    Returns a dict of percentages:
        ended_below_put_in_pct     share of stretches that ended below the money put in
        typical_worst_fall_pct     median worst fall
        one_in_ten_worst_fall_pct  fall that one stretch in ten reached or exceeded
    """
    fall = fall_from_peak(res).min(axis=1)
    return {"ended_below_put_in_pct": 100 * np.mean(res["total"][:, -1] < res["paid"][:, -1]),
            "typical_worst_fall_pct": 100 * np.median(fall),
            "one_in_ten_worst_fall_pct": 100 * np.percentile(fall, 10)}


def plot(res, path, months=MONTHS, percentiles=SCENARIOS):
    """Draw the forecast chart and save it.

    The top panel shows the cloud of all stretches with the scenarios on it, the middle
    row how far each scenario fell below its high, and the bottom panel the middle
    scenario by fund.

    Parameters
    ----------
    res : dict
        Output of simulate.
    path : str or Path
        Image file to write.
    months : int
        Length of the forecast; must match the one given to simulate.
    percentiles : sequence of int
        Scenarios to draw.

    Returns
    -------
    matplotlib.figure.Figure
    """
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter, PercentFormatter
    ink, soft, grid, blue, orange = "#191919", "#666666", "#e7e7e7", "#257de0", "#f47230"

    def money(x, _=None):
        """Short dollar label, e.g. $250K. The second argument is matplotlib's tick position."""
        return f"${x/1e6:.2f}M" if abs(x) >= 999_500 else f"${x/1e3:.0f}K" if abs(x) >= 1000 else f"${x:.0f}"

    def shade(p):
        """Color of a scenario: blue above the middle, orange below, stronger further out."""
        if p == 50:
            return ink
        base = plt.matplotlib.colors.to_rgb(blue if p > 50 else orange)
        strength = 1.0 if abs(p - 50) >= 40 else 0.6
        return tuple(1 - strength * (1 - c) for c in base)

    picks, fall = pick_scenarios(res, percentiles), fall_from_peak(res)
    names, n = list(res["funds"]), len(picks)
    years = np.arange(1, months + 1) / 12
    total, paid = res["total"], np.median(res["paid"], axis=0)
    fig = plt.figure(figsize=(9, 10.4 + 0.4 * len(names)), constrained_layout=True)
    gs = fig.add_gridspec(3, n, height_ratios=[5.5, 2.1, 1.1 + 0.5 * len(names)])
    ax, bx = fig.add_subplot(gs[0, :]), fig.add_subplot(gs[2, :])

    # 1. the cloud and the scenarios
    ax.fill_between(years, total.min(0), total.max(0), color=blue, alpha=0.07, lw=0)
    ax.fill_between(years, *np.percentile(total, [10, 90], axis=0), color=blue, alpha=0.10, lw=0)
    ends = [(paid[-1], "Money put in", soft)]
    ax.plot(years, paid, color=soft, lw=1.5, ls=(0, (6, 4)))
    for p, i in picks.items():
        ax.plot(years, total[i], color=shade(p), lw=2)
        ends.append((total[i, -1], f"{p}th", shade(p)))
    gap, last = 0.05 * total.max(), np.inf
    for y, label, c in sorted(ends, key=lambda e: -e[0]):      # push labels apart when lines end close together
        at = min(y, last - gap)
        ax.annotate(f"{label}  {money(y)}", (years[-1], y), xytext=(years[-1] * 1.035, at), textcoords="data",
                    va="center", color=ink, fontsize=10, annotation_clip=False,
                    arrowprops=dict(arrowstyle="-", color=c, lw=1.2))
        last = at
    ax.set_xlim(0, years[-1]); ax.set_ylim(bottom=0)
    ax.set_xlabel("Years from now. Dark band: 10th to 90th percentile each month. Pale band: every stretch.", color=soft)
    ax.set_title(f"Five scenarios out of {len(total):,} historical {months/12:g}-year stretches, in today's dollars",
                 loc="left", color=ink, fontsize=12)

    # 2. the risk along the way
    small, floor = [], min(fall[i].min() for i in picks.values()) * 1.25
    for col, (p, i) in enumerate(picks.items()):
        a = fig.add_subplot(gs[1, col], sharey=small[0] if small else None)
        a.fill_between(years, 100 * fall[i], 0, color=shade(p), alpha=0.25, lw=0)
        a.plot(years, 100 * fall[i], color=shade(p), lw=1)
        a.set_title(f"{p}th, {int(res['start'][i])}-{int(res['end'][i])}\nWorst fall {100*fall[i].min():.0f}%\n"
                    f"Typical here {100*typical_worst_fall(res, p):.0f}%",
                    loc="left", color=ink, fontsize=9)
        a.set_xlim(0, years[-1]); a.set_ylim(100 * floor, 0)
        a.yaxis.set_major_formatter(PercentFormatter(decimals=0))
        a.tick_params(labelleft=col == 0, labelsize=9)
        small.append(a)
    small[0].set_ylabel("Below its peak", color=soft)

    # 3. the middle scenario by fund
    mid = min(picks, key=lambda p: abs(p - 50))
    held = np.array([res["funds"][t]["held"][picks[mid], -1] for t in names])
    new = np.array([res["funds"][t]["new"][picks[mid], -1] for t in names])
    y = np.arange(len(names))[::-1]
    bx.barh(y, held, height=0.45, color=blue, edgecolor="white", lw=2, label="Shares you own today")
    bx.barh(y, new, left=held, height=0.45, color="#00b894", edgecolor="white", lw=2, label="Bought from now on")
    for yy, v in zip(y, held + new):
        bx.text(v + 0.01 * (held + new).max(), yy, money(v), va="center", color=ink, fontsize=10)
    bx.set_yticks(y, names); bx.set_xlim(0, 1.12 * (held + new).max())
    bx.set_title(f"What the {mid}th percentile scenario ends with, by fund", loc="left", color=ink, fontsize=12)
    bx.legend(frameon=False, loc="upper right", bbox_to_anchor=(1, -0.14), ncols=2, labelcolor=soft)

    ax.yaxis.set_major_formatter(FuncFormatter(money)); bx.xaxis.set_major_formatter(FuncFormatter(money))
    bx.grid(axis="x", color=grid, lw=0.8)
    for a in (ax, bx, *small):
        if a is not bx:
            a.grid(axis="y", color=grid, lw=0.8)
        a.set_axisbelow(True); a.tick_params(colors=soft, length=0)
        a.spines[["top", "right", "left"]].set_visible(False); a.spines["bottom"].set_color("#c2c2c2")
    fig.savefig(path, dpi=160)
    return fig


def main(portfolio=PORTFOLIO_FILE, shiller=SHILLER_FILE, out=HERE):
    """Run the whole forecast: read the files, simulate, print the tables, save the outputs.

    Parameters
    ----------
    portfolio, shiller : str or Path
        The portfolio file and Shiller's workbook.
    out : str or Path
        Folder for portfolio_forecast.png and portfolio_scenarios.csv.

    Returns
    -------
    (pandas.DataFrame, dict)
        The completed portfolio and the output of simulate, for further use in a REPL.
    """
    out = Path(out)
    pf, resid = complete_portfolio(load_portfolio(portfolio))
    history = load_shiller(shiller)
    res = simulate(pf, history, resid=resid)

    show = dict(index=False, float_format=lambda v: f"{v:,.2f}", na_rep="")
    print("\nToday\n" + today_table(pf).to_string(**show))
    print("\nHow each fund moves\n" + pf[["ticker", "follows", "beta", "extra_volatility", "beta_source"]].to_string(**show))
    table, risk = scenario_table(res), cloud_risk(res)
    print(f"\nScenarios after {MONTHS/12:g} years, in today's dollars\n" + table.to_string(**show))
    print("\nBy fund\n" + fund_table(res).to_string(**show))
    print(f"\nAcross all {len(res['total']):,} stretches: {risk['ended_below_put_in_pct']:.0f}% ended below the money put in, "
          f"the typical worst fall was {risk['typical_worst_fall_pct']:.0f}%, "
          f"and one in ten fell {-risk['one_in_ten_worst_fall_pct']:.0f}% or more.")
    print(f"The stretches overlap: about {len(history)/MONTHS:.0f} are independent, so read the outer scenarios loosely.")
    table.round(2).to_csv(out / "portfolio_scenarios.csv", index=False)
    plot(res, out / "portfolio_forecast.png")
    return pf, res


if __name__ == "__main__":
    import sys
    # An optional .csv argument replaces portfolio.csv. Other arguments, such as those a
    # notebook or REPL adds, are ignored.
    main(next((a for a in sys.argv[1:] if a.endswith(".csv")), PORTFOLIO_FILE))
    import matplotlib.pyplot as plt
    plt.show()
