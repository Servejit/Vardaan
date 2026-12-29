import csv
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st
import yfinance as yf

st.set_page_config(
    page_title="Index Toppers",
    page_icon="📊",
    layout="wide",
)

ROOT = Path(__file__).resolve().parent
STOCKLIST_FILE = ROOT / "stocklist.csv"
INDEX_ORDER = ["NIFTY 50", "NIFTY NEXT 50", "NIFTY MIDCAP 50"]
IST = ZoneInfo("Asia/Kolkata")

st.markdown(
    """
    <style>
    .stApp {
        background: linear-gradient(145deg, #f7fafc 0%, #ffffff 55%, #f2f6fb 100%);
    }
    [data-testid="stMainBlockContainer"] {
        max-width: 1500px;
        padding-top: 1.5rem;
    }
    .main-title {
        font-size: 2.1rem;
        font-weight: 850;
        letter-spacing: .02em;
        color: #17365d;
        margin-bottom: .1rem;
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

st.markdown('<div class="main-title">INDEX TOPPERS</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-title">Daily low prices for the latest 20 completed trading sessions</div>',
    unsafe_allow_html=True,
)

if not STOCKLIST_FILE.exists():
    st.error("stocklist.csv was not found. Keep it in the same folder as app.py.")
    st.stop()

stocks = {name: [] for name in INDEX_ORDER}
try:
    with STOCKLIST_FILE.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if not {"Index", "Symbol"}.issubset(set(reader.fieldnames or [])):
            st.error("stocklist.csv must contain the columns: Index, Symbol.")
            st.stop()

        for row in reader:
            index_name = (row.get("Index") or "").strip()
            symbol = (row.get("Symbol") or "").strip()
            if index_name in stocks and symbol and symbol not in stocks[index_name]:
                stocks[index_name].append(symbol)
except Exception as exc:
    st.error(f"Could not read stocklist.csv: {exc}")
    st.stop()

all_symbols = list(dict.fromkeys(
    symbol for index_name in INDEX_ORDER for symbol in stocks[index_name]
))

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
    table = pd.DataFrame(index=symbols, columns=date_labels, dtype="float64")
    errors = {}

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

            low_series = pd.to_numeric(low_series, errors="coerce").dropna()
            low_series.index = pd.to_datetime(low_series.index)
            aligned = low_series.reindex(pd.to_datetime(session_dates))
            table.loc[symbol] = aligned.to_numpy()
            if low_series.empty:
                errors[symbol] = "No low-price data"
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
        [table[["Symbol"] + today_columns], green_table, table[date_labels]],
        axis=1,
    )

return table, ["Near Distance"] + today_columns + green_columns + date_labels, errors

refresh_key = st.button("Refresh 20-day Low Data", type="primary")
if refresh_key:
    fetch_last_20_lows.clear()

with st.spinner("Fetching daily low prices for all 150 stocks..."):
    low_table, date_columns, fetch_errors = fetch_last_20_lows(
        tuple(all_symbols), datetime.now(IST).strftime("%Y%m%d%H%M") if refresh_key else "cached"
    )

if not date_columns:
    st.error("No completed daily market data was returned. Please try refreshing shortly.")
    st.stop()

# One selector controls which Green low is used for every symbol.
green_columns = [f"Green.{number}" for number in range(1, 6)]
distance_source = st.selectbox(
    "Near Distance from",
    options=green_columns,
    index=0,
    key="near_distance_source",
)

st.caption(
    f"Showing {len(date_columns)} latest completed trading sessions · "
    f"Data source: Yahoo Finance · Refresh cache: 15 minutes"
)

for index_name in INDEX_ORDER:
    symbols = stocks[index_name]
    with st.expander(f"{index_name} · {len(symbols)} stocks", expanded=True):
        index_table = low_table[low_table["Symbol"].isin(symbols)].copy()
        if index_table.empty:
            st.warning("No prices were returned for this index.")
            continue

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
        index_table = index_table[["Symbol", "Near Distance"] + [column for column in index_table.columns if column not in ("Symbol", "Near Distance")]]

        numeric_columns = [column for column in index_table.columns if column not in ("Symbol", "Near Distance")]
        green_columns = [f"Green.{number}" for number in range(1, 6)]
        for column in numeric_columns:
            index_table[column] = pd.to_numeric(index_table[column], errors="coerce")

        styled_table = (
            index_table.style
            .map(
                lambda value: "color: #16803c; font-weight: 700;",
                subset=green_columns,
            )
            .set_table_styles([
                {
                    "selector": "th.col_heading.col6, th.col_heading.col7, th.col_heading.col8, th.col_heading.col9, th.col_heading.col10",
                    "props": [
                        ("color", "#16803c !important"),
                        ("font-weight", "700 !important"),
                    ],
                },
                {
                    "selector": "table",
                    "props": [
                        ("border-collapse", "collapse"),
                        ("width", "100%"),
                        ("white-space", "nowrap"),
                    ],
                },
                {
                    "selector": "th, td",
                    "props": [
                        ("padding", "8px 10px"),
                        ("text-align", "right"),
                        ("white-space", "nowrap !important"),
                    ],
                },
                {
                    "selector": "th.col_heading.col2",
                    "props": [
                        ("white-space", "nowrap !important"),
                        ("min-width", "105px"),
                    ],
                },
                {
                    "selector": "th.row_heading, th.col_heading:first-child, td.col0",
                    "props": [("text-align", "left !important")],
                },
            ])
            .format({column: "{:.2f}" for column in numeric_columns}, na_rep="")
            .hide(axis="index")
        )

        # Use Streamlit's interactive dataframe so every column heading can sort.
        # Keep the pandas Styler to preserve green Green.1–Green.5 headings and values.
        st.dataframe(
            styled_table,
            use_container_width=True,
            hide_index=True,
        )

failed_symbols = [symbol for symbol in all_symbols if symbol in fetch_errors]
if failed_symbols:
    with st.expander(f"Data unavailable for {len(failed_symbols)} stock(s)"):
        st.write(", ".join(failed_symbols))
        st.caption("These symbols did not return usable daily low-price data from Yahoo Finance.")
