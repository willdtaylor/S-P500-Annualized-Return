"""Chart the annualized S&P 500 return for every start year and holding period.

Three parts, run from top to bottom:
    1. A bar chart of each calendar year's price return (^GSPC, without dividends).
    2. Trial calculations of the growth from a single start year. They print nothing when
       run as a script; run them line by line in a REPL to see the values.
    3. The main result: a triangle heatmap of annualized total returns (^SP500TR, with
       dividends), saved as annualized_TotalReturn_chart.png. Each row is the year of
       the investment and each column the number of years held.

Needs an internet connection for Yahoo's prices.

Known limits
    - Yahoo leaves out the end date, so end="2025-12-31" stops at the December 30 close.
      Every value ending in 2025 therefore misses that year's last trading day.
    - This script does not make annualized_return_chart.png. That older file mixes price
      and total return data and should not be used; see the README.
"""
from matplotlib.colors import LinearSegmentedColormap
import yfinance as yf
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
import os
import seaborn as sns

ticker = yf.Ticker("^GSPC")  # S&P 500 index
data = ticker.history(period="max")  # price index, dividends not included

# Return of each calendar year since the start of the data: last close against the last close a year earlier
last_close = data.groupby(data.index.year)['Close'].last()
annualized_return = (last_close - last_close.shift(1)) / last_close.shift(1)

fig, ax = plt.subplots()
ax.bar(annualized_return.index, annualized_return*100, 
       color= ['green' if x >= 0 else 'red' for x in annualized_return]
       )
ax.set_xlabel('Year')
ax.set_ylabel('Annualized Return')
yticks = range(-50, +50, 5)
yticklabels = [f"{y}%" for y in yticks]
ax.set_yticks(yticks)
ax.set_yticklabels(yticklabels)
ax.set_title('Annualized S&P 500 Return')
ax.set_xlim(left=annualized_return.index.min(), right=annualized_return.index.max())
plt.show() 

# Trial: growth of $100 invested at the start of a given year
# Calculate what the annualized return for each year thereafter if an investment is made in a given year
iyr = 2001
returns = []
p = 100
for year in range(iyr, annualized_return.index.max() + 1):
    if year in annualized_return.index:
        p *= (1 + annualized_return.loc[year])
        returns.append(p)
returns = np.array(returns)
((returns - np.roll(returns,1)) / np.roll(returns, 1)) * 100

# CAGR (compound annual growth rate) calculations, from the first close of the start year
# Proof for 2002 relative to 2001
fclose = data.groupby(data.index.year)['Close'].first()[2001]
lclose = last_close[2002]
(lclose/fclose)**(1/((2002-2001)+1)) - 1

# Calculate all 2001
iyr = 2001
lcloses = last_close[last_close.index>=iyr]
(lcloses/fclose)**(1/((lcloses.index - iyr) + 1)) - 1

# recalculate on S&P 500 total return (dividends reinvested)
# Despite its name, annualized_return now holds the last close of each year, not a return
ticker = yf.Ticker("^SP500TR")
data = ticker.history(start="1988-01-01",end="2025-12-31")
annualized_return = data.groupby(data.index.year)['Close'].last()

# Calculate CAGR for all years. Each start year is measured from the close of the year before
returns = []
for yr in annualized_return.index[1:]:
    lclose_yr_minus_1 = annualized_return[yr-1]
    lcloses = annualized_return[annualized_return.index>=yr]
    cagr = (lcloses/lclose_yr_minus_1)**(1/((lcloses.index - yr) + 1)) - 1
    returns.append(cagr.to_list())
# Put the lists of different lengths in one table, leaving the missing years blank
max_len = max(len(r) for r in returns)
matrix = np.full((len(returns), max_len), np.nan)
for i, r in enumerate(returns):
    matrix[i, :len(r)] = r

# Create plot: red below zero, green above, full color at 50% or more
from matplotlib.colors import LinearSegmentedColormap
cmap = LinearSegmentedColormap.from_list('custom_cmap', ['red', 'white', 'green'])
fig, ax = plt.subplots(figsize=(42, 42), constrained_layout=True)
sns.heatmap(matrix*100,
            ax=ax,
            cmap=cmap, vmin=-50, vmax=50, 
            annot=True,annot_kws={'size':17},fmt='.0f',
            xticklabels=range(1, max_len+1),
            square=True, cbar=False
            )
_ = ax.set_yticks([x + 0.5 for x in range(0, matrix.shape[0])])
_ = ax.set_yticklabels(annualized_return.index[1:],rotation=0,fontsize=17)
ax.xaxis.tick_top()
ax.xaxis.set_tick_params(labelsize=17)
ax.xaxis.set_label_position('top')  # Move the x-axis label to the top
ax.set_title('Annualized S&P 500 Year to Year Return', fontsize=70)
ax.set_xlabel('Years Since Investment', fontsize=40)
ax.set_ylabel('Investment Year', fontsize=40)
plt.savefig("annualized_TotalReturn_chart.png")
plt.close(fig)
