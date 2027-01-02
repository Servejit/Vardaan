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

st.markdown('<div class="master-hero"><div class="master-title">MASTER EXCEL</div>Download the current master workbook or upload its replacement</div>', unsafe_allow_html=True)

SUPABASE_URL = str(st.secrets.get("SUPABASE_URL", "") or "").strip()
SERVICE_KEY = str(st.secrets.get("SUPABASE_SERVICE_KEY", "") or "").strip()
if not SUPABASE_URL or not SERVICE_KEY:
    st.error("Supabase storage configuration is missing.")
    st.stop()

storage_client = create_client(SUPABASE_URL, SERVICE_KEY)

st.subheader("Download Master Excel")
try:
    master_file = storage_client.storage.from_("excel-files").download("master_excel.xlsx")
    st.download_button(
        "Download Master Excel",
        data=master_file,
        file_name="master_excel.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        use_container_width=True,
        key="download_master_excel",
    )
except Exception:
    st.warning("The Master Excel file is not available yet. Ask an administrator to upload it.")

if bool(st.session_state.get("is_admin")):
    st.divider()
    st.subheader("Upload / Replace Master Excel")
    st.caption("The uploaded workbook is saved in Supabase Storage and remains available until the next replacement upload.")
    workbook = st.file_uploader("Select the latest Master Excel workbook", type=["xlsx", "xlsm", "xls"], key="master_excel_upload")
    if workbook is not None:
        st.write(f"**Selected:** {workbook.name} · {workbook.size:,} bytes")
        if st.button("Upload / Replace Master Excel", type="primary", use_container_width=True):
            try:
                # Keep one stable object path so the workbook survives app restarts
                # and every later visit. A replacement upload overwrites this object.
                file_bytes = workbook.getvalue()
                bucket = storage_client.storage.from_("excel-files")
                bucket.upload(
                    "master_excel.xlsx",
                    file_bytes,
                    {
                        "content-type": workbook.type or "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        "upsert": "true",
                    },
                )

                # Read the object back before reporting success, confirming that
                # Supabase Storage now contains the newly uploaded workbook.
                saved_bytes = bucket.download("master_excel.xlsx")
                if len(saved_bytes) != len(file_bytes):
                    raise RuntimeError(
                        f"Upload verification failed: saved {len(saved_bytes):,} bytes "
                        f"but expected {len(file_bytes):,} bytes."
                    )

                st.success(
                    "Master Excel saved in Supabase Storage and verified. "
                    "It will remain available until the next replacement upload."
                )
                st.rerun()
            except Exception as exc:
                st.error(
                    "Master Excel upload or verification failed. The previous saved file "
                    "has not been confirmed as replaced. Check the excel-files bucket "
                    "and the Supabase service-role key permissions."
                )
                st.caption(str(exc))
