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
        "Persistent symbol storage needs a GitHub token. Add GITHUB_TOKEN "
        "to the Streamlit app secrets with Contents: Read and write "
        "permission for this repository."
    )
    st.stop()

try:
    symbols, file_sha = load_symbols()
except Exception as exc:
    st.error(f"Could not load saved symbols from GitHub: {exc}")
    st.stop()

st.markdown("**Add symbols**")
st.caption("Enter one symbol per line. You can paste a whole list at once.")
with st.form("add_manual_symbols_form", clear_on_submit=True):
    symbols_text = st.text_area(
        "Symbols",
        placeholder="ADANIENSOL\nASIANPAINT\nAUROPHARMA",
        height=180,
        label_visibility="collapsed",
    )
    add_clicked = st.form_submit_button(
        "Add Symbols", use_container_width=True
    )

if add_clicked:
    incoming = []
    for line in symbols_text.replace(",", "\n").splitlines():
        symbol = line.strip().upper()
        if symbol and symbol not in incoming:
            incoming.append(symbol)

    if not incoming:
        st.warning("Enter at least one symbol.")
    else:
        added = [symbol for symbol in incoming if symbol not in symbols]
        if not added:
            st.info("All entered symbols are already saved.")
        else:
            try:
                save_symbols(symbols + added, file_sha)
                st.success(f"Added {len(added)} symbol(s): {', '.join(added)}")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not save symbols: {exc}")

st.divider()
st.markdown(f"**Saved Symbols ({len(symbols)})**")

if not symbols:
    st.caption("No manual symbols added yet.")
else:
    selected_to_delete = st.multiselect(
        "Select symbols to delete",
        options=symbols,
        key="manual_symbols_to_delete",
    )
    delete_col, all_col = st.columns(2)

    with delete_col:
        delete_selected = st.button(
            "Delete Selected",
            use_container_width=True,
            disabled=not selected_to_delete,
        )
    with all_col:
        delete_all = st.button(
            "Delete All",
            use_container_width=True,
        )

    if delete_selected:
        updated = [s for s in symbols if s not in selected_to_delete]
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
                    st.success("All manual symbols deleted.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not delete all symbols: {exc}")
        with cancel_col:
            if st.button("Cancel", use_container_width=True):
                st.session_state["confirm_delete_all_manual_symbols"] = False
                st.rerun()

    st.write(" · ".join(symbols))
