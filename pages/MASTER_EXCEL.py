import streamlit as st
from supabase import create_client

st.set_page_config(page_title="Master Excel", page_icon="📘", layout="wide")

st.markdown("""<style>
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stSidebarCollapseButton"] {display:none!important;}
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

st.markdown('<div class="master-hero"><div class="master-title">MASTER EXCEL</div>Admin workspace · Workbook upload and account administration</div>', unsafe_allow_html=True)

SUPABASE_URL = str(st.secrets.get("SUPABASE_URL", "") or "").strip()
SERVICE_KEY = str(st.secrets.get("SUPABASE_SERVICE_KEY", "") or "").strip()
if not SUPABASE_URL or not SERVICE_KEY:
    st.error("Supabase service configuration is missing.")
    st.stop()
admin = create_client(SUPABASE_URL, SERVICE_KEY)

upload_tab, users_tab = st.tabs(["Upload Master Excel", "User Management"])
with upload_tab:
    st.subheader("Upload Master Excel")
    st.caption("The selected workbook replaces the current master workbook in the Supabase excel-files bucket.")
    workbook = st.file_uploader("Select the latest Master Excel workbook", type=["xlsx", "xlsm", "xls"] , key="master_excel_upload")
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
        st.info("Choose the latest workbook once, then press Upload / Replace Master Excel.")

with users_tab:
        # ------------------------------------------------------------
    # ADMIN-ONLY USER MANAGEMENT
    # ------------------------------------------------------------
    if bool(st.session_state.is_admin):
        st.markdown(
            """
            <style>
            .userx-hero {
                padding:18px 20px; margin:8px 0 16px; border-radius:17px;
                color:#173B50; border:1px solid #B9DDED;
                background:linear-gradient(112deg,#EAF7FF 0%,#DDF2FC 48%,#F7FCFF 100%);
                box-shadow:0 7px 20px rgba(23,101,139,.08);
            }
            .userx-kicker {font-size:10px;letter-spacing:1.8px;font-weight:850;color:#168FC0;text-transform:uppercase;}
            .userx-title {font-size:24px;font-weight:900;line-height:1.2;margin:5px 0;color:#123B5D;}
            .userx-note {font-size:12px;color:#557084;line-height:1.5;}
            .userx-stat {
                padding:13px 14px;border-radius:14px;border:1px solid #C6E2F1;
                background:linear-gradient(135deg,#FFFFFF 0%,#EAF7FF 100%);
            }
            .userx-stat-label {font-size:10px;letter-spacing:1px;text-transform:uppercase;font-weight:800;color:#557084;}
            .userx-stat-value {font-size:25px;font-weight:900;color:#155E91;line-height:1.2;margin-top:4px;}
            .userx-section {
                padding:10px 13px;margin:10px 0 12px;border-radius:12px;
                background:linear-gradient(100deg,#E7F6FF,#DCEFFD 55%,#F0FAFF);
                border:1px solid #C6E2F1;color:#173B50;font-weight:850;
            }
            div[data-testid="stExpander"] {
                border:1px solid #C6E2F1 !important;border-radius:13px !important;
                background:linear-gradient(135deg,#FFFFFF 0%,#F4FBFF 100%) !important;
            }
            div[data-testid="stExpander"] summary {color:#173B50 !important;font-weight:750 !important;}
            div[data-testid="stForm"] {
                border:1px solid #C6E2F1 !important;border-radius:14px !important;
                padding:14px !important;background:#F7FCFF !important;
            }
            div[data-testid="stButton"] button,
            div[data-testid="stFormSubmitButton"] button {
                border:1px solid #A9D7EA !important;border-radius:10px !important;
                color:#155E91 !important;font-weight:800 !important;
                background:linear-gradient(135deg,#FFFFFF 0%,#DDF2FC 100%) !important;
                box-shadow:0 3px 10px rgba(23,101,139,.08) !important;
            }
            div[data-testid="stButton"] button:hover,
            div[data-testid="stFormSubmitButton"] button:hover {
                border-color:#168FC0 !important;background:linear-gradient(110deg,#DDF2FC,#FFFFFF) !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        st.markdown(
            """
            <div class="userx-hero">
              <div class="userx-kicker">6THSENSE • ADMINISTRATION</div>
              <div class="userx-title">User Management</div>
              <div class="userx-note">Create and manage accounts, roles, passwords and access status. Available only to administrators.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        try:
            user_rows = (
                admin.table("profiles").select("*").order("email").execute().data or []
            )
            total_users = len(user_rows)
            active_users = sum(1 for row in user_rows if bool(row.get("is_active", True)))
            admin_users = sum(
                1 for row in user_rows
                if str(row.get("role", "user")).lower() == "admin"
            )

            metric_cols = st.columns(3)
            for metric_col, (metric_label, metric_value) in zip(
                metric_cols,
                [
                    ("TOTAL USERS", total_users),
                    ("ACTIVE USERS", active_users),
                    ("ADMIN ACCOUNTS", admin_users),
                ],
            ):
                with metric_col:
                    st.markdown(
                        '<div class="userx-stat"><div class="userx-stat-label">'
                        + metric_label
                        + '</div><div class="userx-stat-value">'
                        + str(metric_value)
                        + "</div></div>",
                        unsafe_allow_html=True,
                    )

            manage_tab, add_tab = st.tabs(["Manage Users", "＋ Add User"])

            with manage_tab:
                st.markdown(
                    '<div class="userx-section">ACCOUNT DIRECTORY</div>',
                    unsafe_allow_html=True,
                )
                filter_cols = st.columns([2, 1])
                search_email = filter_cols[0].text_input(
                    "Search by email",
                    placeholder="Type an email address…",
                    key="vardaan_user_search",
                ).strip().lower()
                status_filter = filter_cols[1].selectbox(
                    "Show",
                    ["All users", "Active", "Disabled", "Admins", "Users"],
                    key="vardaan_user_status_filter",
                )

                visible_users = []
                for row in user_rows:
                    row_email = str(row.get("email", "") or "")
                    row_role = str(row.get("role", "user") or "user").lower()
                    row_active = bool(row.get("is_active", True))
                    if search_email and search_email not in row_email.lower():
                        continue
                    if status_filter == "Active" and not row_active:
                        continue
                    if status_filter == "Disabled" and row_active:
                        continue
                    if status_filter == "Admins" and row_role != "admin":
                        continue
                    if status_filter == "Users" and row_role != "user":
                        continue
                    visible_users.append(row)

                st.caption(f"Showing {len(visible_users)} of {total_users} accounts")
                if not visible_users:
                    st.info("No accounts match this search or filter.")
                else:
                    for row in visible_users:
                        uid = str(row["id"])
                        current_email = str(row.get("email", "") or "")
                        current_role = str(row.get("role", "user") or "user").lower()
                        current_active = bool(row.get("is_active", True))
                        is_self = uid == str(st.session_state.user.id)
                        role_label = "Admin" if current_role == "admin" else "User"
                        status_label = "Active" if current_active else "Disabled"

                        with st.expander(
                            f"{'🩵' if current_active else '⚪'}  {current_email or 'Email unavailable'}  ·  {role_label}  ·  {status_label}"
                        ):
                            st.write(f"**Current account:** {current_email or 'Unavailable'}")
                            if is_self:
                                st.info(
                                    "This is your signed-in administrator account. "
                                    "Its role, status, email and password cannot be changed here."
                                )

                            with st.form(f"vardaan_edit_user_form_{uid}"):
                                edited_email = st.text_input(
                                    "Email / User ID",
                                    value=current_email,
                                    disabled=is_self,
                                ).strip().lower()
                                edited_role = st.selectbox(
                                    "User role",
                                    ["user", "admin"],
                                    index=0 if current_role != "admin" else 1,
                                    format_func=lambda value: "User" if value == "user" else "Admin",
                                    disabled=is_self,
                                )
                                edited_active = st.checkbox(
                                    "Account active",
                                    value=current_active,
                                    disabled=is_self,
                                )
                                new_password = st.text_input(
                                    "New password (leave blank to keep current password)",
                                    type="password",
                                    disabled=is_self,
                                )
                                save_user = st.form_submit_button(
                                    "Save user changes",
                                    use_container_width=True,
                                    disabled=is_self,
                                )

                            if save_user:
                                if not edited_email or "@" not in edited_email:
                                    st.error("Enter a valid email address.")
                                elif new_password and len(new_password) < 6:
                                    st.error("Password must be at least 6 characters.")
                                else:
                                    auth_changes = {}
                                    if edited_email != current_email.lower():
                                        auth_changes["email"] = edited_email
                                    if new_password:
                                        auth_changes["password"] = new_password

                                    try:
                                        if auth_changes:
                                            admin.auth.admin.update_user_by_id(
                                                uid, auth_changes
                                            )
                                        admin.table("profiles").update(
                                            {
                                                "email": edited_email,
                                                "role": edited_role,
                                                "is_active": edited_active,
                                            }
                                        ).eq("id", uid).execute()
                                        st.success(f"Updated account {edited_email}.")
                                        st.rerun()
                                    except Exception:
                                        st.error(
                                            "Could not update this account. Check the email, "
                                            "password and Supabase permissions, then try again."
                                        )

                            if is_self:
                                st.caption("Your own administrator account is protected from deletion.")
                            else:
                                confirm_delete = st.checkbox(
                                    "I confirm permanent deletion of this account",
                                    key=f"vardaan_confirm_delete_{uid}",
                                )
                                if st.button(
                                    "Delete user",
                                    key=f"vardaan_delete_user_{uid}",
                                    use_container_width=True,
                                    disabled=not confirm_delete,
                                ):
                                    try:
                                        admin.auth.admin.delete_user(uid)
                                        admin.table("profiles").delete().eq("id", uid).execute()
                                        st.success(f"Deleted {current_email}.")
                                        st.rerun()
                                    except Exception:
                                        st.error(
                                            "Could not fully delete this account. "
                                            "The account was not reported as successfully deleted."
                                        )

            with add_tab:
                st.markdown(
                    '<div class="userx-section">CREATE A NEW ACCOUNT</div>',
                    unsafe_allow_html=True,
                )
                st.caption(
                    "New accounts are active immediately. Choose whether the account is a User or Admin."
                )
                with st.form("vardaan_add_user_form", clear_on_submit=True):
                    new_email = st.text_input(
                        "User email", placeholder="name@example.com"
                    ).strip().lower()
                    new_password = st.text_input(
                        "Temporary password", type="password"
                    )
                    new_role = st.selectbox(
                        "Access role",
                        ["user", "admin"],
                        format_func=lambda value: "User" if value == "user" else "Admin",
                    )
                    create_submitted = st.form_submit_button(
                        "Create user account", use_container_width=True
                    )

                if create_submitted:
                    if not new_email or "@" not in new_email:
                        st.error("Enter a valid email address.")
                    elif len(new_password) < 6:
                        st.error("Temporary password must be at least 6 characters.")
                    else:
                        created_uid = None
                        try:
                            created_user = admin.auth.admin.create_user(
                                {
                                    "email": new_email,
                                    "password": new_password,
                                    "email_confirm": True,
                                }
                            )
                            created_uid = created_user.user.id
                            admin.table("profiles").insert(
                                {
                                    "id": created_uid,
                                    "email": new_email,
                                    "role": new_role,
                                    "is_active": True,
                                }
                            ).execute()
                            st.success(f"Created account for {new_email}.")
                            st.rerun()
                        except Exception:
                            if created_uid:
                                try:
                                    admin.auth.admin.delete_user(created_uid)
                                except Exception:
                                    pass
                            st.error(
                                "Could not create the account. Check whether the email "
                                "already exists and verify Supabase permissions."
                            )
        except Exception:
            st.error(
                "User management could not load. Check the profiles table and "
                "the Supabase service-role configuration."
            )

