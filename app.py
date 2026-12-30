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


pages = []
if bool(st.session_state.is_admin):
    pages.append(st.Page("pages/MASTER_EXCEL.py", title="MASTER EXCEL", icon="📘", default=True))
pages.extend([
    st.Page("pages/GREEN_ZONE.py", title="GREEN ZONE", icon="🟢", default=not bool(st.session_state.is_admin)),
    st.Page("pages/RED_ZONE.py", title="RED ZONE", icon="🔴"),
])
selected_page = st.navigation(pages, position="hidden")
selected_page.run()
