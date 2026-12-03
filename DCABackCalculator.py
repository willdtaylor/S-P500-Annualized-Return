import yfinance as yf
import matplotlib.pyplot as plt
from datetime import date, datetime
import pandas as pd
import numpy as np

# Define the amount to invest at each DCA interval
investment_amount = 500
ticker = "VOO"
start_date = "2022-01-01"
end_date = "2025-11-20"
freq = "W-MON"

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