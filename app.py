import csv
from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="Index Toppers",
    page_icon="📊",
    layout="wide",
)

ROOT = Path(__file__).resolve().parent
STOCKLIST_FILE = ROOT / "stocklist.csv"
INDEX_ORDER = ["NIFTY 50", "NIFTY NEXT 50", "NIFTY MIDCAP 50"]

st.markdown(
    """
    <style>
    .stApp {
        background: linear-gradient(145deg, #f7fafc 0%, #ffffff 55%, #f2f6fb 100%);
    }
    [data-testid="stMainBlockContainer"] {
        max-width: 1180px;
        padding-top: 2rem;
    }
    .main-title {
        font-size: 2.15rem;
        font-weight: 850;
        letter-spacing: .02em;
        color: #17365d;
        margin-bottom: .15rem;
    }
    .sub-title {
        color: #66788a;
        font-size: .96rem;
        margin-bottom: 1.4rem;
    }
    .symbol {
        background: #ffffff;
        border: 1px solid #dce5ef;
        border-radius: 9px;
        padding: 9px 11px;
        margin: 4px 0;
        text-align: center;
        font-weight: 650;
        color: #243b53;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown('<div class="main-title">INDEX TOPPERS</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-title">Index-wise stock lists</div>',
    unsafe_allow_html=True,
)

if not STOCKLIST_FILE.exists():
    st.error("stocklist.csv was not found. Keep it in the same folder as app.py.")
    st.stop()

stocks = {name: [] for name in INDEX_ORDER}
try:
    with STOCKLIST_FILE.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        required = {"Index", "Symbol"}
        if not required.issubset(set(reader.fieldnames or [])):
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

for index_name in INDEX_ORDER:
    symbols = stocks[index_name]
    with st.expander(f"{index_name}  ·  {len(symbols)} stocks", expanded=False):
        if not symbols:
            st.info("No stocks are listed for this index.")
            continue

        columns = st.columns(5)
        for position, symbol in enumerate(symbols):
            with columns[position % 5]:
                st.markdown(
                    f'<div class="symbol">{symbol}</div>',
                    unsafe_allow_html=True,
                )
