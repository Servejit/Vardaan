import base64
import hashlib
import requests
import streamlit as st
import pandas as pd
import numpy as np

st.markdown("""
<style>
.block-container {padding-top: 1.2rem; padding-bottom: 2rem;}
h1 {padding-bottom: .2rem;}
</style>
""", unsafe_allow_html=True)

nav_left, nav_right = st.columns(2)
with nav_left:
    st.page_link("pages/GREEN_ZONE.py", label="GREEN ZONE", icon="🟢")
with nav_right:
    st.page_link("pages/RED_ZONE.py", label="RED ZONE", icon="🔴")

st.title("OPTION DATA")
st.caption("The latest uploaded option-chain CSV is saved and reused until you replace it.")

# This file is stored in each repository and is replaced only by a different upload.
REPOSITORY = "Servejit/Vardaan"
BRANCH = "main"
DATA_PATH = "data/latest_option_chain.csv"
API_URL = f"https://api.github.com/repos/{REPOSITORY}/contents/{DATA_PATH}"

def get_github_token():
    try:
        return st.secrets["GITHUB_TOKEN"]
    except Exception:
        return None

def github_headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }

def load_saved_csv(token):
    response = requests.get(
        API_URL,
        headers=github_headers(token),
        params={"ref": BRANCH},
        timeout=25
    )
    if response.status_code == 404:
        return None, None
    response.raise_for_status()
    payload = response.json()
    raw_bytes = base64.b64decode(payload["content"])
    return raw_bytes, payload.get("sha")

def save_csv_to_github(token, raw_bytes, existing_sha=None):
    encoded = base64.b64encode(raw_bytes).decode("ascii")
    payload = {
        "message": "Save latest option-chain CSV",
        "content": encoded,
        "branch": BRANCH
    }
    if existing_sha:
        payload["sha"] = existing_sha
    response = requests.put(
        API_URL,
        headers=github_headers(token),
        json=payload,
        timeout=30
    )
    response.raise_for_status()
    return response.json()

def save_original_filename(token, file_name):
    filename_path = "data/latest_option_chain_filename.txt"
    filename_url = f"https://api.github.com/repos/{REPOSITORY}/contents/{filename_path}"
    existing = requests.get(filename_url, headers=github_headers(token), params={"ref": BRANCH}, timeout=20)
    existing_sha = existing.json().get("sha") if existing.status_code == 200 else None
    payload = {
        "message": "Save original option-chain filename",
        "content": base64.b64encode(file_name.encode("utf-8")).decode("ascii"),
        "branch": BRANCH
    }
    if existing_sha:
        payload["sha"] = existing_sha
    response = requests.put(filename_url, headers=github_headers(token), json=payload, timeout=25)
    response.raise_for_status()

def load_original_filename(token):
    filename_path = "data/latest_option_chain_filename.txt"
    filename_url = f"https://api.github.com/repos/{REPOSITORY}/contents/{filename_path}"
    response = requests.get(filename_url, headers=github_headers(token), params={"ref": BRANCH}, timeout=20)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return base64.b64decode(response.json()["content"]).decode("utf-8").strip()

COLUMNS = [
    "CALL_OI", "CALL_CHNG_OI", "CALL_VOLUME", "CALL_IV", "CALL_LTP",
    "CALL_CHNG", "CALL_BID_QTY", "CALL_BID", "CALL_ASK", "CALL_ASK_QTY",
    "STRIKE", "PUT_BID_QTY", "PUT_BID", "PUT_ASK", "PUT_ASK_QTY",
    "PUT_CHNG", "PUT_LTP", "PUT_IV", "PUT_VOLUME", "PUT_CHNG_OI", "PUT_OI"
]

LABELS = {
    "STRIKE": "Strike", "CALL_OI": "Call OI", "CALL_CHNG_OI": "Call Chg OI",
    "CALL_VOLUME": "Call Volume", "CALL_IV": "Call IV", "CALL_LTP": "Call LTP",
    "CALL_CHNG": "Call Chg", "CALL_BID": "Call Bid", "CALL_ASK": "Call Ask",
    "PUT_BID": "Put Bid", "PUT_ASK": "Put Ask", "PUT_CHNG": "Put Chg",
    "PUT_LTP": "Put LTP", "PUT_IV": "Put IV", "PUT_VOLUME": "Put Volume",
    "PUT_CHNG_OI": "Put Chg OI", "PUT_OI": "Put OI"
}

def number(value):
    if pd.isna(value):
        return np.nan
    value = str(value).strip().replace(",", "")
    if value in ("", "-", "--", "—", "nan", "None"):
        return np.nan
    try:
        return float(value)
    except ValueError:
        return np.nan

def read_option_chain(file):
    raw = pd.read_csv(file, header=None, skiprows=2, dtype=str)
    if raw.shape[1] < 22:
        raise ValueError(f"Expected at least 22 columns in the exchange CSV; found {raw.shape[1]}.")
    data = raw.iloc[:, 1:22].copy()
    data.columns = COLUMNS
    for col in COLUMNS:
        data[col] = data[col].map(number)
    data = data.dropna(subset=["STRIKE"]).sort_values("STRIKE").reset_index(drop=True)
    if data.empty:
        raise ValueError("No valid strike rows were found. Please check the CSV format.")
    return data

def nfmt(value, digits=2):
    return "—" if pd.isna(value) else f"{value:,.{digits}f}"

def ifmt(value):
    return "—" if pd.isna(value) else f"{value:,.0f}"

token = get_github_token()
uploaded = None
with st.sidebar:
    st.header("Option-chain file")
    uploaded = st.file_uploader(
        "Upload a new CSV only when you want to replace the saved file",
        type=["csv"],
        key="option_chain_csv_upload"
    )
    st.caption("Your latest CSV is kept in this repository and reused after app restarts.")
    st.divider()
    st.caption("The uploaded CSV filename is checked on every upload and reused to identify the underlying symbol.")

file_bytes = None
file_name = None

if uploaded is not None:
    file_bytes = uploaded.getvalue()
    file_name = uploaded.name
    if token:
        try:
            previous_bytes, previous_sha = load_saved_csv(token)
            if previous_bytes is None or hashlib.sha256(previous_bytes).digest() != hashlib.sha256(file_bytes).digest():
                save_csv_to_github(token, file_bytes, previous_sha)
                save_original_filename(token, file_name)
                st.success(f"New option-chain CSV saved: {file_name}. It will be reused until your next upload.")
            else:
                saved_name = load_original_filename(token)
                if saved_name != file_name:
                    save_original_filename(token, file_name)
                st.caption(f"Using the already-saved copy of {file_name}.")
        except Exception as exc:
            st.error(f"Could not save the CSV to GitHub: {exc}")
            st.warning("This upload is available for this session only. Check the GITHUB_TOKEN secret and repository permissions.")
    else:
        st.warning("GITHUB_TOKEN is not configured in Streamlit Secrets. This upload will work only for this session until the one-time setup is completed.")
else:
    if token:
        try:
            file_bytes, _ = load_saved_csv(token)
            if file_bytes is not None:
                file_name = load_original_filename(token) or "latest_option_chain.csv"
                st.caption(f"Loaded the saved option-chain CSV: {file_name}")
        except Exception as exc:
            st.error(f"Could not load the saved option-chain CSV from GitHub: {exc}")
            st.stop()
    else:
        st.error("One-time setup required: add GITHUB_TOKEN to Streamlit Secrets so the dashboard can load and save the persistent CSV.")
        st.stop()

if not file_bytes:
    st.info("Upload your first option-chain CSV. It will then be saved for future sessions.")
    st.stop()

try:
    from io import BytesIO
    chain = read_option_chain(BytesIO(file_bytes))
except Exception as exc:
    st.error(f"Could not read the option-chain file: {exc}")
    st.stop()

from pathlib import Path
import yfinance as yf


def ticker_from_filename(name):
    stem = Path(name).stem.strip().upper().replace(" ", "")
    if stem.endswith(".NS") or stem.endswith(".BO"):
        return stem
    if stem in ("NIFTY", "NIFTY50"):
        return "^NSEI"
    if stem in ("BANKNIFTY", "NIFTYBANK"):
        return "^NSEBANK"
    return f"{stem}.NS" if stem else None


def fetch_live_underlying_price(name):
    ticker = ticker_from_filename(name)
    if not ticker:
        return np.nan, None
    try:
        history = yf.Ticker(ticker).history(period="5d", interval="5m", auto_adjust=False)
        if history.empty or "Close" not in history:
            return np.nan, ticker
        closes = pd.to_numeric(history["Close"], errors="coerce").dropna()
        return (float(closes.iloc[-1]), ticker) if not closes.empty else (np.nan, ticker)
    except Exception:
        return np.nan, ticker


underlying_price, underlying_ticker = fetch_live_underlying_price(file_name)
if pd.isna(underlying_price):
    st.error(f"Could not fetch the live underlying price for {underlying_ticker or file_name}. Check that the CSV filename contains a valid NSE symbol.")
    st.stop()

atm_index = (chain["STRIKE"] - underlying_price).abs().idxmin()
atm_strike = float(chain.loc[atm_index, "STRIKE"])
ordered_strikes = chain["STRIKE"].sort_values().drop_duplicates().tolist()
atm_position = ordered_strikes.index(atm_strike)
selected_strikes = ordered_strikes[max(0, atm_position - 5):atm_position + 6]
near_chain = chain[chain["STRIKE"].isin(selected_strikes)].copy().sort_values("STRIKE").reset_index(drop=True)

call_oi = chain["CALL_OI"].fillna(0).sum()
put_oi = chain["PUT_OI"].fillna(0).sum()
pcr = put_oi / call_oi if call_oi else np.nan

def max_row(column):
    valid = chain[column].dropna()
    return chain.loc[valid.idxmax()] if not valid.empty else None

max_call = max_row("CALL_OI")
max_put = max_row("PUT_OI")
max_call_vol = max_row("CALL_VOLUME")
max_put_vol = max_row("PUT_VOLUME")

st.caption(f"Loaded: **{file_name}** · {len(chain)} strikes")
a, b, c, d = st.columns(4)
a.metric("Total Call OI", ifmt(call_oi))
b.metric("Total Put OI", ifmt(put_oi))
c.metric("Put / Call OI ratio", nfmt(pcr, 3))
d.metric("Strikes available", str(len(chain)))

st.subheader("Key option-chain levels")
a, b, c, d = st.columns(4)
a.metric("Highest Call OI · potential resistance", nfmt(max_call["STRIKE"], 0) if max_call is not None else "—",
         ifmt(max_call["CALL_OI"]) if max_call is not None else None)
b.metric("Highest Put OI · potential support", nfmt(max_put["STRIKE"], 0) if max_put is not None else "—",
         ifmt(max_put["PUT_OI"]) if max_put is not None else None)
c.metric("Highest Call volume strike", nfmt(max_call_vol["STRIKE"], 0) if max_call_vol is not None else "—")
d.metric("Highest Put volume strike", nfmt(max_put_vol["STRIKE"], 0) if max_put_vol is not None else "—")

st.caption("OI concentrations are potential positioning levels, not guaranteed support or resistance. A single snapshot cannot confirm fresh writing or unwinding.")

# Compare Call and Put LTP at every strike. Positive values favour Calls; negative values favour Puts.
ltp_analysis = near_chain[["STRIKE", "CALL_LTP", "PUT_LTP"]].copy()
ltp_analysis = ltp_analysis.dropna(subset=["CALL_LTP", "PUT_LTP"])
ltp_analysis = ltp_analysis[(ltp_analysis["CALL_LTP"] > 0) & (ltp_analysis["PUT_LTP"] > 0)].copy()

if not ltp_analysis.empty:
    ltp_analysis["Larger LTP"] = ltp_analysis[["CALL_LTP", "PUT_LTP"]].max(axis=1)
    ltp_analysis["Smaller LTP"] = ltp_analysis[["CALL_LTP", "PUT_LTP"]].min(axis=1)
    ltp_analysis["Difference"] = ltp_analysis["Larger LTP"] - ltp_analysis["Smaller LTP"]
    ltp_analysis["Dominance (x)"] = ltp_analysis["Difference"] / ltp_analysis["Smaller LTP"]
    ltp_analysis["Dominant Side"] = np.where(
        ltp_analysis["CALL_LTP"] > ltp_analysis["PUT_LTP"], "CALL",
        np.where(ltp_analysis["PUT_LTP"] > ltp_analysis["CALL_LTP"], "PUT", "EQUAL")
    )
    ltp_analysis["Signed Dominance (x)"] = np.where(
        ltp_analysis["CALL_LTP"] > ltp_analysis["PUT_LTP"],
        ltp_analysis["Dominance (x)"],
        np.where(ltp_analysis["PUT_LTP"] > ltp_analysis["CALL_LTP"],
                 -ltp_analysis["Dominance (x)"], 0.0)
    )
    average_ltp_dominance = ltp_analysis["Signed Dominance (x)"].mean()
else:
    average_ltp_dominance = np.nan

tab_chain, tab_oi, tab_volume, tab_signal = st.tabs(
    ["Option Chain", "OI Analysis", "Volume Analysis", "Signal Snapshot"]
)

display_columns = [
    "STRIKE", "CALL_OI", "CALL_CHNG_OI", "CALL_VOLUME", "CALL_IV", "CALL_LTP",
    "CALL_CHNG", "CALL_BID", "CALL_ASK", "PUT_BID", "PUT_ASK", "PUT_CHNG",
    "PUT_LTP", "PUT_IV", "PUT_VOLUME", "PUT_CHNG_OI", "PUT_OI"
]

with tab_chain:
    st.metric("Underlying live price", nfmt(underlying_price), f"{underlying_ticker} · ATM {nfmt(atm_strike, 0)}")
    st.caption("Showing the 5 nearest strikes below ATM, ATM, and the 5 nearest strikes above ATM.")
    view = near_chain.copy()
    shown = view[display_columns].rename(columns=LABELS)
    st.dataframe(shown, use_container_width=True, hide_index=True)
    st.download_button("Download option-chain CSV", shown.to_csv(index=False),
                       file_name="option_chain_table.csv", mime="text/csv")

with tab_oi:
    left, right = st.columns(2)
    with left:
        st.markdown("**Call OI by strike**")
        st.bar_chart(chain[["STRIKE", "CALL_OI"]].dropna().set_index("STRIKE"))
    with right:
        st.markdown("**Put OI by strike**")
        st.bar_chart(chain[["STRIKE", "PUT_OI"]].dropna().set_index("STRIKE"))
    oi = chain[["STRIKE", "CALL_OI", "CALL_CHNG_OI", "PUT_OI", "PUT_CHNG_OI"]].copy()
    oi["Combined OI"] = oi[["CALL_OI", "PUT_OI"]].fillna(0).sum(axis=1)
    st.markdown("**Largest OI concentrations**")
    st.dataframe(oi.nlargest(15, "Combined OI"), use_container_width=True, hide_index=True)

with tab_volume:
    left, right = st.columns(2)
    with left:
        st.markdown("**Call volume by strike**")
        st.bar_chart(chain[["STRIKE", "CALL_VOLUME"]].dropna().set_index("STRIKE"))
    with right:
        st.markdown("**Put volume by strike**")
        st.bar_chart(chain[["STRIKE", "PUT_VOLUME"]].dropna().set_index("STRIKE"))
    volume = chain[["STRIKE", "CALL_VOLUME", "PUT_VOLUME"]].copy()
    volume["Combined Volume"] = volume[["CALL_VOLUME", "PUT_VOLUME"]].fillna(0).sum(axis=1)
    st.dataframe(volume.nlargest(15, "Combined Volume"), use_container_width=True, hide_index=True)

with tab_signal:
    st.subheader("Call vs Put LTP dominance · 11 strikes around live price")
    st.caption("For each strike: (larger LTP − smaller LTP) ÷ smaller LTP. The average is signed: Call dominance is positive and Put dominance is negative.")
    if pd.isna(average_ltp_dominance):
        st.info("LTP signal unavailable: no strikes have valid positive Call and Put LTP values.")
    else:
        if average_ltp_dominance > 0:
            ltp_signal = "BUY"
            st.success(f"CALL LTP DOMINANCE · {ltp_signal} · Average: {average_ltp_dominance:.3f}x")
        elif average_ltp_dominance < 0:
            ltp_signal = "SELL"
            st.error(f"PUT LTP DOMINANCE · {ltp_signal} · Average: {abs(average_ltp_dominance):.3f}x")
        else:
            ltp_signal = "NEUTRAL"
            st.info("CALL and PUT LTP dominance are equal on average · NEUTRAL")
        m1, m2, m3 = st.columns(3)
        m1.metric("Average signed dominance", f"{average_ltp_dominance:+.3f}x")
        m2.metric("Call-dominant strikes", int((ltp_analysis["Dominant Side"] == "CALL").sum()))
        m3.metric("Put-dominant strikes", int((ltp_analysis["Dominant Side"] == "PUT").sum()))
        ltp_columns = ["STRIKE", "CALL_LTP", "PUT_LTP", "Larger LTP", "Smaller LTP", "Difference", "Dominance (x)", "Dominant Side"]
        ltp_display = ltp_analysis[ltp_columns].rename(columns={
            "STRIKE": "Strike", "CALL_LTP": "Call LTP", "PUT_LTP": "Put LTP"
        })
        st.dataframe(ltp_display, use_container_width=True, hide_index=True)
        st.download_button(
            "Download LTP dominance analysis",
            ltp_display.to_csv(index=False),
            file_name="ltp_dominance_analysis.csv",
            mime="text/csv"
        )

    st.divider()
    st.subheader("Positioning snapshot")
    if pd.isna(pcr):
        st.info("PCR is unavailable because total Call OI is zero or missing.")
    elif pcr >= 1.2:
        st.info(f"Put-heavy OI snapshot (PCR {pcr:.2f}); this alone is not a bullish signal.")
    elif pcr <= 0.8:
        st.info(f"Call-heavy OI snapshot (PCR {pcr:.2f}); this alone is not a bearish signal.")
    else:
        st.info(f"Call and Put OI are relatively balanced (PCR {pcr:.2f}).")
    st.warning("CURRENT SIGNAL: NO TRADE / WAIT. The LTP dominance comparison is limited to 11 strikes around the latest available Yahoo Finance underlying price; confirm direction and risk before acting.")
    st.markdown("**Data limitations**")
    st.write("- Change in OI from one snapshot does not prove whether positions were opened or closed.")
    st.write("- OI concentrations are potential levels only.")
    st.write("- The live underlying price is fetched from Yahoo Finance using the uploaded CSV filename as the NSE symbol. The quote may be delayed.")
