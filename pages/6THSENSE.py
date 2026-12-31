import base64
import json

import requests
import streamlit as st

st.set_page_config(page_title="6thSense", page_icon="✨", layout="wide")

REPOSITORY = "Servejit/Vardaan"
BRANCH = "main"
DATA_PATH = "data/manual_symbols.json"
API_URL = f"https://api.github.com/repos/{REPOSITORY}/contents/{DATA_PATH}"


st.markdown(
    """
    <style>
    [data-testid="stMainBlockContainer"] {
        max-width: 1500px;
        padding-top: 3rem;
    }
    [data-testid="stPageLink"] a {
        font-size: 2.1rem !important;
        font-weight: 850 !important;
        letter-spacing: .02em !important;
        color: #6b4ca5 !important;
        text-decoration: none !important;
        padding: 0 !important;
        border: 0 !important;
        background: transparent !important;
    }
    [data-testid="stPageLink"] a:hover {
        color: #4c347d !important;
        text-decoration: underline !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Return to the first dashboard; 6thSense is the last page in the cycle.
st.page_link("pages/INDEX_TOPPERS.py", label="6thSense", icon="✨")
st.subheader("Manual Symbols")

github_token = str(st.secrets.get("GITHUB_TOKEN", "") or "").strip()


def github_headers():
    return {
        "Authorization": f"Bearer {github_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def load_symbols():
    response = requests.get(
        API_URL,
        headers=github_headers(),
        params={"ref": BRANCH},
        timeout=20,
    )
    if response.status_code == 404:
        return [], None
    response.raise_for_status()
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


def save_symbols(symbols, current_sha):
    encoded = base64.b64encode(
        json.dumps(symbols, indent=2).encode("utf-8")
    ).decode("ascii")
    payload = {
        "message": "Update 6thSense manual symbols",
        "content": encoded,
        "branch": BRANCH,
    }
    if current_sha:
        payload["sha"] = current_sha
    response = requests.put(
        API_URL,
        headers=github_headers(),
        json=payload,
        timeout=20,
    )
    response.raise_for_status()


if not github_token:
    st.error(
        "Persistent symbol storage needs a GitHub token. "
        "Add GITHUB_TOKEN to the Streamlit app secrets. "
        "The token must have Contents: Read and write permission "
        "for this repository."
    )
    st.stop()

try:
    symbols, file_sha = load_symbols()
except Exception as exc:
    st.error(f"Could not load saved symbols from GitHub: {exc}")
    st.stop()

with st.form("add_manual_symbol_form", clear_on_submit=True):
    new_symbol = st.text_input(
        "Enter symbol",
        placeholder="Example: RELIANCE",
        help="Enter one NSE symbol at a time, without the .NS suffix.",
    )
    add_clicked = st.form_submit_button("Add Symbol", use_container_width=True)

if add_clicked:
    symbol = new_symbol.strip().upper()
    if not symbol:
        st.warning("Enter a symbol first.")
    elif any(ch.isspace() for ch in symbol):
        st.warning("Enter only one symbol at a time.")
    elif symbol in symbols:
        st.info(f"{symbol} is already in the saved list.")
    else:
        updated = symbols + [symbol]
        try:
            save_symbols(updated, file_sha)
            st.success(f"{symbol} added and saved.")
            st.rerun()
        except Exception as exc:
            st.error(f"Could not save {symbol}: {exc}")

st.markdown("**Saved Symbols**")
if not symbols:
    st.caption("No manual symbols added yet.")
else:
    for index, symbol in enumerate(symbols):
        symbol_col, remove_col = st.columns([5, 1])
        with symbol_col:
            st.write(f"**{symbol}**")
        with remove_col:
            if st.button("Remove", key=f"remove_manual_symbol_{index}"):
                updated = [item for item in symbols if item != symbol]
                try:
                    save_symbols(updated, file_sha)
                    st.success(f"{symbol} removed.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not remove {symbol}: {exc}")
