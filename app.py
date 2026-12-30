import time
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st
from streamlit_autorefresh import st_autorefresh
from supabase import create_client, ClientOptions

st.set_page_config(
    page_title="6thSense-Vardaan",
    page_icon="🔐",
    layout="wide",
)

# ------------------------------------------------------------
# SUPABASE AUTHENTICATION
# Keep the existing Vardaan Supabase project and profiles table.
# Required Streamlit secrets:
# SUPABASE_URL, SUPABASE_KEY, SUPABASE_SERVICE_KEY
# ------------------------------------------------------------
SUPABASE_URL = str(st.secrets.get("SUPABASE_URL", "") or "").strip()
SUPABASE_KEY = str(st.secrets.get("SUPABASE_KEY", "") or "").strip()
SERVICE_KEY = str(st.secrets.get("SUPABASE_SERVICE_KEY", "") or "").strip()

if not SUPABASE_URL or not SUPABASE_KEY or not SERVICE_KEY:
    st.title("6thSense-Vardaan")
    st.error(
        "Supabase configuration is missing. Add SUPABASE_URL, "
        "SUPABASE_KEY and SUPABASE_SERVICE_KEY in the app secrets."
    )
    st.stop()

# The service-role client is server-side only. Each browser session gets
# its own authentication client to avoid sharing user tokens.
admin = create_client(SUPABASE_URL, SERVICE_KEY)

if "_vardaan_auth_client" not in st.session_state:
    st.session_state["_vardaan_auth_client"] = create_client(
        SUPABASE_URL,
        SUPABASE_KEY,
        options=ClientOptions(flow_type="pkce"),
    )
sb = st.session_state["_vardaan_auth_client"]

for key, default in (
    ("user", None),
    ("profile", None),
    ("is_admin", False),
    ("recovery", False),
    ("session_login_started_at", None),
    ("session_expired_notice", False),
):
    if key not in st.session_state:
        st.session_state[key] = default


def get_profile(user_id):
    result = (
        admin.table("profiles")
        .select("*")
        .eq("id", user_id)
        .execute()
    )
    return result.data[0] if result.data else None


def logout():
    try:
        sb.auth.sign_out()
    except Exception:
        pass

    st.session_state.user = None
    st.session_state.profile = None
    st.session_state.is_admin = False
    st.session_state.recovery = False
    st.session_state.session_login_started_at = None
    st.rerun()


def expire_login_session():
    try:
        sb.auth.sign_out()
    except Exception:
        pass

    st.session_state.user = None
    st.session_state.profile = None
    st.session_state.is_admin = False
    st.session_state.session_login_started_at = None
    st.session_state.session_expired_notice = True


# ------------------------------------------------------------
# PASSWORD RECOVERY
# ------------------------------------------------------------
if "code" in st.query_params:
    try:
        sb.auth.exchange_code_for_session(
            {"auth_code": st.query_params["code"]}
        )
        st.session_state.recovery = True
        st.query_params.clear()
        st.rerun()
    except Exception:
        st.error("Password recovery could not be verified. Please try again.")
        st.stop()

if st.session_state.recovery:
    st.title("6thSense-Vardaan")
    st.subheader("Reset Password")

    with st.form("password_reset_form"):
        new_password = st.text_input("New Password", type="password")
        confirm_password = st.text_input("Confirm Password", type="password")
        submitted = st.form_submit_button(
            "Update Password", use_container_width=True
        )

    if submitted:
        if len(new_password) < 6:
            st.error("Password must be at least 6 characters.")
        elif new_password != confirm_password:
            st.error("Passwords do not match.")
        else:
            try:
                sb.auth.update_user({"password": new_password})
                st.success("Password updated successfully. Please log in again.")
                try:
                    sb.auth.sign_out()
                except Exception:
                    pass
                st.session_state.user = None
                st.session_state.profile = None
                st.session_state.is_admin = False
                st.session_state.recovery = False
                st.session_state.session_login_started_at = None
                st.rerun()
            except Exception:
                st.error("Could not update the password. Please try again.")
    st.stop()


# ------------------------------------------------------------
# ONE-HOUR LOGIN SESSION
# ------------------------------------------------------------
started_at = st.session_state.session_login_started_at
if (
    st.session_state.user is not None
    and started_at is not None
    and time.time() - started_at >= 3600
):
    expire_login_session()


# ------------------------------------------------------------
# LOGIN SCREEN
# Preserve the original time-based Vardaan login colour themes.
# Royal Burgundy is active from 3:00 PM to 9:00 AM IST.
# ------------------------------------------------------------
if st.session_state.user is None:
    st_autorefresh(interval=30_000, key="vardaan_login_theme_refresh")

    clock = datetime.now(ZoneInfo("Asia/Kolkata"))
    minute = clock.hour * 60 + clock.minute

    if minute >= 15 * 60 or minute < 9 * 60:
        theme = {
            "name": "Royal Burgundy",
            "page_a": "#1B0B16", "page_b": "#3A1428",
            "deep": "#260F1D", "primary": "#8F1D4E",
            "accent": "#D7A0B5", "highlight": "#F0B7C9",
            "heading": "#FFF0F5", "card": "#321526",
            "border": "#75405A", "focus": "#C94F7C",
            "shadow": "143, 29, 78",
        }
    elif minute <= 11 * 60:
        theme = {
            "name": "Emerald Sunrise",
            "page_a": "#ECFDF5", "page_b": "#F7FEE7",
            "deep": "#064E3B", "primary": "#10B981",
            "accent": "#A3E635", "highlight": "#FACC15",
            "heading": "#064E3B", "card": "#F4FFF8",
            "border": "#86D6AE", "focus": "#10B981",
            "shadow": "16, 110, 75",
        }
    elif minute <= 13 * 60:
        theme = {
            "name": "Ocean Spectrum",
            "page_a": "#E0F2FE", "page_b": "#ECFEFF",
            "deep": "#082F49", "primary": "#0284C7",
            "accent": "#22D3EE", "highlight": "#818CF8",
            "heading": "#082F49", "card": "#F2FBFF",
            "border": "#7DD3FC", "focus": "#0284C7",
            "shadow": "2, 132, 199",
        }
    elif minute <= 15 * 60 + 30:
        theme = {
            "name": "Royal Fusion",
            "page_a": "#F3E8FF", "page_b": "#FCE7F3",
            "deep": "#3B0764", "primary": "#9333EA",
            "accent": "#EC4899", "highlight": "#F59E0B",
            "heading": "#581C87", "card": "#FFF7FD",
            "border": "#D8B4FE", "focus": "#9333EA",
            "shadow": "147, 51, 234",
        }
    else:
        theme = {
            "name": "Sunset Luxe",
            "page_a": "#FFF7ED", "page_b": "#FCE7F3",
            "deep": "#7C2D12", "primary": "#EA580C",
            "accent": "#DC4568", "highlight": "#D6B36A",
            "heading": "#7C2D12", "card": "#FFFAF5",
            "border": "#FDBA74", "focus": "#EA580C",
            "shadow": "234, 88, 12",
        }

    st.markdown(
        f"""
        <style>
        [data-testid="stAppViewContainer"] {{
            background:
                radial-gradient(ellipse at 8% 8%, {theme["accent"]}30, transparent 36%),
                radial-gradient(ellipse at 92% 18%, {theme["highlight"]}35, transparent 34%),
                linear-gradient(145deg, {theme["page_a"]} 0%, #FFFFFF 48%, {theme["page_b"]} 100%);
        }}
        [data-testid="stMainBlockContainer"] {{
            max-width: 680px;
            padding-top: 4.5rem;
        }}
        [data-testid="stMainBlockContainer"] h1 {{
            text-align: center;
            font-weight: 900;
            letter-spacing: -0.045em;
            color: {theme["deep"]};
        }}
        [data-testid="stMainBlockContainer"] h2 {{
            color: {theme["heading"]};
            text-align: center;
            font-weight: 800;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stForm"] {{
            background: linear-gradient(145deg, rgba(255,255,255,.99), {theme["card"]} 58%, {theme["page_b"]} 100%);
            border: 1px solid {theme["border"]};
            border-radius: 20px;
            padding: 1.35rem;
            box-shadow: 0 14px 38px rgba({theme["shadow"]},.12);
        }}
        [data-testid="stMainBlockContainer"] input {{
            border-radius: 11px;
            border-color: {theme["border"]};
            background: #ffffff;
        }}
        [data-testid="stMainBlockContainer"] input:focus {{
            border-color: {theme["focus"]};
            box-shadow: 0 0 0 1px {theme["focus"]};
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stFormSubmitButton"] button,
        [data-testid="stMainBlockContainer"] [data-testid="stButton"] button {{
            color: #ffffff;
            font-weight: 800;
            border: 0;
            border-radius: 12px;
            background: linear-gradient(105deg, {theme["deep"]} 0%, {theme["primary"]} 42%, {theme["accent"]} 76%, {theme["highlight"]} 100%);
            box-shadow: 0 5px 14px rgba({theme["shadow"]},.22);
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.title("6thSense-Vardaan")
    st.subheader("Login")

    if st.session_state.pop("session_expired_notice", False):
        st.info("Your 1-hour login session has expired. Please log in again.")

    with st.form("login_form"):
        email = st.text_input("Email / User ID")
        password = st.text_input("Password", type="password")
        login_submitted = st.form_submit_button(
            "Login", use_container_width=True
        )

    if login_submitted:
        if not email.strip() or not password:
            st.error("Enter your Email / User ID and password.")
        else:
            try:
                result = sb.auth.sign_in_with_password(
                    {"email": email.strip(), "password": password}
                )
                authenticated_user = result.user
                profile = get_profile(authenticated_user.id)

                if not profile:
                    try:
                        sb.auth.sign_out()
                    except Exception:
                        pass
                    st.error("Profile not found. Contact the administrator.")
                elif not bool(profile.get("is_active", False)):
                    try:
                        sb.auth.sign_out()
                    except Exception:
                        pass
                    st.error("Your account is inactive. Contact the administrator.")
                else:
                    st.session_state.user = authenticated_user
                    st.session_state.profile = profile
                    st.session_state.is_admin = (
                        str(profile.get("role", "")).strip().lower() == "admin"
                    )
                    st.session_state.session_login_started_at = time.time()
                    st.session_state.session_expired_notice = False
                    st.rerun()
            except Exception:
                st.error("Invalid email or password.")

    st.divider()
    st.subheader("Forgot Password")

    with st.form("forgot_password_form"):
        reset_email = st.text_input("Email for password reset")
        reset_submitted = st.form_submit_button(
            "Send Reset Link", use_container_width=True
        )

    if reset_submitted:
        if not reset_email.strip():
            st.error("Enter the email address registered to your account.")
        else:
            try:
                host = st.context.headers.get("host", "")
                redirect_url = "https://" + host if host else None
                options = {"redirect_to": redirect_url} if redirect_url else {}
                sb.auth.reset_password_for_email(reset_email.strip(), options)
                st.success(
                    "If the account exists, a password reset link has been sent."
                )
            except Exception:
                st.error(
                    "Could not send the reset link. Please try again or contact the administrator."
                )

    st.stop()


# ------------------------------------------------------------
# AUTHENTICATED DASHBOARD
# The login gate runs before page navigation. Green/Red Zone pages
# are not available until a valid, active Vardaan account signs in.
# ------------------------------------------------------------
profile = st.session_state.profile or {}
if st.session_state.session_login_started_at is None:
    st.session_state.session_login_started_at = time.time()

# Keep dashboard navigation hidden; page switching is handled in the
# dashboard pages themselves.
st.markdown(
    """
    <style>
    [data-testid="stSidebar"],
    [data-testid="stSidebarCollapsedControl"],
    [data-testid="stSidebarCollapseButton"] {
        display: none !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

logout_col, account_col = st.columns([1, 5])
with logout_col:
    if st.button("Logout", key="vardaan_logout"):
        logout()
with account_col:
    st.caption(
        "Signed in · "
        + str(profile.get("role", "user")).capitalize()
    )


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


pages = [
    st.Page("pages/GREEN_ZONE.py", title="GREEN ZONE", icon="🟢", default=True),
    st.Page("pages/RED_ZONE.py", title="RED ZONE", icon="🔴"),
]
selected_page = st.navigation(pages, position="hidden")
selected_page.run()
