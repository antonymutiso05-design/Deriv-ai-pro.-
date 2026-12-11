import json
from datetime import datetime, timezone
import pandas as pd
import streamlit as st
from websocket import create_connection

st.set_page_config(page_title="DERIV AI PRO", page_icon="📊", layout="wide")
st.title("DERIV AI PRO")
st.caption("Deriv third-party market analysis and controlled trade terminal • USD")

with st.sidebar:
    st.header("Deriv connection")
    app_id = st.text_input("Deriv App ID", help="Numeric App ID from your Deriv application registration.")
    token = st.text_input("API token", type="password", help="Use a token with read and trade permissions. Never put it in GitHub.")
    st.caption("Leave the token blank for public market analysis.")
    st.divider()
    st.header("Risk limits")
    stake = st.number_input("Stake (USD)", min_value=0.35, max_value=1000.0, value=0.35, step=0.05)
    max_stake = st.number_input("Maximum stake (USD)", min_value=0.35, max_value=1000.0, value=1.00, step=0.05)
    max_trades = st.number_input("Maximum submitted trades this session", min_value=1, max_value=50, value=3)

WS = "wss://ws.derivws.com/websockets/v3"

def request(payload, auth=False):
    if not app_id.strip():
        raise ValueError("Enter your numeric Deriv App ID in the sidebar.")
    ws = create_connection(f"{WS}?app_id={app_id.strip()}", timeout=20)
    try:
        account = None
        if auth:
            if not token.strip():
                raise ValueError("Enter an API token with the required permissions.")
            ws.send(json.dumps({"authorize": token.strip()}))
            a = json.loads(ws.recv())
            if "error" in a:
                raise RuntimeError(a["error"]["message"])
            account = a.get("authorize", {})
        ws.send(json.dumps(payload))
        r = json.loads(ws.recv())
        if "error" in r:
            raise RuntimeError(r["error"]["message"])
        return r, account
    finally:
        ws.close()

@st.cache_data(ttl=180)
def markets(app):
    ws = create_connection(f"{WS}?app_id={app}", timeout=20)
    try:
        ws.send(json.dumps({"active_symbols": "brief", "product_type": "basic"}))
        r = json.loads(ws.recv())
        if "error" in r:
            raise RuntimeError(r["error"]["message"])
        return r.get("active_symbols", [])
    finally:
        ws.close()

def get_history(symbol, count):
    r, _ = request({"ticks_history": symbol, "count": int(count), "end": "latest", "style": "ticks"})
    h = r.get("history", {})
    rows = []
    for ts, price in zip(h.get("times", []), h.get("prices", [])):
        # Deriv tick prices are formatted to the symbol's quote precision.
        digits = ''.join(c for c in str(price) if c.isdigit())
        rows.append({
            "UTC time": datetime.fromtimestamp(int(ts), timezone.utc),
            "Price": float(price),
            "Last digit": int(digits[-1]) if digits else 0
        })
    return pd.DataFrame(rows)

def test_strategy(digits, strategy, barrier):
    outcomes = []
    for nxt in digits[1:]:
        if strategy == "Over": win = nxt > barrier
        elif strategy == "Under": win = nxt < barrier
        elif strategy == "Matches": win = nxt == barrier
        elif strategy == "Differs": win = nxt != barrier
        elif strategy == "Even": win = nxt % 2 == 0
        else: win = nxt % 2 == 1
        outcomes.append(bool(win))
    n = len(outcomes)
    w = sum(outcomes)
    return n, w, n-w, round(100*w/n, 2) if n else 0

def contract_type(s):
    return {"Over":"DIGITOVER","Under":"DIGITUNDER","Matches":"DIGITMATCH",
            "Differs":"DIGITDIFF","Even":"DIGITEVEN","Odd":"DIGITODD"}[s]

def submit_trade(symbol, strategy, barrier, amount, duration, unit, required_mode):
    # Authorize first, then verify actual account type from Deriv's response.
    ws = create_connection(f"{WS}?app_id={app_id.strip()}", timeout=20)
    try:
        ws.send(json.dumps({"authorize": token.strip()}))
        auth_msg = json.loads(ws.recv())
        if "error" in auth_msg:
            raise RuntimeError(auth_msg["error"]["message"])
        acct = auth_msg.get("authorize", {})
        loginid = str(acct.get("loginid", ""))
        currency = acct.get("currency", "")
        is_demo = loginid.upper().startswith("VRTC")
        actual_mode = "DEMO" if is_demo else "REAL"
        if currency != "USD":
            raise ValueError(f"Account currency is {currency}; this app is configured for USD.")
        if actual_mode != required_mode:
            raise ValueError(f"Selected {required_mode}, but token belongs to a {actual_mode} account ({loginid}).")
        p = {"proposal": 1, "amount": float(amount), "basis": "stake",
             "contract_type": contract_type(strategy), "currency": "USD",
             "duration": int(duration), "duration_unit": unit,
             "underlying_symbol": symbol}
        if strategy in ("Over", "Under", "Matches", "Differs"):
            p["barrier"] = str(int(barrier))
        ws.send(json.dumps(p))
        pr = json.loads(ws.recv())
        if "error" in pr:
            raise RuntimeError(pr["error"]["message"])
        proposal = pr.get("proposal", {})
        if not proposal.get("id"):
            raise RuntimeError("No proposal ID returned by Deriv.")
        ws.send(json.dumps({"buy": proposal["id"], "price": float(proposal.get("ask_price", amount))}))
        bought = json.loads(ws.recv())
        if "error" in bought:
            raise RuntimeError(bought["error"]["message"])
        return bought.get("buy", {}), acct
    finally:
        ws.close()

if "history_df" not in st.session_state: st.session_state.history_df = None
if "submitted" not in st.session_state: st.session_state.submitted = []

tabs = st.tabs(["Analysis", "Backtest", "Manual trade", "Auto-trade controls", "Trade log", "Deployment"])

with tabs[0]:
    st.subheader("Available markets")
    if not app_id.strip():
        st.info("Enter your Deriv App ID in the sidebar.")
    else:
        try:
            ms = markets(app_id.strip())
            if not ms:
                st.warning("No active markets returned.")
            else:
                labels = [f'{m.get("display_name", m.get("symbol"))} — {m.get("symbol")}' for m in ms]
                # Index-based selection avoids the previous list.index(x) crash.
                selected = st.selectbox("Market", range(len(ms)), format_func=lambda i: labels[i])
                symbol = ms[selected].get("symbol")
                count = st.select_slider("Historical ticks", [20, 50, 100, 250, 500], value=100)
                if st.button("Fetch ticks", type="primary"):
                    st.session_state.history_df = get_history(symbol, count)
                    st.session_state.history_symbol = symbol
                if st.session_state.history_df is not None and st.session_state.get("history_symbol") == symbol:
                    df = st.session_state.history_df
                    st.metric("Ticks loaded", len(df))
                    freq = df["Last digit"].value_counts().reindex(range(10), fill_value=0)
                    stats = pd.DataFrame({"Digit": range(10), "Count": freq.values,
                                          "Frequency %": (freq.values / max(len(df),1) * 100).round(2)})
                    st.dataframe(stats, use_container_width=True, hide_index=True)
                    st.bar_chart(stats.set_index("Digit")["Count"])
                    st.dataframe(df.tail(20).iloc[::-1], use_container_width=True, hide_index=True)
        except Exception as e:
            st.error(f"Market data error: {e}")

with tabs[1]:
    st.subheader("Historical hit-rate backtest")
    if st.session_state.history_df is None:
        st.info("Fetch historical ticks in the Analysis tab first.")
    else:
        strategy = st.selectbox("Strategy", ["Over","Under","Matches","Differs","Even","Odd"])
        barrier = st.slider("Digit barrier", 0, 9, 2)
        n, w, l, rate = test_strategy(st.session_state.history_df["Last digit"].tolist(), strategy, barrier)
        c1,c2,c3,c4 = st.columns(4)
        c1.metric("Tests",n); c2.metric("Hits",w); c3.metric("Misses",l); c4.metric("Hit rate",f"{rate}%")
        st.caption("This is a historical next-tick hit-rate calculation, not a prediction or profitability estimate. It excludes payout, spread, timing and execution effects.")

def trade_panel(mode, key):
    st.warning(f"{mode} trading can lose the full stake. The account type is verified against Deriv before an order is submitted.")
    symbol = st.text_input("Market symbol", value=st.session_state.get("history_symbol","1HZ100V"), key=f"{key}_symbol")
    strategy = st.selectbox("Digit contract", ["Over","Under","Matches","Differs","Even","Odd"], key=f"{key}_strategy")
    barrier = st.number_input("Prediction digit", 0, 9, 2, key=f"{key}_barrier")
    duration = st.number_input("Duration", 1, 10, 1, key=f"{key}_duration")
    unit = st.selectbox("Duration unit", ["t","s","m"], key=f"{key}_unit")
    confirm = st.checkbox(f"I confirm I want to submit a {mode} trade.", key=f"{key}_confirm")
    if st.button(f"Submit {mode} trade", key=f"{key}_submit", type="primary"):
        if not token.strip(): st.error("Enter your Deriv API token in the sidebar.")
        elif stake > max_stake: st.error("Stake exceeds the configured maximum.")
        elif len(st.session_state.submitted) >= max_trades: st.error("Session trade limit reached.")
        elif not confirm: st.error("Confirm the trade first.")
        else:
            try:
                result, acct = submit_trade(symbol, strategy, barrier, stake, duration, unit, mode)
                row = {"Time":datetime.now(timezone.utc).isoformat(timespec="seconds"),"Mode":mode,
                       "Account":acct.get("loginid"),"Symbol":symbol,"Strategy":strategy,
                       "Stake USD":stake,"Contract ID":result.get("contract_id"),"Status":"Submitted"}
                st.session_state.submitted.append(row)
                st.success(f"Order submitted. Contract ID: {result.get('contract_id')}")
            except Exception as e: st.error(f"Order not submitted: {e}")

with tabs[2]:
    st.subheader("Manual execution")
    mode = st.radio("Account type", ["DEMO","REAL"], horizontal=True, key="manual_mode")
    trade_panel(mode, "manual")

with tabs[3]:
    st.subheader("Automated trading — controlled starter")
    st.info("This first release provides a one-click rule execution, not a continuously running background bot. Keep the page open and submit each trade deliberately. A persistent bot needs a separate always-on backend and additional safeguards.")
    mode = st.radio("Account type", ["DEMO","REAL"], horizontal=True, key="auto_mode")
    st.markdown("**Rule:** submit the selected digit contract for the chosen market, stake and duration. No predictive edge is assumed.")
    trade_panel(mode, "auto")

with tabs[4]:
    st.subheader("Orders submitted in this browser session")
    if st.session_state.submitted:
        st.dataframe(pd.DataFrame(st.session_state.submitted), use_container_width=True, hide_index=True)
    else: st.info("No orders submitted in this session.")
    st.caption("This is a temporary app-session log, not a broker statement or settlement record.")

with tabs[5]:
    st.subheader("GitHub and Streamlit deployment")
    st.markdown("""
1. Extract this ZIP on your phone.
2. In your `deriv-ai-pro` GitHub repository, upload `app.py`, `requirements.txt`, and `README.md`, replacing the old files.
3. Open Streamlit Community Cloud and redeploy the app.
4. Enter your numeric Deriv App ID in the sidebar. Market analysis should then load without a token.
5. For trading, create a Deriv API token with **read** and **trade** permissions. Paste it only into the password field. Never commit it to GitHub.
6. Start with a DEMO account. The app checks the account login ID and rejects a mismatch between selected mode and actual account.
7. Only consider REAL mode after testing the demo workflow and reviewing every order.

**Security and limitations:** This starter uses the Deriv WebSocket v3 authorize flow with a user-supplied API token. It does not implement OAuth, persistent automated execution, open-contract settlement monitoring, server-side loss limits, or permanent storage. Do not use it as an unattended real-money bot.
""")
