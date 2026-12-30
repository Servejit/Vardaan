import streamlit as st
from supabase import create_client

st.set_page_config(page_title="Master Excel", page_icon="📘", layout="wide")

st.markdown("""<style>

.stApp {background:linear-gradient(145deg,#f7fafc 0%,#ffffff 55%,#f2f6fb 100%);}
.master-hero {padding:18px 20px;margin:8px 0 16px;border-radius:17px;color:#173B50;border:1px solid #B9DDED;background:linear-gradient(112deg,#EAF7FF 0%,#DDF2FC 48%,#F7FCFF 100%);}
.master-title {font-size:25px;font-weight:900;color:#123B5D;}
</style>""", unsafe_allow_html=True)

if not st.session_state.get("user"):
    st.error("Please log in to Vardaan first.")
    st.stop()
if not bool(st.session_state.get("is_admin")):
    st.error("Master Excel is available only to administrators.")
    st.stop()

st.markdown('<div class="master-hero"><div class="master-title">MASTER EXCEL</div>Workbook upload workspace</div>', unsafe_allow_html=True)

SUPABASE_URL = str(st.secrets.get("SUPABASE_URL", "") or "").strip()
SERVICE_KEY = str(st.secrets.get("SUPABASE_SERVICE_KEY", "") or "").strip()
if not SUPABASE_URL or not SERVICE_KEY:
    st.error("Supabase service configuration is missing.")
    st.stop()
admin = create_client(SUPABASE_URL, SERVICE_KEY)

st.subheader("Upload Master Excel")
st.caption("The selected workbook replaces the current master workbook in the Supabase excel-files bucket.")
workbook = st.file_uploader("Select the latest Master Excel workbook", type=["xlsx", "xlsm", "xls"], key="master_excel_upload")
if workbook is not None:
    st.write(f"**Selected:** {workbook.name} · {workbook.size:,} bytes")
    if st.button("Upload / Replace Master Excel", type="primary", use_container_width=True):
        try:
            admin.storage.from_("excel-files").upload(
                "master_excel.xlsx",
                workbook.getvalue(),
                {"content-type": workbook.type or "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "upsert": "true"},
            )
            st.success("Master Excel uploaded to the excel-files bucket as master_excel.xlsx.")
        except Exception as exc:
            st.error("Upload failed. Check that the excel-files bucket exists and the service-role key has storage permissions.")
            st.caption(str(exc))
else:
    st.info("Choose the latest workbook, then press Upload / Replace Master Excel.")
