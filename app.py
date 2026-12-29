import time
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st
from supabase import create_client, ClientOptions

st.set_page_config(page_title="6thSense Login", page_icon="🔐", layout="centered")

# ------------------------------------------------------------
# SUPABASE CONFIGURATION
# Required Streamlit secrets:
# SUPABASE_URL, SUPABASE_KEY, SUPABASE_SERVICE_KEY
# ------------------------------------------------------------
SUPABASE_URL = str(st.secrets.get("SUPABASE_URL", "") or "").strip()
SUPABASE_KEY = str(st.secrets.get("SUPABASE_KEY", "") or "").strip()
SERVICE_KEY = str(st.secrets.get("SUPABASE_SERVICE_KEY", "") or "").strip()

st.markdown("""
<style>
[data-testid="stAppViewContainer"] {
  background:
    radial-gradient(ellipse at 8% 8%, #8FAF7230, transparent 36%),
    radial-gradient(ellipse at 92% 18%, #B7D7A835, transparent 34%),
    linear-gradient(145deg, #FBFDF7 0%, #FFFFFF 48%, #F4F8EF 100%);
}
[data-testid="stMainBlockContainer"] { max-width: 680px; padding-top: 3.5rem; }
h1 { text-align:center; font-weight:900; color:#365B3B; }
h2 { text-align:center; color:#365B3B; }
[data-testid="stForm"] {
  background:linear-gradient(145deg,#FFFFFF,#F4F8EF);
  border:1px solid #C8DDB5; border-radius:20px;
  padding:1.35rem; box-shadow:0 14px 38px rgba(101,139,78,.12);
}
input { border-radius:11px !important; border-color:#C8DDB5 !important; }
[data-testid="stFormSubmitButton"] button,[data-testid="stButton"] button {
  color:#fff; font-weight:800; border:0; border-radius:12px;
  background:linear-gradient(105deg,#365B3B,#658B4E,#8FAF72);
}
</style>
""", unsafe_allow_html=True)

if not SUPABASE_URL or not SUPABASE_KEY or not SERVICE_KEY:
    st.title("6thSense Login")
    st.error("Supabase configuration is missing. Add SUPABASE_URL, SUPABASE_KEY and SUPABASE_SERVICE_KEY in the app secrets.")
    st.stop()

# Keep the privileged client server-side. Auth client is isolated per browser session.
admin = create_client(SUPABASE_URL, SERVICE_KEY)
if "_auth_client" not in st.session_state:
    st.session_state["_auth_client"] = create_client(
        SUPABASE_URL, SUPABASE_KEY, options=ClientOptions(flow_type="pkce")
    )
sb = st.session_state["_auth_client"]

for key, default in (
    ("user", None), ("profile", None), ("recovery", False),
    ("login_started_at", None), ("session_expired_notice", False),
):
    if key not in st.session_state:
        st.session_state[key] = default

def get_profile(user_id):
    result = admin.table("profiles").select("*").eq("id", user_id).execute()
    return result.data[0] if result.data else None

def logout():
    try:
        sb.auth.sign_out()
    except Exception:
        pass
    st.session_state.user = None
    st.session_state.profile = None
    st.session_state.recovery = False
    st.session_state.login_started_at = None
    st.rerun()

# Handle Supabase PKCE recovery callback.
if "code" in st.query_params:
    try:
        sb.auth.exchange_code_for_session({"auth_code": st.query_params["code"]})
        st.session_state.recovery = True
        st.query_params.clear()
        st.rerun()
    except Exception as exc:
        st.error(f"Password recovery could not be verified: {exc}")
        st.stop()

# Password reset screen.
if st.session_state.recovery:
    st.title("6thSense Login")
    st.subheader("Reset Password")
    with st.form("password_reset_form"):
        new_password = st.text_input("New password", type="password")
        confirm_password = st.text_input("Confirm password", type="password")
        submitted = st.form_submit_button("Update Password", use_container_width=True)
    if submitted:
        if len(new_password) < 6:
            st.error("Password must be at least 6 characters.")
        elif new_password != confirm_password:
            st.error("Passwords do not match.")
        else:
            try:
                sb.auth.update_user({"password": new_password})
                st.success("Password updated. Please log in again.")
                try:
                    sb.auth.sign_out()
                except Exception:
                    pass
                st.session_state.user = None
                st.session_state.profile = None
                st.session_state.recovery = False
                st.session_state.login_started_at = None
                st.rerun()
            except Exception as exc:
                st.error(f"Could not update password: {exc}")
    st.stop()

# Enforce the existing one-hour session limit.
started = st.session_state.login_started_at
if st.session_state.user is not None and started is not None and time.time() - started >= 3600:
    try:
        sb.auth.sign_out()
    except Exception:
        pass
    st.session_state.user = None
    st.session_state.profile = None
    st.session_state.login_started_at = None
    st.session_state.session_expired_notice = True

st.title("6thSense Login")

if st.session_state.user is None:
    st.subheader("Login")
    if st.session_state.pop("session_expired_notice", False):
        st.info("Your one-hour login session has expired. Please log in again.")

    with st.form("login_form"):
        email = st.text_input("Email / User ID")
        password = st.text_input("Password", type="password")
        login_submitted = st.form_submit_button("Login", use_container_width=True)

    if login_submitted:
        if not email.strip() or not password:
            st.error("Enter your Email / User ID and password.")
        else:
            try:
                result = sb.auth.sign_in_with_password({
                    "email": email.strip(), "password": password
                })
                authenticated_user = result.user
                profile = get_profile(authenticated_user.id)
                if not profile:
                    try:
                        sb.auth.sign_out()
                    except Exception:
                        pass
                    st.error("Your user profile was not found. Contact the administrator.")
                elif not bool(profile.get("is_active", False)):
                    try:
                        sb.auth.sign_out()
                    except Exception:
                        pass
                    st.error("This account is inactive. Contact the administrator.")
                else:
                    st.session_state.user = authenticated_user
                    st.session_state.profile = profile
                    st.session_state.login_started_at = time.time()
                    st.rerun()
            except Exception:
                st.error("Invalid email or password.")

    st.divider()
    st.subheader("Forgot Password")
    with st.form("forgot_password_form"):
        reset_email = st.text_input("Email for password reset")
        reset_submitted = st.form_submit_button("Send Reset Link", use_container_width=True)
    if reset_submitted:
        if not reset_email.strip():
            st.error("Enter the email address registered to your account.")
        else:
            try:
                host = st.context.headers.get("host", "")
                redirect_url = "https://" + host if host else None
                options = {"redirect_to": redirect_url} if redirect_url else {}
                sb.auth.reset_password_for_email(reset_email.strip(), options)
                st.success("If the account exists, a password reset link has been sent.")
            except Exception:
                st.error("Could not send the reset link. Please try again or contact the administrator.")
else:
    profile = st.session_state.profile or {}
    st.success("Login successful.")
    st.write("**Account:** " + str(getattr(st.session_state.user, "email", "") or profile.get("email", "")))
    st.write("**Access role:** " + str(profile.get("role", "user")).capitalize())
    st.caption("This app currently contains login and account access only. No dashboards or trading features are loaded.")
    if st.button("Logout", use_container_width=True):
        logout()
