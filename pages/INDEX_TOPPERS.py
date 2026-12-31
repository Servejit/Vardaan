import streamlit as st

st.set_page_config(
    page_title="Index Toppers",
    page_icon="📊",
    layout="wide",
)

# Keep the same clean, full-width dashboard presentation as the zone pages.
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
        font-size: 1.35rem !important;
        font-weight: 800 !important;
        letter-spacing: .01em !important;
        text-decoration: none !important;
        padding: 0 !important;
        border: 0 !important;
        background: transparent !important;
    }
    [data-testid="stPageLink"] a:hover {
        text-decoration: underline !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

nav_cols = st.columns(3)
with nav_cols[0]:
    st.page_link("pages/INDEX_TOPPERS.py", label="INDEX TOPPERS", icon="📊")
with nav_cols[1]:
    st.page_link("pages/GREEN_ZONE.py", label="GREEN ZONE", icon="🟢")
with nav_cols[2]:
    st.page_link("pages/RED_ZONE.py", label="RED ZONE", icon="🔴")

st.title("INDEX TOPPERS")
st.caption("Signal cards will be added to this dashboard later.")
