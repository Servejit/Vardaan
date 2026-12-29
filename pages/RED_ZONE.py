import csv
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import html as html_lib
import pandas as pd
import streamlit as st
import yfinance as yf

from zone_export import fetch_export_extreme_table, create_zone_workbook, install_zone_long_press

st.set_page_config(page_title="Red Zone", page_icon="🔴", layout="wide")

ROOT = Path(__file__).resolve().parent.parent
STOCKLIST_FILE = ROOT / "stocklist.csv"
INDEX_ORDER = ["NIFTY 50", "NIFTY NEXT 50", "NIFTY MIDCAP 50"]
IST = ZoneInfo("Asia/Kolkata")

st.markdown(
    """
    <style>
    .stApp {
        background: linear-gradient(145deg, #fff8f8 0%, #ffffff 55%, #fff2f2 100%);
    }
    [data-testid="stMainBlockContainer"] {
        max-width: 1500px;
        padding-top: 3rem;
    }
    [data-testid="stPageLink"] a {
        font-size: 2.1rem !important;
        font-weight: 850 !important;
        letter-spacing: .02em !important;
        color: #a51d2d !important;
        text-decoration: none !important;
        padding: 0 !important;
        border: 0 !important;
        background: transparent !important;
    }
    [data-testid="stPageLink"] a:hover {
        color: #801625 !important;
        text-decoration: underline !important;
    }
    .main-title {
        font-size: 2.1rem;
        font-weight: 850;
        letter-spacing: .02em;
        color: #a51d2d;
        margin-bottom: .1rem;
    }
    .sub-title {
        color: #80666a;
        font-size: .94rem;
        margin-bottom: 1.2rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.page_link("pages/GREEN_ZONE.py", label="RED ZONE", icon="🔴")

if not STOCKLIST_FILE.exists():
    st.error("stocklist.csv was not found. Keep it in the repository root folder.")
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
def fetch_last_20_highs(symbols, refresh_key):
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

    today_ist = datetime.now(IST).date()
    downloaded = downloaded[
        [pd.Timestamp(value).date() < today_ist for value in downloaded.index]
    ]
    if downloaded.empty:
        return pd.DataFrame(), [], {
            symbol: "No completed daily data" for symbol in symbols
        }

    session_dates = list(downloaded.index[-20:])
    date_labels = [pd.Timestamp(value).strftime("%d %b") for value in session_dates]
    table = pd.DataFrame(
        index=symbols, columns=date_labels + ["Previous Close"], dtype="float64"
    )
    errors = {}

    for symbol in symbols:
        ticker = f"{symbol}.NS"
        try:
            if isinstance(downloaded.columns, pd.MultiIndex):
                if ticker in downloaded.columns.get_level_values(0):
                    stock_data = downloaded[ticker]
                elif ticker in downloaded.columns.get_level_values(-1):
                    stock_data = downloaded.xs(ticker, axis=1, level=-1)
                else:
                    errors[symbol] = "No data returned"
                    continue
            else:
                stock_data = downloaded

            if "High" not in stock_data.columns:
                errors[symbol] = "High column unavailable"
                continue

            high_series = pd.to_numeric(
                stock_data["High"], errors="coerce"
            ).dropna()
            high_series.index = pd.to_datetime(high_series.index)
            aligned = high_series.reindex(pd.to_datetime(session_dates))
            table.loc[symbol, date_labels] = aligned.to_numpy()

            close_series = pd.to_numeric(
                stock_data["Close"], errors="coerce"
            ).dropna()
            if not close_series.empty:
                table.loc[symbol, "Previous Close"] = float(close_series.iloc[-1])
            if high_series.empty:
                errors[symbol] = "No high-price data"
        except Exception as exc:
            errors[symbol] = str(exc)[:120]

    today_prices = pd.DataFrame(
        index=symbols, columns=["Live Price", "Open", "High", "Low"], dtype="float64"
    )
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
            intraday = intraday.loc[
                [value == today_ist for value in intraday_dates]
            ]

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
                            bars[field] = pd.to_numeric(
                                bars[field], errors="coerce"
                            )
                    bars = bars.dropna(subset=["Close"])
                    if bars.empty:
                        continue

                    today_prices.loc[symbol, "Live Price"] = bars["Close"].iloc[-1]
                    today_prices.loc[symbol, "Open"] = (
                        bars["Open"].dropna().iloc[0]
                        if bars["Open"].notna().any() else None
                    )
                    today_prices.loc[symbol, "High"] = bars["High"].max()
                    today_prices.loc[symbol, "Low"] = bars["Low"].min()
                except Exception:
                    continue
    except Exception:
        pass

    table = table.rename_axis("Symbol").reset_index()
    today_prices = today_prices.rename_axis("Symbol").reset_index()
    table = table.merge(today_prices, on="Symbol", how="left")

    red_rows = []
    for _, row in table.iterrows():
        highest_five = sorted(
            pd.to_numeric(row[date_labels], errors="coerce").dropna().tolist(),
            reverse=True,
        )[:5]
        red_rows.append(highest_five + [None] * (5 - len(highest_five)))

    red_columns = [f"Red.{number}" for number in range(1, 6)]
    red_table = pd.DataFrame(red_rows, columns=red_columns)
    today_columns = ["Live Price", "Open", "High", "Low"]
    table = pd.concat(
        [
            table[["Symbol"] + today_columns],
            red_table,
            table[date_labels],
            table[["Previous Close"]],
        ],
        axis=1,
    )
    return table, date_labels, errors


refresh_key = st.button("Refresh 20-day High Data", type="primary")
if refresh_key:
    fetch_last_20_highs.clear()

with st.spinner("Fetching daily high prices for all 150 stocks..."):
    high_table, date_columns, fetch_errors = fetch_last_20_highs(
        tuple(all_symbols),
        datetime.now(IST).strftime("%Y%m%d%H%M") if refresh_key else "cached",
    )

if not date_columns:
    st.error("No completed daily market data was returned. Please try refreshing shortly.")
    st.stop()

with st.spinner("Preparing all six Excel sheets..."):
    low_export_table, low_export_dates = fetch_export_extreme_table(tuple(all_symbols), "low")
if not low_export_table.empty and low_export_dates:
    zone_workbook = create_zone_workbook(
        low_export_table, low_export_dates, high_table, date_columns,
        stocks, INDEX_ORDER, "Green.1", "Red.1"
    )
    install_zone_long_press(zone_workbook, "RED ZONE")
else:
    st.warning("The six-sheet download is temporarily unavailable because Green Zone data could not be fetched.")

# Calculate the three signal metrics once across the full stock universe.
all_live_prices = pd.to_numeric(high_table["Live Price"], errors="coerce")
all_previous_closes = pd.to_numeric(high_table["Previous Close"], errors="coerce")
all_day_highs = pd.to_numeric(high_table["High"], errors="coerce")
all_day_lows = pd.to_numeric(high_table["Low"], errors="coerce")
high_table["% Chg"] = (
    (all_live_prices - all_previous_closes)
    / all_previous_closes.where(all_previous_closes != 0)
) * 100
high_table["H2L%"] = (
    (all_live_prices - all_day_highs)
    / all_day_highs.where(all_day_highs != 0)
) * 100
high_table["L2H%"] = (
    (all_live_prices - all_day_lows)
    / all_day_lows.where(all_day_lows != 0)
) * 100
combined_averages = high_table[["% Chg", "H2L%", "L2H%"]].mean()

red_columns = [f"Red.{number}" for number in range(1, 6)]
distance_source = st.radio(
    "Near Distance from",
    options=red_columns,
    index=0,
    key="near_distance_source_red",
    horizontal=True,
)


for index_name in INDEX_ORDER:
    symbols = stocks[index_name]
    with st.expander(f"{index_name} · {len(symbols)} stocks", expanded=True):
        index_table = high_table[high_table["Symbol"].isin(symbols)].copy()

        if index_table.empty:
            st.warning("No prices were returned for this index.")
            continue

        live_prices = pd.to_numeric(index_table["Live Price"], errors="coerce")
        previous_closes = pd.to_numeric(
            index_table["Previous Close"], errors="coerce"
        )
        pct_changes = (
            (live_prices - previous_closes)
            / previous_closes.where(previous_closes != 0)
        ) * 100
        bottom_ranks = pct_changes.rank(method="min", ascending=True)

        bottom_labels = []
        for row_index, pct_change in pct_changes.items():
            rank = bottom_ranks.loc[row_index]
            if pd.notna(pct_change) and pd.notna(rank) and rank <= 5:
                bottom_labels.append(f"B{int(rank)} ({pct_change:.2f}%)")
            else:
                bottom_labels.append("-")
        index_table["Bottom Positions"] = bottom_labels

        selected_high = pd.to_numeric(index_table[distance_source], errors="coerce")
        distance_values = (
            (live_prices - selected_high)
            / selected_high.where(selected_high != 0)
        ) * 100

        def format_distance(value):
            if pd.isna(value):
                return ""
            if value > 0:
                return f"{value:.2f}% above"
            if value < 0:
                return f"{abs(value):.2f}% below"
            return "0.00%"

        index_table["Near Distance"] = distance_values.apply(format_distance)
        index_table["H2L%"] = pd.to_numeric(index_table["H2L%"], errors="coerce")
        index_table["L2H%"] = pd.to_numeric(index_table["L2H%"], errors="coerce")
        index_table["% Chg"] = pct_changes

        # Index-specific qualification uses that index's own averages.
        index_averages = index_table[["% Chg", "H2L%", "L2H%"]].mean()
        index_qualifies = (
            (index_table["% Chg"] > index_averages["% Chg"])
            & (index_table["H2L%"] < index_averages["H2L%"])
            & (index_table["L2H%"] < index_averages["L2H%"])
        )
        combined_qualifies = (
            (index_table["% Chg"] > combined_averages["% Chg"])
            & (index_table["H2L%"] < combined_averages["H2L%"])
            & (index_table["L2H%"] < combined_averages["L2H%"])
        )
        index_table["__symbol_colour"] = ""
        index_table.loc[index_qualifies, "__symbol_colour"] = "index-red"
        # Combined qualification takes priority when both conditions match.
        index_table.loc[combined_qualifies, "__symbol_colour"] = "combined-orange"

        index_table = index_table.drop(
            columns=["Previous Close"], errors="ignore"
        )
        index_table = index_table[
            ["Symbol", "H2L%", "L2H%", "% Chg", "Bottom Positions", "Near Distance"]
            + [
                column for column in index_table.columns
                if column not in (
                    "Symbol", "H2L%", "L2H%", "% Chg",
                    "Bottom Positions", "Near Distance"
                )
            ]
        ]

        numeric_columns = [
            column for column in index_table.columns
            if column not in ("Symbol", "Bottom Positions", "Near Distance", "__symbol_colour")
        ]
        red_columns = [f"Red.{number}" for number in range(1, 6)]
        for column in numeric_columns:
            index_table[column] = pd.to_numeric(
                index_table[column], errors="coerce"
            )

        # Keep the colour flag for rendering, but hide it from the table.
        headers = [
            column for column in index_table.columns
            if column != "__symbol_colour"
        ]
        header_html = "".join(
            '<th class="selected-red" data-col="' + str(i) + '">'
            + html_lib.escape(str(column))
            + ' <span class="sort-mark"></span></th>'
            if column == distance_source
            else '<th data-col="' + str(i) + '">'
            + html_lib.escape(str(column))
            + ' <span class="sort-mark"></span></th>'
            for i, column in enumerate(headers)
        )

        body_rows = []
        for _, data_row in index_table.iterrows():
            cells = []
            for column in headers:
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
                        sort_value = str(abs(float(display_value.split("%", 1)[0])))
                    except (TypeError, ValueError):
                        sort_value = ""
                elif column == "Bottom Positions":
                    display_value = str(value)
                    try:
                        sort_value = str(
                            float(display_value.split("(", 1)[1].split("%", 1)[0])
                        )
                    except (IndexError, TypeError, ValueError):
                        sort_value = ""
                else:
                    number = float(value)
                    display_value = f"{number:.2f}"
                    sort_value = str(number)

                cell_class = "red-value" if column in red_columns else ""
                if column == "Symbol":
                    cell_class = (cell_class + " " + data_row.get("__symbol_colour", "")).strip()
                cells.append(
                    '<td class="' + cell_class + '" data-sort="'
                    + html_lib.escape(sort_value, quote=True) + '">'
                    + html_lib.escape(display_value) + "</td>"
                )
            body_rows.append("<tr>" + "".join(cells) + "</tr>")

        table_html = """
        <style>
          * { box-sizing: border-box; }
          .table-wrap { width: 100%; overflow: auto; max-height: 560px; border: 1px solid #f0dadd; border-radius: 8px; background: white; }
          table { border-collapse: separate; border-spacing: 0; width: max-content; min-width: 100%; font-family: Arial, sans-serif; font-size: 13px; white-space: nowrap; }
          thead th { position: sticky; top: 0; z-index: 2; background: #fff1f2; color: #44252a; font-weight: 700; padding: 9px 10px; border-bottom: 1px solid #edc8cd; text-align: right; cursor: pointer; user-select: none; }
          thead th:first-child, tbody td:first-child { text-align: left; position: sticky; left: 0; }
          thead th:first-child { z-index: 4; }
          tbody td { padding: 8px 10px; border-bottom: 1px solid #f6e9eb; text-align: right; color: #3e3032; background: white; }
          tbody td:first-child { z-index: 1; font-weight: 600; }
          tbody tr:hover td { background: #fff8f8; }
          thead th.selected-red { color: #c0182b !important; font-weight: 800 !important; background: #ffe5e8; }
          tbody td.red-value { color: #c0182b !important; font-weight: 800 !important; }
          tbody td.index-red { color: #dc2626 !important; font-weight: 800 !important; }
          tbody td.combined-orange { color: #f97316 !important; font-weight: 800 !important; }
          .sort-mark { color: #8b6268; font-size: 10px; }
        </style>
        <div class="table-wrap">
          <table id="red-index-table">
            <thead><tr>__HEADERS__</tr></thead>
            <tbody>__ROWS__</tbody>
          </table>
        </div>
        <script>
          (function () {
            const table = document.getElementById("red-index-table");
            const headers = table.querySelectorAll("thead th");
            const tbody = table.querySelector("tbody");
            let activeColumn = -1;
            let ascending = true;
            headers.forEach((header) => {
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
                  if (av === "" && bv !== "") return 1;
                  if (av !== "" && bv === "") return -1;
                  if (av === "" && bv === "") return 0;
                  const comparison = Number.isFinite(an) && Number.isFinite(bn)
                    ? an - bn
                    : av.localeCompare(bv, undefined, {numeric: true});
                  return (ascending ? 1 : -1) * comparison;
                });
                rows.forEach((row) => tbody.appendChild(row));
                headers.forEach((item) => item.querySelector(".sort-mark").textContent = "");
                header.querySelector(".sort-mark").textContent = ascending ? "▲" : "▼";
              });
            });
          })();
        </script>
        """.replace("__HEADERS__", header_html).replace(
            "__ROWS__", "".join(body_rows)
        )
        st.components.v1.html(table_html, height=580, scrolling=True)

failed_symbols = [symbol for symbol in all_symbols if symbol in fetch_errors]
if failed_symbols:
    with st.expander(f"Data unavailable for {len(failed_symbols)} stock(s)"):
        st.write(", ".join(failed_symbols))
        st.caption(
            "These symbols did not return usable daily high-price data from Yahoo Finance."
        )
