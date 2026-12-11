# DERIV AI PRO — USD starter

## Files
- `app.py` — Streamlit dashboard
- `requirements.txt` — Python dependencies
- `README.md` — setup guide

## Features
- Dynamically loads active Deriv symbols
- Index-based market selection (avoids the earlier `list.index(x)` failure)
- Historical tick retrieval and last-digit frequency table
- Over, Under, Matches, Differs, Even and Odd historical hit-rate backtest
- Manual trade submission
- One-click rule-based trade submission, with DEMO/REAL account-type verification
- USD stake validation and per-session order cap

## Install
Upload all three files to your GitHub repository, then deploy `app.py` using Streamlit Community Cloud.

Enter your numeric Deriv App ID in the sidebar. Market analysis does not need an API token. For trading, create a Deriv API token with `read` and `trade` permissions and enter it only in the password field in the running app. Do not put tokens in GitHub or source files.

Start with a DEMO account. The app checks the account login ID and currency before submitting an order.

## Important limitations
This is a development starter, not a production unattended trading platform. It does not yet implement OAuth, a persistent background bot, automatic contract settlement monitoring, server-side daily loss enforcement, or permanent trade storage. The automated tab is deliberately one-click rather than continuous. Historical digit frequencies and hit rates do not predict future outcomes. Real trading can lose the full stake.
