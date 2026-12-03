import yfinance as yf
import matplotlib.pyplot as plt
from datetime import date, datetime
import pandas as pd
import numpy as np

# Define the amount to invest at each DCA interval
investment_amount = {
    "VOO": {"amount": 800, "shares": 17.997, "price": 658.88}, 
    "VXUS": {"amount": 200, "shares": 27.992, "price": 78.02}
}
months = 216

# Rolling DCA investment estimate using Shiller returns

# load Shiller data
sdat = pd.read_excel('ie_data.xls',sheet_name='Data',usecols=(0,9),header=7)
sdat.rename(columns={'Price.1':'Return_Price'},inplace=True)

# Calculatute monthly return percentages
sdat['Monthly_Return'] = sdat['Return_Price'].pct_change()
sdat = sdat.dropna(subset=['Monthly_Return'])

# Get current price at portfolio items
current_prices = [yf.Ticker(ticker).history(period="1d")['Close'].iloc[-1] for ticker in investment_amount.keys()]
r = sdat['Monthly_Return'].values
n = len(r) - months + 1

# Test on VOO
pcurrent, pnew, pbasis = (np.empty((n, months)) for _ in range(3))
p_t = current_prices[0]
for i in range(n):
    p, snew, cnew = p_t, 0, 0
    for t in range(months):
        p *= 1 + r[i+t] # roll the window forward, for each estimate n multiply t returns to get p
        snew += investment_amount['VOO']['amount'] / p
        cnew += investment_amount['VOO']['amount']

        pcurrent[i ,t] = investment_amount['VOO']['shares'] * p # Todays holdings, growing
        pnew[i, t] = snew * p # Newly purchased DCA
        pbasis[i, t] = cnew # Total contributions made on DCA

pbastot = pbasis[0] + (investment_amount['VOO']["shares"] * investment_amount['VOO']["price"])
ptot = pcurrent + pnew
pmax = ptot.max(axis=0)
pmin = ptot.min(axis=0)

p95 = np.percentile(ptot, 95, axis=0)
p50 = np.percentile(ptot, 50, axis=0)
p5 = np.percentile(ptot, 5, axis=0)

month_range = pd.date_range(start=date.today(), periods=months, freq='ME')
fig, ax = plt.subplots(figsize=(12, 6), constrained_layout=True)
ax.fill_between(month_range, pmin, pmax, color='lightblue', alpha=0.3)
ax.plot(month_range, p95, color='green', linestyle='--', label='95th Percentile')
ax.plot(month_range, p50, color='red', linestyle='--', label='Median')
ax.plot(month_range, p5, color='orange', linestyle='--', label='5th Percentile')
ax.plot(month_range, pbastot, color='purple', linestyle='--', label='Basis')
ax.set_ylim(bottom=0)
ax.set_xlim(left=month_range[0])
ax.legend()
ax.grid()
plt.show()







def get_dca_purchases(ticker,start_date,end_date,freq):
    tick = yf.Ticker(ticker).history(start=start_date, end=end_date,auto_adjust=True)
    
    # Select out dates purchases performed for DCA (Dollar-Cost Averaging)
    pdates = pd.date_range(start=start_date, end=end_date, freq=freq)

    # Filter the historical data to only include the DCA purchase dates
    dca = tick.loc[np.isin(tick.index.date, pdates.date)]['Close']

    return dca

voo_dca = get_dca_purchases(ticker, start_date, end_date, freq)

# Calculate the number of shares purchased at each DCA interval
shares_purchased = investment_amount / voo_dca

# Calculate the cumulative number of shares owned over time
cumulative_shares = shares_purchased.cumsum()

# Convert the cumulative shares to the total value of the investment over time
iv = cumulative_shares * voo_dca
#Calculate total contribution over time
tip = np.linspace(investment_amount, iv.shape[0] * investment_amount, iv.shape[0])
tig = iv - tip

# Plot the total value and then stack chart the contributions and gains
fig, ax = plt.subplots(figsize=(12, 6))
ax.plot(iv.index, iv, label='Total Value')
ax.fill_between(iv.index, tip, iv, color='green', alpha=0.3, label='Gains')
ax.fill_between(iv.index, 0, tip, color='blue', alpha=0.3, label='Contributions')
ax.set_xlabel('Date')
ax.set_ylabel('Value ($)')
yticks = ax.get_yticks()
yticklabels = [f'${ytick:,.0f}' for ytick in yticks]
ax.set_yticks(yticks)
ax.set_yticklabels(yticklabels)
ax.set_ylim(bottom=0)
ax.set_title(f'DCA Investment in {ticker}')
ax.legend()
plt.show()