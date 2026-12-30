import streamlit as st

pages = [
    st.Page("pages/GREEN_ZONE.py", title="GREEN ZONE", icon="🟢", default=True),
    st.Page("pages/RED_ZONE.py", title="RED ZONE", icon="🔴"),
    st.Page("pages/OPTION_DATA.py", title="OPTION DATA", icon="📊"),
]

selected_page = st.navigation(pages, position="hidden")
selected_page.run()
