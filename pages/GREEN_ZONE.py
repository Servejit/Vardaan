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
    page_title="Green Zone",
    page_icon="🟢",
    layout="wide",
)

# Actions from the two HTML table-cell controls are returned through the
# top-level page URL so Streamlit can update its session state.
_o2l_action = st.query_params.get("green_o2l_cn_action")
if _o2l_action in ("toggle", "on"):
    _current = st.session_state.get("green_o2l_cn_filter_enabled", False)
    st.session_state["green_o2l_cn_filter_enabled"] = (
        (not _current) if _o2l_action == "toggle" else True
    )
    del st.query_params["green_o2l_cn_action"]


ROOT = Path(__file__).resolve().parent.parent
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
st.page_link("pages/RED_ZONE.py", label="GREEN ZONE", icon="🟢")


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
    table = pd.DataFrame(index=symbols, columns=date_labels + ["Previous Close"], dtype="float64")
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
    today_prices = pd.DataFrame(index=symbols, columns=["Live Price", "Open", "High", "Low", "CPrice"], dtype="float64")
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
                    # CPrice is populated only after the regular NSE session closes.
                    if datetime.now(IST).strftime("%H%M") >= "1530":
                        today_prices.loc[symbol, "CPrice"] = bars["Close"].iloc[-1]
                    today_prices.loc[symbol, "Open"] = bars["Open"].dropna().iloc[0] if bars["Open"].notna().any() else None
                    today_prices.loc[symbol, "High"] = bars["High"].max()
                    today_prices.loc[symbol, "Low"] = bars["Low"].min()
                except Exception:
                    continue
    except Exception:
        pass

    # After the NSE close, prefer the completed daily candle. Yahoo's
    # intraday endpoint can stop returning today's bars after its retention
    # window, while the daily endpoint retains the final OHLC and close.
    if datetime.now(IST).strftime("%H%M") >= "1530":
        try:
            completed_today = yf.download(
                tickers=tickers,
                period="5d",
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                actions=False,
                threads=True,
                progress=False,
            )
            if completed_today is not None and not completed_today.empty:
                daily_index = pd.to_datetime(completed_today.index)
                if daily_index.tz is not None:
                    daily_dates = daily_index.tz_convert(IST).date
                else:
                    daily_dates = daily_index.date
                today_rows = completed_today.loc[
                    [value == today_ist for value in daily_dates]
                ]
                for symbol in symbols:
                    ticker = f"{symbol}.NS"
                    try:
                        if isinstance(today_rows.columns, pd.MultiIndex):
                            if ticker in today_rows.columns.get_level_values(0):
                                daily_bars = today_rows[ticker]
                            elif ticker in today_rows.columns.get_level_values(-1):
                                daily_bars = today_rows.xs(ticker, axis=1, level=-1)
                            else:
                                continue
                        else:
                            if len(symbols) != 1:
                                continue
                            daily_bars = today_rows
                        # If Yahoo has not published today's daily candle yet
                        # (or it is a weekend/holiday), retain the latest completed
                        # trading session's final OHLC and close instead of blanks.
                        if daily_bars.empty:
                            if isinstance(downloaded.columns, pd.MultiIndex):
                                if ticker in downloaded.columns.get_level_values(0):
                                    daily_bars = downloaded[ticker].tail(1)
                                elif ticker in downloaded.columns.get_level_values(-1):
                                    daily_bars = downloaded.xs(ticker, axis=1, level=-1).tail(1)
                                else:
                                    continue
                            else:
                                if len(symbols) != 1:
                                    continue
                                daily_bars = downloaded.tail(1)
                        if daily_bars.empty:
                            continue
                        final_bar = daily_bars.iloc[-1]
                        for field in ("Open", "High", "Low", "Close"):
                            value = pd.to_numeric(
                                pd.Series([final_bar.get(field)]), errors="coerce"
                            ).iloc[0]
                            if pd.notna(value):
                                target = "CPrice" if field == "Close" else field
                                today_prices.loc[symbol, target] = float(value)
                        final_close = pd.to_numeric(
                            pd.Series([final_bar.get("Close")]), errors="coerce"
                        ).iloc[0]
                        if pd.notna(final_close):
                            # Use the official final close for all post-market calculations.
                            today_prices.loc[symbol, "CPrice"] = float(final_close)
                            today_prices.loc[symbol, "Live Price"] = float(final_close)
                    except Exception:
                        continue
        except Exception:
            pass

    # Once the market is closed, all calculations use the final close.
    if datetime.now(IST).strftime("%H%M") >= "1530":
        today_prices["Live Price"] = today_prices["CPrice"].combine_first(
            today_prices["Live Price"]
        )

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
    today_columns = ["Live Price", "Open", "High", "Low", "CPrice"]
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

    return table, ["Near Distance"] + today_columns + green_columns + date_labels, errors

refresh_key = st.button("Refresh 20-day Low Data", type="primary")
if refresh_key:
    fetch_last_20_lows.clear()
    st.session_state["green_selector_radio"] = "Green.1"

with st.spinner("Fetching daily low prices for all 150 stocks..."):
    low_table, date_columns, fetch_errors = fetch_last_20_lows(
        tuple(all_symbols), datetime.now(IST).strftime("%Y%m%d%H%M") if refresh_key else "cached"
    )

if not date_columns:
    st.error("No completed daily market data was returned. Please try refreshing shortly.")
    st.stop()

green_columns = [f"Green.{number}" for number in range(1, 6)]
selected_green = st.radio(
    "Green selection",
    green_columns,
    index=0,
    horizontal=True,
    label_visibility="collapsed",
    key="green_selector_radio",
)
distance_source = selected_green


# The controls are rendered inside the first index table's Button column.
o2l_cn_filter_enabled = st.session_state.get("green_o2l_cn_filter_enabled", False)
if o2l_cn_filter_enabled:
    filter_col1, filter_col2 = st.columns(2)
    with filter_col1:
        o2l_labelling = st.selectbox(
            "Labelling",
            ["O2L.Cn", "Today O2L%", "Both"],
            key="green_o2l_cn_labelling",
        )
    with filter_col2:
        o2l_selection_filter = st.selectbox(
            "Selection Filter",
            ["All three indices"] + INDEX_ORDER,
            key="green_o2l_cn_selection_filter",
        )

    combined_o2l_table = low_table.copy()
    combined_o2l_table["Index"] = combined_o2l_table["Symbol"].map({
        symbol: index_name
        for index_name, index_symbols in stocks.items()
        for symbol in index_symbols
    })
    combined_o2l_table["O2L.Cn"] = pd.to_numeric(
        combined_o2l_table["O2L.Cn"], errors="coerce"
    ).fillna(0)
    combined_o2l_table["Today O2L%"] = (
        (pd.to_numeric(combined_o2l_table["Low"], errors="coerce")
         - pd.to_numeric(combined_o2l_table["Open"], errors="coerce"))
        / pd.to_numeric(combined_o2l_table["Open"], errors="coerce").where(
            pd.to_numeric(combined_o2l_table["Open"], errors="coerce") != 0
        )
    ) * 100

    combined_o2l_table = combined_o2l_table[
        (combined_o2l_table["O2L.Cn"] >= 3)
        & (combined_o2l_table["Today O2L%"] < -1.5)
    ].copy()
    if o2l_selection_filter != "All three indices":
        combined_o2l_table = combined_o2l_table[
            combined_o2l_table["Index"] == o2l_selection_filter
        ].copy()

    # Keep the same key market and Green Zone columns as the index tables.
    combined_live = pd.to_numeric(combined_o2l_table["Live Price"], errors="coerce")
    combined_previous = pd.to_numeric(combined_o2l_table["Previous Close"], errors="coerce")
    combined_o2l_table["% Chg"] = (
        (combined_live - combined_previous)
        / combined_previous.where(combined_previous != 0)
    ) * 100
    combined_o2l_table["Near Distance"] = combined_o2l_table.apply(
        lambda row: (
            f"{((float(row['Live Price']) - float(row[distance_source])) / float(row[distance_source]) * 100):.2f}% "
            + ("above" if float(row["Live Price"]) >= float(row[distance_source]) else "below")
        ) if pd.notna(row.get("Live Price")) and pd.notna(row.get(distance_source))
             and float(row[distance_source]) != 0 else "",
        axis=1,
    )
    # Build labels from plain Python values to avoid pandas apply returning
    # a DataFrame when duplicate column labels exist in source data.
    if o2l_labelling == "Both":
        combined_o2l_table["Labelling"] = [
            f"O2L.Cn {int(count)} · O2L% {value:.2f}%"
            for count, value in zip(
                combined_o2l_table["O2L.Cn"].tolist(),
                combined_o2l_table["Today O2L%"].tolist(),
            )
        ]
    elif o2l_labelling == "O2L.Cn":
        combined_o2l_table["Labelling"] = [
            f"O2L.Cn {int(count)}"
            for count in combined_o2l_table["O2L.Cn"].tolist()
        ]
    else:
        combined_o2l_table["Labelling"] = [
            f"O2L% {value:.2f}%"
            for value in combined_o2l_table["Today O2L%"].tolist()
        ]
    # Keep the full Green Zone detail set, including the 20 completed-session
    # low-price columns, in the dedicated O2L.Cn dropdown.
    # Match the leading column sequence of the main Green Zone index tables.
    o2l_display_columns = [
        "Symbol", "L2H%", "H2L%", "O2L%", "O2H%",
        "O2L.Cn", "O2H.Cn", "% Chg", "Top Positions", "Near Distance",
        "Live Price", "Open", "High", "Low", "CPrice",
    ] + [f"Green.{number}" for number in range(1, 6)] + list(date_columns) + [
        "Labelling", "Index", "Today O2L%",
    ]
    o2l_display_columns = list(dict.fromkeys(
        column for column in o2l_display_columns if column in combined_o2l_table.columns
    ))
    with st.expander(
        f"O2L.Cn · {len(combined_o2l_table)} qualifying stocks",
        expanded=True,
    ):
        if combined_o2l_table.empty:
            st.info("No stocks currently meet both O2L.Cn ≥ 3 and today's O2L% < -1.5%.")
        else:
            st.dataframe(
                combined_o2l_table[o2l_display_columns],
                hide_index=True,
                use_container_width=True,
                height=min(560, 42 + 35 * (len(combined_o2l_table) + 1)),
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
            elif str(column_name).startswith("Red."):
                cell.font = Font(name="Arial", size=10, bold=True, color="C0182B")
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
        for row_index, pct_change in pct_changes.items():
            rank = pct_ranks.loc[row_index]
            if pd.notna(pct_change) and pd.notna(rank) and rank <= 5:
                top_position_labels.append(f"T{int(rank)} ({pct_change:.2f}%)")
            else:
                top_position_labels.append("-")
        index_table["Top Positions"] = top_position_labels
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
            ["Symbol", "L2H%", "H2L%", "O2L%", "O2H%", "O2L.Cn", "O2H.Cn", "% Chg", "Top Positions", "Near Distance"]
            + [
                column for column in index_table.columns
                if column not in (
                    "Symbol", "L2H%", "H2L%", "O2L%", "O2H%", "O2L.Cn", "O2H.Cn", "% Chg",
                    "Top Positions", "Near Distance"
                )
            ]
        ]

        # Keep the internal colour flag through rendering, but never display or
        # numerically convert it.
        numeric_columns = [
            column for column in index_table.columns
            if column not in (
                "Symbol", "Top Positions", "Near Distance", "__symbol_colour"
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
        historical_columns = [column for column in date_columns if column not in (["Near Distance", "Live Price", "Open", "High", "Low", "CPrice"] + green_columns)]
        headers = [column for column in index_table.columns if column != "__symbol_colour"]
        last_zone_column = green_columns[-1]
        headers.insert(headers.index(last_zone_column) + 1, "More")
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

        body_rows = []
        for row_number, (_, data_row) in enumerate(index_table.iterrows()):
            cells = []
            for column in headers:
                if column == "More":
                    if index_name == "NIFTY 50" and row_number == 0:
                        is_enabled = st.session_state.get("green_o2l_cn_filter_enabled", False)
                        switch_class = "table-switch is-on" if is_enabled else "table-switch is-off"
                        cells.append(
                            '<td class="more-toggle-cell"><a class="' + switch_class +
                            '" href="?green_o2l_cn_action=toggle" target="_top" role="switch" aria-checked="' +
                            ("true" if is_enabled else "false") +
                            '" title="O2L.Cn filter ' + ("ON" if is_enabled else "OFF") + '">' +
                            'O2L.Cn</a></td>'
                        )
                    else:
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
                if column == "Symbol":
                    symbol_colour = data_row.get("__symbol_colour", "")
                    cell_class = (cell_class + " " + symbol_colour).strip()
                cell_class += " historical-col" if column in historical_columns else ""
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
          tbody td.index-green { color: #16803c !important; font-weight: 800 !important; }
          tbody td.combined-blue { color: #2563eb !important; font-weight: 800 !important; }
          .historical-col { display: none; }
          .more-toggle { color: #2563eb !important; font-weight: 800 !important; cursor: pointer; text-align: center !important; }
          .more-toggle-cell { text-align: center !important; }
          .table-switch { display: inline-block; border: 1px solid #94a3b8; border-radius: 6px; padding: 5px 9px; background: #f1f5f9; color: #334155 !important; font-weight: 700; text-decoration: none !important; cursor: pointer; }
          .table-switch.is-on { border-color: #111827; background: #1f2937; color: #ffffff !important; }
          .table-switch.is-off { border-color: #9ca3af; background: #e5e7eb; color: #374151 !important; }
          .more-button { border: 1px solid #16803c; border-radius: 6px; padding: 4px 9px; background: #e8f5ec; color: #16803c; font-weight: 700; cursor: pointer; }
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
            window.toggleHistoricalColumns = function (button) {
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
            file_name="green_" + index_name.lower().replace(" ", "_") + ".xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="download_green_" + index_name.lower().replace(" ", "_"),
            use_container_width=True,
        )

failed_symbols = [symbol for symbol in all_symbols if symbol in fetch_errors]
if failed_symbols:
    with st.expander(f"Data unavailable for {len(failed_symbols)} stock(s)"):
        st.write(", ".join(failed_symbols))
        st.caption("These symbols did not return usable daily low-price data from Yahoo Finance.")
