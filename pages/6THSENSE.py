import streamlit as st

st.set_page_config(page_title="6thSense", page_icon="✨", layout="wide")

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
