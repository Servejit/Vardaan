import csv
import io
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import streamlit as st
import yfinance as yf


st.set_page_config(
    page_title="6thSense",
    page_icon="✨",
    layout="wide",
)


# Hide the Streamlit sidebar completely; page switching remains available
# through the GREEN ZONE / RED ZONE links in the page content.
st.markdown(
    """
    <style>
    section[data-testid="stSidebar"],
    div[data-testid="stSidebarCollapsedControl"],
    button[data-testid="stSidebarCollapseButton"] {
        display: none !important;
        width: 0 !important;
        min-width: 0 !important;
    }
    [data-testid="stAppViewContainer"] > .main {
        margin-left: 0 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

ROOT = Path(__file__).resolve().parent.parent
STOCKLIST_FILE = ROOT / "stocklist.csv"
INDEX_ORDER = ["6thSense"]
IST = ZoneInfo("Asia/Kolkata")

st.markdown(
    """
    <style>
    .stApp {
        background: linear-gradient(145deg, #f7fafc 0%, #ffffff 55%, #f2f6fb 100%);
    }
    [data-testid="stMainBlockContainer"] {
        max-width: 1500px;
        padding-top: 3rem;
    }
    [data-testid="stPageLink"] a {
        font-size: 2.1rem !important;
        font-weight: 850 !important;
        letter-spacing: .02em !important;
        color: #16803c !important;
        text-decoration: none !important;
        padding: 0 !important;
        border: 0 !important;
        background: transparent !important;
    }
    [data-testid="stPageLink"] a:hover {
        color: #11632e !important;
        text-decoration: underline !important;
    }
    .main-title {
        font-size: 2.1rem;
        font-weight: 850;
        letter-spacing: .02em;
        color: #16803c;
        margin-bottom: .1rem;
    }


    /* GREEN ZONE selector: BaseWeb radio controls (Green.1–Green.5) */
    [data-testid="stRadio"] input[type="radio"] {
        accent-color: #16803c !important;
    }
    [data-testid="stRadio"] [role="radio"][aria-checked="true"] > div:first-child,
    [data-testid="stRadio"] label[data-baseweb="radio"] input:checked + div {
        border-color: #16803c !important;
    }
    [data-testid="stRadio"] [role="radio"][aria-checked="true"] > div:first-child > div,
    [data-testid="stRadio"] label[data-baseweb="radio"] input:checked + div > div {
        background-color: #16803c !important;
    }
    [data-testid="stRadio"] [role="radio"][aria-checked="true"] svg,
    [data-testid="stRadio"] [role="radio"][aria-checked="true"] svg circle {
        color: #16803c !important;
        stroke: #16803c !important;
        fill: #16803c !important;
    }

    /* GREEN ZONE primary action buttons */
    div.stButton > button[kind="primary"],
    div.stButton > button[data-testid="stBaseButton-primary"] {
        background-color: #16803c !important;
        border-color: #16803c !important;
        color: #ffffff !important;
        font-weight: 700 !important;
    }
    div.stButton > button[kind="primary"]:hover,
    div.stButton > button[data-testid="stBaseButton-primary"]:hover {
        background-color: #11632e !important;
        border-color: #11632e !important;
        color: #ffffff !important;
    }
    div.stButton > button[kind="primary"]:focus,
    div.stButton > button[data-testid="stBaseButton-primary"]:focus {
        box-shadow: 0 0 0 0.2rem rgba(22, 128, 60, 0.25) !important;
    }

    /* 6thSense refresh button: blue. Use secondary to avoid the global green primary style. */
    div.stButton.st-key-refresh_6thsense_data > button,
    div.stButton.st-key-refresh_6thsense_data > button[data-testid="stBaseButton-secondary"],
    .st-key-refresh_6thsense_data div.stButton > button {
        background: #2563eb !important;
        background-color: #2563eb !important;
        border: 1px solid #2563eb !important;
        color: #ffffff !important;
        font-weight: 700 !important;
    }
    div.stButton.st-key-refresh_6thsense_data > button:hover,
    .st-key-refresh_6thsense_data div.stButton > button:hover {
        background: #1d4ed8 !important;
        background-color: #1d4ed8 !important;
        border-color: #1d4ed8 !important;
        color: #ffffff !important;
    }
    div.stButton.st-key-refresh_6thsense_data > button:focus,
    .st-key-refresh_6thsense_data div.stButton > button:focus {
        box-shadow: 0 0 0 0.2rem rgba(37, 99, 235, 0.25) !important;
    }

    .sub-title {
        color: #66788a;
        font-size: .94rem;
        margin-bottom: 1.2rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Show only the active dashboard heading; tapping it advances to the next dashboard.
st.page_link("pages/INDEX_TOPPERS.py", label="6thSense", icon="✨")



# Manual symbols are stored in this repository and remain saved until changed.
import base64
import json

REPOSITORY = "Servejit/Vardaan"
BRANCH = "main"
DATA_PATH = "data/manual_symbols.json"
API_URL = f"https://api.github.com/repos/{REPOSITORY}/contents/{DATA_PATH}"
# Read common Streamlit secret key formats without exposing the token.
# Streamlit secrets may be configured as a top-level key or under [github].
github_token = ""
secret_errors = []
try:
    for secret_name in ("GITHUB_TOKEN", "github_token", "GH_TOKEN", "gh_token"):
        try:
            value = st.secrets[secret_name]
        except Exception:
            value = ""
        if value:
            github_token = str(value).strip()
            break

    if not github_token:
        try:
            github_section = st.secrets["github"]
            if hasattr(github_section, "get"):
                github_token = str(
                    github_section.get("token", "")
                    or github_section.get("GITHUB_TOKEN", "")
                    or ""
                ).strip()
        except Exception:
            pass
except Exception as exc:
    secret_errors.append(str(exc)[:160])

def github_headers():
    return {
        "Authorization": f"Bearer {github_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

def load_symbols():
    response = requests.get(API_URL, headers=github_headers(),
                            params={"ref": BRANCH}, timeout=20)
    if response.status_code == 404:
        raise RuntimeError(
            "GitHub could not find the saved-symbol file or repository. "
            "Check repository access and data/manual_symbols.json."
        )
    if not response.ok:
        detail = response.text[:300].replace("\\n", " ")
        raise RuntimeError(
            f"GitHub read failed (HTTP {response.status_code}): {detail}"
        )
    payload = response.json()
    raw = base64.b64decode(payload["content"]).decode("utf-8")
    data = json.loads(raw or "[]")
    if not isinstance(data, list):
        raise ValueError("Saved symbol data is not a list.")
    cleaned = []
    for item in data:
        symbol = str(item).strip().upper()
        if symbol and symbol not in cleaned:
            cleaned.append(symbol)
    return cleaned, payload["sha"]

def save_symbols(symbol_list, current_sha):
    encoded = base64.b64encode(
        json.dumps(symbol_list, indent=2).encode("utf-8")
    ).decode("ascii")
    payload = {"message": "Update 6thSense manual symbols",
               "content": encoded, "branch": BRANCH}
    if current_sha:
        payload["sha"] = current_sha
    response = requests.put(API_URL, headers=github_headers(),
                            json=payload, timeout=20)
    if not response.ok:
        detail = response.text[:300].replace("\\n", " ")
        if response.status_code == 401:
            reason = "Token is invalid or expired."
        elif response.status_code == 403:
            reason = "Token lacks Contents: Read and write permission for Servejit/Vardaan, or GitHub rate-limited the request."
        elif response.status_code == 409:
            reason = "The saved-symbol file changed at the same time. Refresh the page and try again."
        else:
            reason = "Check the token and repository permissions."
        raise RuntimeError(
            f"GitHub save failed (HTTP {response.status_code}). {reason} {detail}"
        )
    return response.json().get("content", {}).get("sha")

if not github_token:
    st.error("Persistent symbol storage needs GITHUB_TOKEN in Streamlit app secrets, "
             "with Contents: Read and write permission for this repository.")
    st.stop()

try:
    manual_symbols, file_sha = load_symbols()
except Exception as exc:
    st.error(f"Could not load saved symbols from GitHub: {exc}")
    st.stop()

with st.expander(f"Manage Manual Symbols · {len(manual_symbols)} saved", expanded=False):
    with st.form("add_manual_symbols_form", clear_on_submit=True):
        symbols_text = st.text_area(
            "Symbols", placeholder="ADANIENSOL\nASIANPAINT\nAUROPHARMA",
            height=150, label_visibility="collapsed")
        add_clicked = st.form_submit_button("Add Symbols", use_container_width=True)
    if add_clicked:
        incoming = []
        for line in symbols_text.replace(",", "\n").splitlines():
            symbol = line.strip().upper()
            if symbol and symbol not in incoming:
                incoming.append(symbol)
        added = [symbol for symbol in incoming if symbol not in manual_symbols]
        if not incoming:
            st.warning("Enter at least one symbol.")
        elif not added:
            st.info("All entered symbols are already saved.")
        else:
            try:
                save_symbols(manual_symbols + added, file_sha)
                st.success(f"Added {len(added)} symbol(s).")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not save symbols: {exc}")

    if manual_symbols:
        selected_to_delete = st.multiselect(
            "Select symbols to delete", options=manual_symbols,
            key="manual_symbols_to_delete")
        del_col, all_col = st.columns(2)
        with del_col:
            delete_selected = st.button("Delete Selected", use_container_width=True,
                                        disabled=not selected_to_delete)
        with all_col:
            delete_all = st.button("Delete All", use_container_width=True)
        if delete_selected:
            updated = [s for s in manual_symbols if s not in selected_to_delete]
            try:
                save_symbols(updated, file_sha)
                st.success(f"Deleted {len(selected_to_delete)} symbol(s).")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not delete selected symbols: {exc}")
        if delete_all:
            st.session_state["confirm_delete_all_manual_symbols"] = True
        if st.session_state.get("confirm_delete_all_manual_symbols", False):
            st.warning("This will remove every saved manual symbol.")
            confirm_col, cancel_col = st.columns(2)
            with confirm_col:
                if st.button("Confirm Delete All", type="primary", use_container_width=True):
                    try:
                        save_symbols([], file_sha)
                        st.session_state["confirm_delete_all_manual_symbols"] = False
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Could not delete all symbols: {exc}")
            with cancel_col:
                if st.button("Cancel", use_container_width=True):
                    st.session_state["confirm_delete_all_manual_symbols"] = False
                    st.rerun()
        st.caption("Saved symbols: " + " · ".join(manual_symbols))
    else:
        st.caption("No manual symbols saved yet.")

stocks = {"6thSense": manual_symbols}
all_symbols = list(manual_symbols)

@st.cache_data(ttl=900, show_spinner=False)
def fetch_last_20_lows(symbols, refresh_key):
    tickers = [f"{symbol}.NS" for symbol in symbols]
    downloaded = yf.download(
        tickers=tickers,
        period="4mo",
        interval="1d",
        group_by="ticker",
        auto_adjust=False,
        actions=False,
        threads=True,
        progress=False,
    )

    if downloaded is None or downloaded.empty:
        return pd.DataFrame(), [], {}

    # Always exclude the current India calendar date. The table therefore
    # advances to the previous completed session only on the next date.
    # This also prevents an intraday/current-day candle from entering the table.
    today_ist = datetime.now(IST).date()
    downloaded = downloaded[
        [pd.Timestamp(value).date() < today_ist for value in downloaded.index]
    ]

    if downloaded.empty:
        return pd.DataFrame(), [], {symbol: "No completed daily data" for symbol in symbols}

    session_dates = list(downloaded.index[-20:])
    date_labels = [pd.Timestamp(value).strftime("%d %b") for value in session_dates]
    table = pd.DataFrame(index=symbols, columns=date_labels + ["Previous Close"], dtype="float64")
    errors = {}
    high_by_symbol = {}

    for symbol in symbols:
        ticker = f"{symbol}.NS"
        try:
            if isinstance(downloaded.columns, pd.MultiIndex):
                if ticker in downloaded.columns.get_level_values(0):
                    low_series = downloaded[ticker]["Low"]
                elif ticker in downloaded.columns.get_level_values(-1):
                    low_series = downloaded.xs(ticker, axis=1, level=-1)["Low"]
                else:
                    errors[symbol] = "No data returned"
                    continue
            else:
                if "Low" not in downloaded.columns:
                    errors[symbol] = "Low column unavailable"
                    continue
                low_series = downloaded["Low"]

            if isinstance(downloaded.columns, pd.MultiIndex):
                if ticker in downloaded.columns.get_level_values(0):
                    high_series = downloaded[ticker]["High"]
                else:
                    high_series = downloaded.xs(ticker, axis=1, level=-1)["High"]
            else:
                high_series = downloaded["High"]
            high_series = pd.to_numeric(high_series, errors="coerce").dropna()
            high_series.index = pd.to_datetime(high_series.index)
            high_by_symbol[symbol] = high_series.reindex(pd.to_datetime(session_dates))

            low_series = pd.to_numeric(low_series, errors="coerce").dropna()
            low_series.index = pd.to_datetime(low_series.index)
            aligned = low_series.reindex(pd.to_datetime(session_dates))
            table.loc[symbol, date_labels] = aligned.to_numpy()
            if low_series.empty:
                errors[symbol] = "No low-price data"
            # The last completed daily Close is the previous session's close.
            # Keep it internally for the Yahoo Finance fallback percentage.
            close_series = downloaded[ticker]["Close"] if isinstance(downloaded.columns, pd.MultiIndex) and ticker in downloaded.columns.get_level_values(0) else (
                downloaded.xs(ticker, axis=1, level=-1)["Close"]
                if isinstance(downloaded.columns, pd.MultiIndex) and ticker in downloaded.columns.get_level_values(-1)
                else downloaded["Close"]
            )
            close_series = pd.to_numeric(close_series, errors="coerce").dropna()
            if not close_series.empty:
                table.loc[symbol, "Previous Close"] = float(close_series.iloc[-1])
        except Exception as exc:
            errors[symbol] = str(exc)[:120]

    # Fetch today's intraday candles separately for current price and OHLC.
    # Five-minute bars provide the latest available traded price and today's
    # session Open, High and Low. If no bars exist today, these fields stay blank.
    today_prices = pd.DataFrame(index=symbols, columns=["Live Price", "Open", "High", "Low"], dtype="float64")
    try:
        intraday = yf.download(
            tickers=tickers,
            period="1d",
            interval="5m",
            group_by="ticker",
            auto_adjust=False,
            actions=False,
            threads=True,
            progress=False,
        )
        if intraday is not None and not intraday.empty:
            intraday_index = pd.to_datetime(intraday.index)
            if intraday_index.tz is not None:
                intraday_dates = intraday_index.tz_convert(IST).date
            else:
                intraday_dates = intraday_index.date
            today_mask = [value == today_ist for value in intraday_dates]
            intraday = intraday.loc[today_mask]

            for symbol in symbols:
                ticker = f"{symbol}.NS"
                try:
                    if isinstance(intraday.columns, pd.MultiIndex):
                        if ticker in intraday.columns.get_level_values(0):
                            bars = intraday[ticker]
                        elif ticker in intraday.columns.get_level_values(-1):
                            bars = intraday.xs(ticker, axis=1, level=-1)
                        else:
                            continue
                    else:
                        if len(symbols) != 1:
                            continue
                        bars = intraday

                    bars = bars.copy()
                    for field in ["Open", "High", "Low", "Close"]:
                        if field in bars.columns:
                            bars[field] = pd.to_numeric(bars[field], errors="coerce")
                    bars = bars.dropna(subset=["Close"])
                    if bars.empty:
                        continue
                    today_prices.loc[symbol, "Live Price"] = bars["Close"].iloc[-1]
                    today_prices.loc[symbol, "Open"] = bars["Open"].dropna().iloc[0] if bars["Open"].notna().any() else None
                    today_prices.loc[symbol, "High"] = bars["High"].max()
                    today_prices.loc[symbol, "Low"] = bars["Low"].min()
                except Exception:
                    continue
    except Exception:
        pass

    table = table.rename_axis("Symbol").reset_index()
    today_prices = today_prices.rename_axis("Symbol").reset_index()
    table = table.merge(today_prices, on="Symbol", how="left")

    # Rank each symbol's available 20 session lows from lowest to highest.
    # Missing values are ignored; if fewer than five prices exist, remaining
    # Green columns stay blank.
    green_rows = []
    for _, row in table.iterrows():
        lowest_five = sorted(
            pd.to_numeric(row[date_labels], errors="coerce").dropna().tolist()
        )[:5]
        green_rows.append(lowest_five + [None] * (5 - len(lowest_five)))

    green_columns = [f"Green.{number}" for number in range(1, 6)]
    green_table = pd.DataFrame(green_rows, columns=green_columns)
    today_columns = ["Live Price", "Open", "High", "Low"]
    table = pd.concat(
        [table[["Symbol"] + today_columns], green_table, table[date_labels], table[["Previous Close"]]],
        axis=1,
    )

    # Count consecutive completed sessions from newest to oldest using daily OHLC.
    # O2L.Cn counts O2L% < -1; O2H.Cn counts O2H% > +1.
    o2l_counts = {}
    o2h_counts = {}
    for symbol in symbols:
        ticker = f"{symbol}.NS"
        try:
            if isinstance(downloaded.columns, pd.MultiIndex):
                if ticker in downloaded.columns.get_level_values(0):
                    stock_data = downloaded[ticker]
                elif ticker in downloaded.columns.get_level_values(-1):
                    stock_data = downloaded.xs(ticker, axis=1, level=-1)
                else:
                    stock_data = pd.DataFrame()
            else:
                stock_data = downloaded
            if stock_data.empty or not {"Open", "High", "Low"}.issubset(stock_data.columns):
                o2l_counts[symbol] = 0
                o2h_counts[symbol] = 0
                continue
            daily_open = pd.to_numeric(stock_data["Open"], errors="coerce").reindex(pd.to_datetime(session_dates))
            daily_low = pd.to_numeric(stock_data["Low"], errors="coerce").reindex(pd.to_datetime(session_dates))
            daily_high = pd.to_numeric(stock_data["High"], errors="coerce").reindex(pd.to_datetime(session_dates))
            o2l_values = ((daily_low - daily_open) / daily_open.where(daily_open != 0)) * 100
            o2h_values = ((daily_high - daily_open) / daily_open.where(daily_open != 0)) * 100
            o2l_count = 0
            for value in reversed(o2l_values.tolist()):
                if pd.isna(value) or not value < -1:
                    break
                o2l_count += 1
            o2h_count = 0
            for value in reversed(o2h_values.tolist()):
                if pd.isna(value) or not value > 1:
                    break
                o2h_count += 1
            o2l_counts[symbol] = o2l_count
            o2h_counts[symbol] = o2h_count
        except Exception:
            o2l_counts[symbol] = 0
            o2h_counts[symbol] = 0

    table["O2L.Cn"] = table.index.map(o2l_counts).fillna(0).astype(int)
    table["O2H.Cn"] = table.index.map(o2h_counts).fillna(0).astype(int)

    return table, date_labels, errors


# Map every manually entered symbol to its index and calculate its % change
# rank against the complete membership of that index.
@st.cache_data(ttl=900, show_spinner=False)
def fetch_full_index_rank_data(index_symbols, refresh_key):
    symbols = list(index_symbols)
    if not symbols:
        return {}
    tickers = [f"{symbol}.NS" for symbol in symbols]
    today_ist = datetime.now(IST).date()

    daily = yf.download(
        tickers=tickers, period="5d", interval="1d", group_by="ticker",
        auto_adjust=False, actions=False, threads=True, progress=False,
    )
    intraday = yf.download(
        tickers=tickers, period="1d", interval="5m", group_by="ticker",
        auto_adjust=False, actions=False, threads=True, progress=False,
    )

    def ticker_frame(data, ticker, single_ticker=False):
        if data is None or data.empty:
            return pd.DataFrame()
        if isinstance(data.columns, pd.MultiIndex):
            if ticker in data.columns.get_level_values(0):
                return data[ticker].copy()
            if ticker in data.columns.get_level_values(-1):
                return data.xs(ticker, axis=1, level=-1).copy()
            return pd.DataFrame()
        return data.copy() if single_ticker else pd.DataFrame()

    changes = {}
    for symbol in symbols:
        ticker = f"{symbol}.NS"
        try:
            daily_frame = ticker_frame(daily, ticker, len(symbols) == 1)
            intraday_frame = ticker_frame(intraday, ticker, len(symbols) == 1)
            if daily_frame.empty or "Close" not in daily_frame:
                continue
            daily_frame = daily_frame.copy()
            daily_frame.index = pd.to_datetime(daily_frame.index)
            completed = daily_frame[
                [pd.Timestamp(value).date() < today_ist for value in daily_frame.index]
            ]
            closes = pd.to_numeric(completed["Close"], errors="coerce").dropna()
            if closes.empty:
                continue
            previous_close = float(closes.iloc[-1])

            if intraday_frame.empty or "Close" not in intraday_frame:
                continue
            intraday_frame = intraday_frame.copy()
            intraday_index = pd.to_datetime(intraday_frame.index)
            if intraday_index.tz is not None:
                bar_dates = intraday_index.tz_convert(IST).date
            else:
                bar_dates = intraday_index.date
            intraday_frame = intraday_frame.loc[[value == today_ist for value in bar_dates]]
            live_closes = pd.to_numeric(intraday_frame["Close"], errors="coerce").dropna()
            if live_closes.empty or previous_close == 0:
                continue
            live_price = float(live_closes.iloc[-1])
            changes[symbol] = ((live_price - previous_close) / previous_close) * 100
        except Exception:
            continue
    return changes


# Load the full index membership list. Symbols outside these indexes are
# labelled Other and intentionally have no index rank.
try:
    membership_df = pd.read_csv(STOCKLIST_FILE)
    membership_df["Index"] = membership_df["Index"].astype(str).str.strip()
    membership_df["Symbol"] = membership_df["Symbol"].astype(str).str.strip().str.upper()
    membership_df = membership_df.dropna(subset=["Index", "Symbol"])
    symbol_to_index = {}
    for _, membership_row in membership_df.iterrows():
        symbol_to_index.setdefault(membership_row["Symbol"], membership_row["Index"])
    index_rank_members = {
        index_name: sorted(group["Symbol"].dropna().astype(str).str.upper().unique().tolist())
        for index_name, group in membership_df.groupby("Index")
    }
except Exception:
    symbol_to_index = {}
    index_rank_members = {}

needed_index_names = {
    symbol_to_index.get(symbol, "Other") for symbol in manual_symbols
} - {"Other"}
all_index_symbols = sorted({
    symbol
    for index_name in needed_index_names
    for symbol in index_rank_members.get(index_name, [])
})

refresh_key = st.button("Refresh 6thSense Data", type="secondary", key="refresh_6thsense_data")
if refresh_key:
    fetch_last_20_lows.clear()
    st.session_state["sixthsense_green_selector_radio"] = "Green.1"
    fetch_full_index_rank_data.clear()

with st.spinner("Checking % change ranks across the full indexes..."):
    full_index_changes = fetch_full_index_rank_data(
        tuple(all_index_symbols),
        datetime.now(IST).strftime("%Y%m%d%H%M") if refresh_key else "cached"
    )
index_rank_lookup = {}
for index_name, members in index_rank_members.items():
    member_changes = pd.Series({
        symbol: full_index_changes.get(symbol)
        for symbol in members
    }, dtype="float64").dropna()
    member_ranks = member_changes.rank(method="min", ascending=False)
    index_rank_lookup[index_name] = member_ranks.to_dict()

with st.spinner("Fetching daily low prices for saved 6thSense symbols..."):
    low_table, date_columns, fetch_errors = fetch_last_20_lows(
        tuple(all_symbols), datetime.now(IST).strftime("%Y%m%d%H%M") if refresh_key else "cached"
    )

if not date_columns:
    st.error("No completed daily market data was returned. Please try refreshing shortly.")
    st.stop()

# Separate Green.1–Green.5 buttons, matching the original Green Zone layout.
green_columns = [f"Green.{number}" for number in range(1, 6)]
distance_source = st.radio(
    "Green selection",
    green_columns,
    index=0,
    horizontal=True,
    label_visibility="collapsed",
    key="sixthsense_green_selector_radio",
)




def build_zone_excel(dataframe, zone):
    """Create one downloadable Excel workbook while retaining table font colours."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    export_df = dataframe.drop(columns=["__symbol_colour"], errors="ignore").copy()
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = zone[:31]

    header_fill = "E8F5EC" if zone == "GREEN" else "FFE5E8"
    header_font = "166534" if zone == "GREEN" else "991B1B"
    for column_number, column_name in enumerate(export_df.columns, start=1):
        cell = worksheet.cell(row=1, column=column_number, value=str(column_name))
        cell.font = Font(name="Arial", bold=True, color=header_font)
        cell.fill = PatternFill("solid", fgColor=header_fill)
        cell.alignment = Alignment(horizontal="center")

    symbol_colours = {
        "index-green": "16803C",
        "combined-blue": "2563EB",
        "index-red": "DC2626",
        "combined-orange": "F97316",
    }
    for row_number, (_, row) in enumerate(export_df.iterrows(), start=2):
        original_row = dataframe.loc[row.name]
        symbol_colour = symbol_colours.get(str(original_row.get("__symbol_colour", "")), "263445")
        for column_number, column_name in enumerate(export_df.columns, start=1):
            value = row[column_name]
            if pd.isna(value):
                value = None
            elif hasattr(value, "item"):
                value = value.item()

            cell = worksheet.cell(row=row_number, column=column_number, value=value)
            cell.font = Font(name="Arial", size=10, color="263445")
            if column_name == "Symbol":
                cell.font = Font(name="Arial", size=10, bold=True, color=symbol_colour)
            elif str(column_name).startswith("Green."):
                cell.font = Font(name="Arial", size=10, bold=True, color="16803C")
            if isinstance(value, (int, float)):
                cell.number_format = "0.00"

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions
    for column_cells in worksheet.columns:
        column_letter = column_cells[0].column_letter
        max_length = max(len(str(cell.value or "")) for cell in column_cells)
        worksheet.column_dimensions[column_letter].width = min(max(max_length + 3, 12), 24)

    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return output.getvalue()


for index_name in INDEX_ORDER:
    symbols = stocks[index_name]
    index_table = low_table[low_table["Symbol"].isin(symbols)].copy()
    if index_table.empty:
        with st.expander(f"{index_name} · {len(symbols)} stocks", expanded=True):
            st.warning("No prices were returned for this index.")
        continue

    total_live = pd.to_numeric(index_table["Live Price"], errors="coerce")
    total_low = pd.to_numeric(index_table["Low"], errors="coerce")
    total_high = pd.to_numeric(index_table["High"], errors="coerce")
    total_previous_close = pd.to_numeric(index_table["Previous Close"], errors="coerce")
    total_pct_chg = (
        (total_live - total_previous_close)
        / total_previous_close.where(total_previous_close != 0) * 100
    ).sum(skipna=True)
    total_l2h = (((total_live - total_low) / total_low.where(total_low != 0)) * 100).sum(skipna=True)
    total_h2l = (((total_live - total_high) / total_high.where(total_high != 0)) * 100).sum(skipna=True)
    l2h_values = ((total_live - total_low) / total_low.where(total_low != 0)) * 100
    h2l_values = ((total_live - total_high) / total_high.where(total_high != 0)) * 100
    l2h_above_one_count = int((l2h_values > 1).sum())
    h2l_below_minus_one_count = int((h2l_values < -1).sum())
    expander_label = (
        f"{index_name} · {len(symbols)} stocks · L2H>1: :green[{l2h_above_one_count}] · H2L<-1: :red[{h2l_below_minus_one_count}]  \n"
        f"% Chg: {total_pct_chg:+.2f}%  ·  L2H%: {total_l2h:+.2f}%  ·  H2L%: {total_h2l:+.2f}%"
    )
    with st.expander(expander_label, expanded=True):

        # Use Yahoo Finance for both Live Price and percentage change.
        # The Live Price comes from the latest available 5-minute intraday bar;
        # percentage change is measured against the previous completed daily close.
        live_prices = pd.to_numeric(index_table["Live Price"], errors="coerce")
        previous_closes = pd.to_numeric(index_table["Previous Close"], errors="coerce")
        pct_changes = (
            (live_prices - previous_closes) /
            previous_closes.where(previous_closes != 0)
        ) * 100
        pct_ranks = pct_changes.rank(method="min", ascending=False)
        top_position_labels = []
        index_position_labels = []
        for row_index, pct_change in pct_changes.items():
            manual_rank = pct_ranks.loc[row_index]
            if pd.notna(pct_change) and pd.notna(manual_rank) and manual_rank <= 5:
                manual_label = f"T{int(manual_rank)} ({pct_change:.2f}%)"
            else:
                manual_label = "-"

            symbol = str(index_table.loc[row_index, "Symbol"]).upper()
            symbol_index = symbol_to_index.get(symbol, "Other")
            index_rank = index_rank_lookup.get(symbol_index, {}).get(symbol)
            if symbol_index == "Other":
                index_label = "Other"
            elif pd.notna(index_rank):
                index_label = f"T{int(index_rank)}, {symbol_index}"
            else:
                index_label = symbol_index
            top_position_labels.append(manual_label)
            index_position_labels.append(index_label)
        index_table["Top Positions"] = top_position_labels
        index_table["Index Position"] = index_position_labels
        # Previous Close is used internally for % change, not displayed.
        index_table = index_table.drop(columns=["Previous Close"], errors="ignore")

        # Recalculate Near Distance from the currently selected Green column.
        def selected_distance(row):
            live_price = pd.to_numeric(pd.Series([row.get("Live Price")]), errors="coerce").iloc[0]
            reference_low = pd.to_numeric(pd.Series([row.get(distance_source)]), errors="coerce").iloc[0]
            if pd.isna(live_price) or pd.isna(reference_low) or reference_low == 0:
                return ""
            distance_pct = ((live_price - reference_low) / reference_low) * 100
            if distance_pct > 0:
                return f"{distance_pct:.2f}% above"
            if distance_pct < 0:
                return f"{abs(distance_pct):.2f}% below"
            return "0.00%"
        index_table["Near Distance"] = index_table.apply(selected_distance, axis=1)
        live_prices = pd.to_numeric(index_table["Live Price"], errors="coerce")
        day_lows = pd.to_numeric(index_table["Low"], errors="coerce")
        index_table["L2H%"] = (
            (live_prices - day_lows) / day_lows.where(day_lows != 0)
        ) * 100
        day_highs = pd.to_numeric(index_table["High"], errors="coerce")
        index_table["H2L%"] = (
            (live_prices - day_highs) / day_highs.where(day_highs != 0)
        ) * 100
        day_opens = pd.to_numeric(index_table["Open"], errors="coerce")
        index_table["O2L%"] = (
            (pd.to_numeric(index_table["Low"], errors="coerce") - day_opens)
            / day_opens.where(day_opens != 0)
        ) * 100
        index_table["O2H%"] = (
            (pd.to_numeric(index_table["High"], errors="coerce") - day_opens)
            / day_opens.where(day_opens != 0)
        ) * 100
        index_table["% Chg"] = pct_changes

        # Qualify against the current index averages and the averages across
        # all three indexes. Per-index matches are green; combined matches blue.
        for metric in ["% Chg", "L2H%", "H2L%"]:
            index_table[metric] = pd.to_numeric(index_table[metric], errors="coerce")

        index_means = {
            metric: index_table[metric].mean()
            for metric in ["% Chg", "L2H%", "H2L%"]
        }
        combined_data = low_table[low_table["Symbol"].isin(all_symbols)].copy()
        combined_live = pd.to_numeric(combined_data["Live Price"], errors="coerce")
        combined_prev = pd.to_numeric(combined_data["Previous Close"], errors="coerce")
        combined_low = pd.to_numeric(combined_data["Low"], errors="coerce")
        combined_high = pd.to_numeric(combined_data["High"], errors="coerce")
        combined_metrics = pd.DataFrame({
            "% Chg": (combined_live - combined_prev) / combined_prev.where(combined_prev != 0) * 100,
            "L2H%": (combined_live - combined_low) / combined_low.where(combined_low != 0) * 100,
            "H2L%": (combined_live - combined_high) / combined_high.where(combined_high != 0) * 100,
        })
        combined_means = combined_metrics.mean()
        qualifies_index = (
            (index_table["% Chg"] < index_means["% Chg"]) &
            (index_table["L2H%"] > index_means["L2H%"]) &
            (index_table["H2L%"] > index_means["H2L%"])
        )
        qualifies_combined = (
            (index_table["% Chg"] < combined_means["% Chg"]) &
            (index_table["L2H%"] > combined_means["L2H%"]) &
            (index_table["H2L%"] > combined_means["H2L%"])
        )
        index_table["__symbol_colour"] = ""
        index_table.loc[qualifies_index, "__symbol_colour"] = "index-green"
        index_table.loc[qualifies_combined, "__symbol_colour"] = "combined-blue"
        index_table = index_table[
            ["Symbol", "L2H%", "H2L%", "O2L%", "O2H%", "O2L.Cn", "O2H.Cn", "% Chg", "Top Positions", "Index Position", "Near Distance"]
            + [
                column for column in index_table.columns
                if column not in (
                    "Symbol", "L2H%", "H2L%", "O2L%", "O2H%", "O2L.Cn", "O2H.Cn", "% Chg",
                    "Top Positions", "Index Position", "Near Distance"
                )
            ]
        ]

        # Keep the internal colour flag through rendering, but never display or
        # numerically convert it.
        numeric_columns = [
            column for column in index_table.columns
            if column not in (
                "Symbol", "Top Positions", "Index Position", "Near Distance", "__symbol_colour"
            )
        ]
        green_columns = [f"Green.{number}" for number in range(1, 6)]
        for column in numeric_columns:
            index_table[column] = pd.to_numeric(index_table[column], errors="coerce")

        # Render a sortable HTML table because Streamlit's dataframe grid does not
        # expose reliable per-column header font styling. The selected Green heading
        # is highlighted directly, and sorting remains available on every heading.
        import html as html_lib
        import json

        # Keep the internal colour flag for rendering, but never display it as a table column.
        historical_columns = list(date_columns)
        headers = [column for column in index_table.columns if column != "__symbol_colour"]
        headers.insert(headers.index("Green.5") + 1, "More")
        header_html = "".join(
            '<th class="more-toggle" data-more-toggle="1">More</th>'
            if column == "More"
            else (
                '<th class="historical-col" data-col="' + str(i) + '">' + html_lib.escape(str(column)) + ' <span class="sort-mark"></span></th>'
                if column in historical_columns
                else (
                    '<th class="selected-green" data-col="' + str(i) + '">' + html_lib.escape(str(column)) + ' <span class="sort-mark"></span></th>'
                    if column == distance_source
                    else '<th data-col="' + str(i) + '">' + html_lib.escape(str(column)) + ' <span class="sort-mark"></span></th>'
                )
            )
            for i, column in enumerate(headers)
        )

        body_rows = [];
        for _, data_row in index_table.iterrows():
            cells = []
            for column in headers:
                if column == "More":
                    cells.append('<td class="more-toggle-cell"></td>')
                    continue
                value = data_row[column]
                if pd.isna(value):
                    display_value = ""
                    sort_value = ""
                elif column == "Symbol":
                    display_value = str(value)
                    sort_value = str(value).lower()
                elif column == "Near Distance":
                    display_value = str(value)
                    try:
                        # Sort by absolute distance from the selected Green price:
                        # the closest percentages come first, whether above or below.
                        distance_number = abs(float(str(value).split("%", 1)[0]))
                        sort_value = str(distance_number)
                    except (TypeError, ValueError):
                        sort_value = ""
                elif column == "Index Position":
                    display_value = str(value)
                    try:
                        sort_value = str(int(display_value.split(",", 1)[0].strip().lstrip("T")))
                    except (IndexError, TypeError, ValueError):
                        sort_value = ""
                elif column == "Top Positions":
                    display_value = str(value)
                    try:
                        sort_value = str(float(display_value.split("(", 1)[1].split("%", 1)[0]))
                    except (IndexError, TypeError, ValueError):
                        sort_value = ""
                else:
                    number = float(value)
                    display_value = str(int(round(number))) if column in ("O2L.Cn", "O2H.Cn") else f"{number:.2f}"
                    sort_value = str(number)
                cell_class = "green-value" if column in green_columns else ""
                if column in historical_columns:
                    cell_class += " historical-col"
                if column == "Symbol":
                    symbol_colour = data_row.get("__symbol_colour", "")
                    cell_class = (cell_class + " " + symbol_colour).strip()
                cells.append(
                    '<td class="' + cell_class + '" data-sort="' +
                    html_lib.escape(sort_value, quote=True) + '">' +
                    html_lib.escape(display_value) + '</td>'
                )
            body_rows.append("<tr>" + "".join(cells) + "</tr>")

        table_html = """
        <style>
          * { box-sizing: border-box; }
          .table-wrap { width: 100%; overflow: auto; max-height: 560px; border: 1px solid #e2e8f0; border-radius: 8px; background: white; }
          table { border-collapse: separate; border-spacing: 0; width: max-content; min-width: 100%; font-family: Arial, sans-serif; font-size: 13px; white-space: nowrap; }
          thead th { position: sticky; top: 0; z-index: 2; background: #f1f5f9; color: #263445; font-weight: 700; padding: 9px 10px; border-bottom: 1px solid #cbd5e1; text-align: right; cursor: pointer; user-select: none; }
          thead th:first-child, tbody td:first-child { text-align: left; position: sticky; left: 0; }
          thead th:first-child { z-index: 4; }
          tbody td { padding: 8px 10px; border-bottom: 1px solid #edf1f5; text-align: right; color: #273444; background: white; }
          tbody td:first-child { z-index: 1; font-weight: 600; }
          tbody tr:hover td { background: #f8fafc; }
          thead th.selected-green { color: #16803c !important; font-weight: 800 !important; background: #e8f5ec; }
          tbody td.green-value { color: #16803c !important; font-weight: 700 !important; }
          .historical-col { display: none; }
          .more-toggle { color: #2563eb !important; font-weight: 800 !important; cursor: pointer; text-align: center !important; }
          .more-toggle-cell { text-align: center !important; }
          tbody td.index-green { color: #16803c !important; font-weight: 800 !important; }
          tbody td.combined-blue { color: #2563eb !important; font-weight: 800 !important; }
          thead th.selected-green { color: #16803c !important; font-weight: 800 !important; background: #e8f5ec; }
          .sort-mark { color: #64748b; font-size: 10px; }
        </style>
        <div class="table-wrap">
          <table id="index-table">
            <thead><tr>__HEADERS__</tr></thead>
            <tbody>__ROWS__</tbody>
          </table>
        </div>
        <script>
          (function () {
            const table = document.getElementById("index-table");
            const headers = table.querySelectorAll("thead th");
            const tbody = table.querySelector("tbody");
            let activeColumn = -1;
            let ascending = true;
            let historicalVisible = false;
            window.toggleHistoricalColumns = function () {
              historicalVisible = !historicalVisible;
              table.querySelectorAll(".historical-col").forEach((cell) => {
                cell.style.display = historicalVisible ? "table-cell" : "none";
              });
              table.querySelectorAll(".more-toggle").forEach((cell) => {
                cell.textContent = historicalVisible ? "Less" : "More";
              });
              table.querySelectorAll(".more-button").forEach((cell) => {
                cell.textContent = historicalVisible ? "Less" : "More";
              });
            };
            headers.forEach((header) => {
              if (header.dataset.moreToggle === "1") {
                header.addEventListener("click", () => window.toggleHistoricalColumns());
                return;
              }
              header.addEventListener("click", () => {
                const column = Number(header.dataset.col);
                ascending = column === activeColumn ? !ascending : true;
                activeColumn = column;
                const rows = Array.from(tbody.querySelectorAll("tr"));
                rows.sort((a, b) => {
                  const av = a.children[column].dataset.sort || "";
                  const bv = b.children[column].dataset.sort || "";
                  const an = Number(av);
                  const bn = Number(bv);
                  // Keep missing values at the bottom in either sort direction.
                  if (av === "" && bv !== "") return 1;
                  if (av !== "" && bv === "") return -1;
                  if (av === "" && bv === "") return 0;
                  let comparison;
                  if (Number.isFinite(an) && Number.isFinite(bn)) {
                    comparison = an - bn;
                  } else {
                    comparison = av.localeCompare(bv, undefined, {numeric: true});
                  }
                  return (ascending ? 1 : -1) * comparison;
                });
                rows.forEach((row) => tbody.appendChild(row));
                headers.forEach((item) => item.querySelector(".sort-mark").textContent = "");
                header.querySelector(".sort-mark").textContent = ascending ? "▲" : "▼";
              });
            });
          })();
        </script>
        """.replace("__HEADERS__", header_html).replace("__ROWS__", "".join(body_rows))
        st.components.v1.html(table_html, height=580, scrolling=True)

        st.download_button(
            label="Download Excel",
            data=build_zone_excel(index_table, "GREEN"),
            file_name="6thsense_green_zone.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="download_6thsense_green_table",
            use_container_width=True,
        )

failed_symbols = [symbol for symbol in all_symbols if symbol in fetch_errors]
if failed_symbols:
    with st.expander(f"Data unavailable for {len(failed_symbols)} stock(s)"):
        st.write(", ".join(failed_symbols))
        st.caption("These symbols did not return usable daily low-price data from Yahoo Finance.")
