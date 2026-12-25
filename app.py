import io
import re
import copy
import json
import time
import base64
import html
import requests
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from openpyxl import load_workbook
from supabase import create_client, ClientOptions


# ============================================================
# SHARED AUTOMATIC SIGNAL HISTORY (BUY + SELL, 10 TARGET HITS)
# ============================================================

SIGNAL_HISTORY_TABLE = "signal_history"
SIGNAL_HISTORY_RPC = "advance_signal_history"


def _signal_history_now():
    return datetime.now(ZoneInfo("Asia/Kolkata"))


def _signal_history_client():
    url = str(st.secrets.get("SUPABASE_URL", "") or "").strip()
    key = str(st.secrets.get("SUPABASE_SERVICE_KEY", "") or st.secrets.get("SERVICE_KEY", "") or "").strip()
    if not url or not key:
        raise RuntimeError("Shared Supabase URL or service key is missing.")
    from supabase import create_client
    return create_client(url, key)


def _advance_shared_signal(symbol, side, live_price, entry_price, target_price):
    now = _signal_history_now()
    result = _signal_history_client().rpc(
        SIGNAL_HISTORY_RPC,
        {
            "p_symbol": str(symbol).strip().upper(),
            "p_side": str(side).strip().upper(),
            "p_live_price": float(live_price),
            "p_entry_price": float(entry_price),
            "p_target_price": float(target_price),
            "p_now": now.isoformat(),
        },
    ).execute()
    data = result.data
    if isinstance(data, list):
        data = data[0] if data else {}
    return data if isinstance(data, dict) else {}


def _advance_shared_signal_if_needed(symbol, side, live_price, entry_price, target_price):
    """Call the history RPC once for a new signal, then again only when its active target is reached."""
    today = _signal_history_now().date().isoformat()
    symbol_key = str(symbol).strip().upper()
    cache_key = today + ":" + symbol_key
    cache = st.session_state.setdefault("_signal_history_rpc_cache", {})
    previous = cache.get(cache_key)

    if previous:
        trade = previous.get("trade") or {}
        previous_action = str(previous.get("action", "")).upper()
        if previous_action == "LIMIT_REACHED":
            return previous
        if trade and str(trade.get("status", "")).upper() == "RUNNING":
            active_side = str(trade.get("side", "")).upper()
            active_target = pd.to_numeric(trade.get("target_price"), errors="coerce")
            current_live = pd.to_numeric(live_price, errors="coerce")
            target_reached = (
                pd.notna(active_target) and pd.notna(current_live)
                and (
                    current_live >= active_target if active_side == "BUY"
                    else current_live <= active_target if active_side == "SELL"
                    else False
                )
            )
            if not target_reached:
                return previous

    result = _advance_shared_signal(
        symbol_key, side, live_price, entry_price, target_price
    )
    cache[cache_key] = result
    # A real RPC may have started/advanced history; let the sidebar reload once.
    st.session_state.pop("_signal_history_sidebar_cache", None)
    return result


def _get_signal_history_sidebar_rows():
    """Cache today's sidebar rows per browser session; global refresh cache clears won't flush this."""
    today = _signal_history_now().date().isoformat()
    now = time.monotonic()
    cached = st.session_state.get("_signal_history_sidebar_cache")
    if (
        isinstance(cached, dict)
        and cached.get("trade_date") == today
        and now - float(cached.get("fetched_at", 0)) < 30
    ):
        return cached.get("rows") or []
    rows = (
        _signal_history_client().table(SIGNAL_HISTORY_TABLE)
        .select("symbol,side,status,signal_at,target_hit_at")
        .eq("trade_date", today).order("signal_at").execute().data or []
    )
    st.session_state["_signal_history_sidebar_cache"] = {
        "trade_date": today,
        "fetched_at": now,
        "rows": rows,
    }
    return rows


def render_signal_history_sidebar():
    try:
        rows = _get_signal_history_sidebar_rows()
    except Exception:
        st.caption("Signal history will appear after the shared Supabase table is installed.")
        return
    if not rows:
        return
    st.markdown("""
    <style>
    @keyframes signalHistoryCardShimmer {
        0% { background-position:0 0, 200% 50%; }
        100% { background-position:0 0, -100% 50%; }
    }
    @keyframes signalHistoryFlowerGlow {
        0%,100% { filter:brightness(1) drop-shadow(0 0 1px rgba(255,255,255,.25)); }
        50% { filter:brightness(1.65) drop-shadow(0 0 4px rgba(255,255,255,.95)); }
    }
    </style>
    """, unsafe_allow_html=True)
    grouped = {}
    for item in rows:
        symbol = str(item.get("symbol", "")).strip().upper()
        if symbol:
            grouped.setdefault(symbol, []).append(item)
    st.markdown(
        '<div style="font-size:10px;font-weight:900;letter-spacing:1.2px;'
        'color:#71849a;margin:8px 0 5px;">SIGNAL HISTORY · TODAY</div>',
        unsafe_allow_html=True,
    )
    for symbol, items in grouped.items():
        # Use the exact shared TR.Star alphabet palette for every sidebar stock.
        first_letter = str(symbol or "").strip()[:1].upper()
        base = _TRSTAR_ALPHABET_COLORS.get(first_letter, "#485765")
        # Reuse the exact shared main-dashboard card styling; only compact its layout.
        shared_card_style = _stock_day_card_style(symbol)
        hit_count = sum(str(item.get("status", "")).upper() == "HIT" for item in items)
        active = next((item for item in reversed(items)
                       if str(item.get("status", "")).upper() == "RUNNING"), None)
        locked = hit_count >= 10
        if locked:
            badge = '<span style="color:#9B1C31;background:#F9DCE1;">LIMIT REACHED</span>'
        elif active and str(active.get("side", "")).upper() == "BUY":
            badge = ('<span style="display:inline-block;padding:3px 7px;border-radius:999px;'
                     'font-size:9px;font-weight:950;letter-spacing:.45px;'
                     'color:#176B2C;background:#DDF2DF;border:1px solid #A9D8B0;">'
                     'BUY</span>')
        elif active:
            badge = ('<span style="display:inline-block;padding:3px 7px;border-radius:999px;'
                     'font-size:9px;font-weight:950;letter-spacing:.45px;'
                     'color:#A61B29;background:#F8D7DA;border:1px solid #E8AEB6;">'
                     'SELL</span>')
        else:
            badge = ""
        flower_id = "signalHistoryFlower_" + re.sub(r"[^A-Za-z0-9_]", "_", symbol)
        parts = [
            '<div class="index-topper-card" style="' + shared_card_style
            + 'margin:0 0 7px;padding:6px 7px;border-radius:9px;'
            + 'min-height:0;border:1px solid transparent !important;'
            + 'background:linear-gradient(135deg,var(--trstar-card-light) 0%,var(--trstar-card-lighter) 52%,var(--trstar-card-soft) 100%) padding-box,'
            + 'linear-gradient(110deg,var(--trstar-base) 0%,#FFFFFF 38%,var(--trstar-base) 58%,var(--trstar-base) 100%) border-box !important;'
            + 'background-size:100% 100%,300% 300%;background-position:0 0,200% 50%;'
            + 'animation:signalHistoryCardShimmer 5.8s linear infinite;'
            + 'box-shadow:0 0 0 1px rgba(255,255,255,.65) inset,0 0 10px color-mix(in srgb,var(--trstar-base) 35%,transparent);">',
            '<div style="display:flex;align-items:center;justify-content:space-between;gap:4px;">',
            '<div style="display:flex;align-items:center;gap:5px;min-width:0;">',
            '<svg viewBox="0 0 120 72" width="25" height="17" aria-hidden="true" style="animation:signalHistoryFlowerGlow 2.2s ease-in-out infinite;">'
            '<defs><linearGradient id="' + flower_id + '" x1="-100%" y1="0%" x2="0%" y2="0%">'
            '<stop offset="0%" stop-color="' + base + '"/><stop offset="45%" stop-color="' + base + '"/>'
            '<stop offset="50%" stop-color="#FFFFFF"/><stop offset="55%" stop-color="' + base + '"/>'
            '<stop offset="100%" stop-color="' + base + '"/>'
            '<animate attributeName="x1" values="-100%;100%;-100%" dur="4.2s" repeatCount="indefinite"/>'
            '<animate attributeName="x2" values="0%;200%;0%" dur="4.2s" repeatCount="indefinite"/>'
            '</linearGradient></defs><g fill="none" stroke="url(#' + flower_id + ')" stroke-width="5" stroke-linecap="round">'
            '<path d="M60 58 C43 43 43 24 60 8 C77 24 77 43 60 58Z"/>'
            '<path d="M55 58 C34 51 22 35 27 20 C43 26 54 40 55 58Z"/>'
            '<path d="M65 58 C86 51 98 35 93 20 C77 26 66 40 65 58Z"/>'
            '<path d="M49 59 C30 60 16 52 10 40 C28 38 43 45 49 59Z"/>'
            '<path d="M71 59 C90 60 104 52 110 40 C92 38 77 45 71 59Z"/>'
            '</g></svg><span style="font-size:12px;font-weight:900;color:' + base
            + ';white-space:nowrap;">' + html.escape(symbol) + '</span></div>' + badge + '</div>',
        ]
        for side in ("BUY", "SELL"):
            side_rows = [item for item in items if str(item.get("side", "")).upper() == side]
            if not side_rows:
                continue
            side_color = "#176B2C" if side == "BUY" else "#A61B29"
            parts.append('<div style="font-size:9px;font-weight:900;color:' + side_color
                         + ';margin:3px 0 1px;">' + side + ' SIGNALS</div>')
            for item in side_rows:
                try:
                    gen_time = datetime.fromisoformat(str(item.get("signal_at")).replace("Z", "+00:00")).astimezone(
                        ZoneInfo("Asia/Kolkata")
                    ).strftime("%H:%M")
                except Exception:
                    gen_time = "--:--"
                if str(item.get("status", "")).upper() == "HIT" and item.get("target_hit_at"):
                    try:
                        hit_time = datetime.fromisoformat(str(item["target_hit_at"]).replace("Z", "+00:00")).astimezone(
                            ZoneInfo("Asia/Kolkata")
                        ).strftime("%H:%M")
                    except Exception:
                        hit_time = "--:--"
                    right, right_color = "Target Hit " + hit_time, "#176B2C"
                else:
                    right, right_color = "Target Running", "#365B8C"
                parts.append(
                    '<div style="display:flex;justify-content:space-between;gap:3px;'
                    'font-size:9px;line-height:1.45;color:#34465A;white-space:nowrap;">'
                    '<span>Signal Time ' + gen_time + '</span><span style="color:' + right_color
                    + ';font-weight:800;">' + right + '</span></div>'
                )
        parts.append('<div style="border-top:1px solid ' + base
                     + ';margin-top:4px;padding-top:3px;font-size:10px;font-weight:950;color:'
                     + base + ';">' + str(hit_count) + ' TARGETS HIT</div>')
        if locked:
            parts.append('<div style="font-size:9px;font-weight:800;color:#A61B29;">'
                         'No more signals for this stock today.</div>')
        parts.append('</div>')
        st.markdown("".join(parts), unsafe_allow_html=True)


# ============================================================
# CONFIG
# ============================================================

SUPABASE_URL = st.secrets["SUPABASE_URL"]
SUPABASE_KEY = st.secrets["SUPABASE_KEY"]
SERVICE_KEY = st.secrets["SUPABASE_SERVICE_KEY"]

BUCKET = "excel-files"
MASTER_FILE = "master.xlsx"
EXCEL_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "spreadsheetml.sheet"
)

# Authentication clients must be isolated per Streamlit browser session.
# A module-global Supabase Auth client can share/overwrite tokens when users
# log in concurrently on the same Streamlit worker.

# SERVICE client is used for admin/profile/storage operations.
admin = create_client(
    SUPABASE_URL,
    SERVICE_KEY
)

# ============================================================
# SESSION
# ============================================================

if "user" not in st.session_state:
    st.session_state.user = None

# Reset once per Streamlit rerun so the message is shown at most once per dashboard load.
st.session_state["_master_file_unavailable_shown"] = False

if "profile" not in st.session_state:
    st.session_state.profile = None

if "is_admin" not in st.session_state:
    st.session_state.is_admin = False

if "recovery" not in st.session_state:
    st.session_state.recovery = False

if "session_login_started_at" not in st.session_state:
    st.session_state.session_login_started_at = None

# Each browser session owns its own Supabase Auth client and token state.
# The service-role client below remains server-side and is used only for
# controlled admin/profile/storage operations.
if "_supabase_auth_client" not in st.session_state:
    st.session_state["_supabase_auth_client"] = create_client(
        SUPABASE_URL,
        SUPABASE_KEY,
        options=ClientOptions(flow_type="pkce")
    )

sb = st.session_state["_supabase_auth_client"]


# ============================================================
# FUNCTIONS


def render_master_missing_no_signal_card():
    """Apply the teal dashboard theme and show the matching NO SIGNAL card."""
    # Keep the bottom dashboard shortcuts in the same teal palette as this
    # unavailable-data screen instead of retaining the previous dashboard palette.
    st.session_state["_vardaan_active_theme"] = {
        "deep": "#075B59",
        "primary": "#0B6663",
        "accent": "#27B7A8",
        "ink": "#123F40",
        "accent_text": "#137F77",
        "tint": "#D2F3EE",
        "canvas": "#E9FFFB",
        "border": "#58BDB1",
        "soft_text": "#164D4B",
    }
    no_master_card = """
    <div style="max-width:620px;margin:18px auto 24px;padding:1.5px;border-radius:20px;
                background:linear-gradient(110deg,#075B59 0%,#27B7A8 28%,#B8F3E8 48%,#138F86 72%,#075B59 100%);
                background-size:300% 300%;animation:masterTealBorder 6s linear infinite;
                box-shadow:0 0 0 1px rgba(255,255,255,.07),0 14px 34px rgba(0,0,0,.42),
                0 0 22px rgba(32,190,174,.30);">
      <div style="position:relative;overflow:hidden;text-align:center;padding:30px 24px 28px;
                  border-radius:18px;
                  background:radial-gradient(ellipse at 50% 0%,rgba(255,220,130,.20),transparent 54%),
                  linear-gradient(145deg,#082D31 0%,#0B6663 48%,#061F27 100%);
                  color:#F2FFFC;animation:masterTealFloat 5s ease-in-out infinite;">
        <div aria-hidden="true" style="position:absolute;top:-55%;left:-72%;width:72%;height:210%;
                    pointer-events:none;z-index:0;filter:blur(7px);
                    background:linear-gradient(105deg,transparent 0%,rgba(65,210,190,.12) 25%,
                    rgba(205,255,246,.48) 48%,rgba(255,255,255,.25) 58%,transparent 82%);
                    animation:masterTealGlow 6s ease-in-out infinite;"></div>
        <div style="position:relative;z-index:1;font-size:11px;font-weight:900;letter-spacing:3px;
                    color:#A7F3E8;text-shadow:0 0 12px rgba(90,230,210,.34);">6THSENSE · VARDAAN</div>
        <div style="position:relative;z-index:1;font-size:clamp(30px,5vw,42px);line-height:1.1;
                    font-weight:950;letter-spacing:2.2px;margin:13px 0 10px;color:#D8FFF7;
                    text-shadow:0 2px 18px rgba(70,220,195,.30);">NO SIGNAL</div>
        <div style="position:relative;z-index:1;width:74px;height:1px;margin:0 auto 15px;
                    background:linear-gradient(90deg,transparent,#42CDBB,transparent);"></div>
        <div style="position:relative;z-index:1;font-size:12px;font-weight:900;letter-spacing:1.65px;
                    color:#8FE5D8;">MASTER FILE NOT AVAILABLE</div>
        <div style="position:relative;z-index:1;font-size:13px;line-height:1.65;font-weight:550;
                    color:#B7E9E2;margin-top:10px;">
          Signal cards are hidden until the Master file is available.
        </div>
      </div>
    </div>
    <style>
    .stApp { --brand-flower-color:#27B7A8 !important; }
    /* Compact sidebar width, consistent across every dashboard. */
    [data-testid="stSidebar"] {
        width:220px !important;
        min-width:220px !important;
        max-width:220px !important;
    }
    @media (max-width: 640px) {
        [data-testid="stSidebar"] {
            width: min(78vw, 230px) !important;
            min-width: 0 !important;
            max-width: 230px !important;
        }
    }
    [data-testid="stSidebar"] { --brand-flower-color:#27B7A8 !important; }
    
    /* Full dashboard theme: teal replaces the Rose-Cherry palette. */
    .stApp {
        background:radial-gradient(ellipse at 8% 0%,#C9F7F0 0%,transparent 42%),
                   linear-gradient(135deg,#E9FFFB 0%,#C9F0EA 52%,#F2FFFC 100%) !important;
        color:#123F40 !important;
    }
    [data-testid="stHeader"] {
        background:rgba(229,251,247,.96) !important;
        border-bottom:1px solid #58BDB1 !important;
    }
    [data-testid="stSidebar"] {
        background:linear-gradient(180deg,#A9E7DE 0%,#D2F3EE 48%,#EEFCF9 100%) !important;
        border-right:1.5px solid #238E85 !important;
        box-shadow:inset -8px 0 24px rgba(20,125,115,.12) !important;
    }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"],
    [data-testid="stSidebar"] [data-testid="stWidgetLabel"] {
        color:#164D4B !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label,
    [data-testid="stSidebar"] [data-baseweb="select"] > div,
    [data-testid="stSidebar"] input,
    [data-testid="stSidebar"] textarea {
        background:linear-gradient(135deg,#F3FFFC 0%,#D2F3EE 100%) !important;
        border-color:#64BFB4 !important;
        color:#123F40 !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:hover {
        border-color:#137F77 !important;
        box-shadow:0 3px 12px rgba(19,127,119,.18) !important;
    }
    h1,h2,h3,h4,p,[data-testid="stMarkdownContainer"] {
        color:#123F40;
    }
    div[data-testid="stExpander"] {
        background:linear-gradient(135deg,#F7FFFD 0%,#DDF6F1 100%) padding-box,
                   linear-gradient(110deg,#137F77 0%,#64D6C8 48%,#137F77 100%) border-box !important;
        border:1.5px solid transparent !important;
        border-radius:14px !important;
        box-shadow:0 8px 22px rgba(18,100,92,.12) !important;
    }
    div[data-testid="stExpander"] summary,
    div[data-testid="stExpander"] [data-testid="stExpanderDetails"] {
        color:#164D4B !important;
    }
    [data-testid="stTextInput"] input,
    [data-testid="stNumberInput"] input,
    [data-testid="stTextArea"] textarea,
    [data-testid="stSelectbox"] [data-baseweb="select"] > div {
        background:#F7FFFD !important;
        border-color:#64BFB4 !important;
        color:#123F40 !important;
    }
    [data-testid="stButton"] button,
    [data-testid="stDownloadButton"] button {
        border-color:#238E85 !important;
        color:#164D4B !important;
    }
    @keyframes masterTealBorder { 0% {background-position:200% 50%;} 100% {background-position:-100% 50%;} }
    @keyframes masterTealFloat { 0%,100% {transform:translateY(0);} 50% {transform:translateY(-3px);} }
    @keyframes masterTealGlow {
      0% {transform:translate3d(-35%,-5%,0) rotate(18deg);opacity:0;}
      18% {opacity:.62;} 52% {transform:translate3d(115%,3%,0) rotate(18deg);opacity:.42;}
      82% {opacity:.18;} 100% {transform:translate3d(190%,-4%,0) rotate(18deg);opacity:0;}
    }
    @media (prefers-reduced-motion:reduce) {
      @keyframes masterTealBorder { from {background-position:0 50%;} to {background-position:0 50%;} }
      @keyframes masterTealFloat { from {transform:none;} to {transform:none;} }
      @keyframes masterTealGlow { from {opacity:0;} to {opacity:0;} }
    }
    </style>
    """
    st.markdown(no_master_card, unsafe_allow_html=True)


# ============================================================

def show_master_file_unavailable_once():
    """Display the Master-file warning no more than once per dashboard run."""
    if not st.session_state.get("_master_file_unavailable_shown", False):
        st.error("Master file not available")
        st.session_state["_master_file_unavailable_shown"] = True


def get_profile(uid):
    r = admin.table("profiles").select("*").eq(
        "id", uid
    ).execute()

    return r.data[0] if r.data else None


CONSTITUENT_MANIFEST_PATH = "index-constituents/manifest.json"
CONSTITUENT_ARCHIVE_PATH = "index-constituents/constituents.json"

@st.cache_data(ttl=86400, max_entries=4, show_spinner=False)
def load_constituent_archive():
    """Cache the shared constituent archive to avoid repeated Supabase reads."""
    try:
        raw = admin.storage.from_(BUCKET).download(CONSTITUENT_ARCHIVE_PATH)
        payload = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
        if isinstance(payload, dict):
            payload.setdefault("indices", {})
            return payload
    except Exception:
        pass
    return {"indices": {}}

def save_constituent_archive(archive):
    admin.storage.from_(BUCKET).upload(
        CONSTITUENT_ARCHIVE_PATH,
        json.dumps(archive, ensure_ascii=False).encode("utf-8"),
        {"content-type": "application/json", "upsert": "true"}
    )
    load_constituent_archive.clear()

@st.cache_data(ttl=86400, max_entries=4, show_spinner=False)
def load_constituent_manifest():
    """Cache the eligible-index manifest instead of downloading it on every rerun."""
    try:
        raw = admin.storage.from_(BUCKET).download(CONSTITUENT_MANIFEST_PATH)
        payload = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}

def save_index_constituents(index_name, members, source):
    try:
        archive = load_constituent_archive()
        key = " ".join(re.sub(r"[^A-Z0-9]+", " ", str(index_name).upper()).split())
        previous = archive["indices"].get(key, {})
        old_symbols = [row.get("NSE Symbol") for row in previous.get("members", [])]
        new_symbols = [row.get("NSE Symbol") for row in members]
        now = datetime.now(timezone.utc).isoformat()
        record = dict(previous)
        record.update({
            "index_name": index_name, "members": members, "status": "available",
            "source": source, "last_verified_at": now
        })
        if old_symbols != new_symbols or not previous.get("last_updated_at"):
            record["last_updated_at"] = now
            if old_symbols:
                record["previous_symbols"] = old_symbols
        archive["indices"][key] = record
        save_constituent_archive(archive)
    except Exception as error:
        st.warning(f"Could not save {index_name} constituents to Supabase: {error}")
    return members

def save_index_manifest(index_names):
    try:
        names = sorted({str(name).strip().upper() for name in index_names if str(name).strip()})
        old_manifest = load_constituent_manifest()
        if old_manifest.get("index_names") == names:
            return
        manifest = {
            "index_names": names,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "filter": "CURRENT > 10000"
        }
        admin.storage.from_(BUCKET).upload(
            CONSTITUENT_MANIFEST_PATH,
            json.dumps(manifest, ensure_ascii=False).encode("utf-8"),
            {"content-type": "application/json", "upsert": "true"}
        )
        load_constituent_manifest.clear()
    except Exception as error:
        st.warning(f"Could not save the eligible-index list to Supabase: {error}")



@st.cache_data(ttl=900, max_entries=2, show_spinner=False)
def get_master():
    """Cache Master Excel bytes for 15 minutes to reduce Supabase Storage reads."""
    try:
        return admin.storage.from_(BUCKET).download(MASTER_FILE)
    except Exception:
        return None


def save_master(data):
    admin.storage.from_(BUCKET).upload(
        MASTER_FILE,
        data,
        {
            "content-type": EXCEL_MIME,
            "upsert": "true"
        }
    )
    get_master.clear()
    # Clear workbook-derived results so the newly uploaded file is used immediately.
    for cache_name in ("load_autogreen_buy_signals", "load_stock_of_the_day_rows"):
        cached_function = globals().get(cache_name)
        if cached_function is not None:
            cached_function.clear()


def delete_master():
    admin.storage.from_(BUCKET).remove([MASTER_FILE])
    get_master.clear()


TWENTY_D_HL_FILE = "20d-hl.xlsx"


@st.cache_data(ttl=900, max_entries=2, show_spinner=False)
def get_20d_hl_file():
    """Read the optional 20D HL workbook from private Supabase Storage."""
    try:
        return admin.storage.from_(BUCKET).download(TWENTY_D_HL_FILE)
    except Exception:
        return None


def save_20d_hl_file(data):
    admin.storage.from_(BUCKET).upload(
        TWENTY_D_HL_FILE,
        data,
        {"content-type": EXCEL_MIME, "upsert": "true"}
    )
    get_20d_hl_file.clear()
    _parse_uploaded_20d_hl_ranges.clear()
    get_20d_hl_signal_data.clear()




INDEX_CONSTITUENTS_CSV_URL = "https://raw.githubusercontent.com/Servejit/Vardaan/main/index_constituents.csv"

def normalize_index_name(value):
    """Match full NSE index labels to the short group names in the CSV."""
    name = " ".join(re.sub(r"[^A-Z0-9]+", " ", str(value or "").upper()).split())
    if name.startswith("NIFTY "):
        name = name[6:]
    aliases = {
        "50": "50",
        "MIDCAP 50": "MID 50",
        "FINANCIAL SERVICES": "FIN",
        "FINANCIAL SERVICE": "FIN",
        "OIL GAS": "OIL",
        "OIL AND GAS": "OIL",
        "PSU BANK": "PSU",
        "CAPITAL MARKETS": "CAPITAL",
        "CONSUMER DURABLES": "CONSUMER DURABLE",
        "INDIA CEMENT": "CEMENT",
    }
    return aliases.get(name, name)


@st.cache_data(ttl=3600, max_entries=1, show_spinner=False)
def load_github_index_groups():
    """Load all index/group columns from the shared GitHub constituent CSV."""
    import csv
    import io
    import requests

    response = requests.get(INDEX_CONSTITUENTS_CSV_URL, timeout=20)
    response.raise_for_status()
    text_data = response.content.decode("utf-8-sig")
    groups = {}

    # Re-read the small CSV for each header so every column is processed fully.
    headers = next(csv.reader(io.StringIO(text_data)), [])
    for column_index, column_name in enumerate(headers):
        group_name = normalize_index_name(column_name)
        if not group_name:
            continue
        rows = csv.reader(io.StringIO(text_data))
        next(rows, None)
        members = []
        seen_symbols = set()
        for row in rows:
            raw_symbol = row[column_index] if column_index < len(row) else ""
            symbol = normalize_stock_symbol(raw_symbol)
            if symbol and symbol not in seen_symbols:
                seen_symbols.add(symbol)
                members.append({
                    "No.": len(members) + 1,
                    "NSE Symbol": symbol,
                    "Company": "",
                    "Industry": ""
                })
        groups[group_name] = members

    if not groups:
        raise ValueError("The GitHub index constituent CSV has no index columns.")
    return groups


def parse_uploaded_index_fallback(file_bytes, file_name):
    """Read fallback index rows from an uploaded CSV/XLSX without using Supabase."""
    import csv

    required = ["INDEX", "CURRENT", "%CHANGE", "OPEN", "HIGH", "LOW"]

    def header_key(value):
        text = " ".join(re.sub(r"[^A-Z0-9%]+", " ", str(value or "").upper()).split())
        aliases = {
            "CHANGE": "%CHANGE",
            "CHANGE %": "%CHANGE",
            "% CHANGE": "%CHANGE",
            "PERCENT CHANGE": "%CHANGE",
            "INDEX NAME": "INDEX",
            "INDEX VALUE": "CURRENT",
            "LAST": "CURRENT",
        }
        return aliases.get(text, text)

    def extract_rows(raw_rows):
        if not raw_rows:
            return []
        header_row = None
        header_position = None
        for position, row in enumerate(raw_rows[:30]):
            mapped = {header_key(value): index for index, value in enumerate(row) if value is not None}
            if all(column in mapped for column in required):
                header_row = mapped
                header_position = position
                break
        if header_row is None:
            return []

        output_rows = []
        for row in raw_rows[header_position + 1:]:
            values = {}
            for column in required:
                index = header_row[column]
                values[column] = row[index] if index < len(row) else None
            if values.get("INDEX") is None or values.get("CURRENT") is None:
                continue
            output_rows.append(values)
        return output_rows

    extension = str(file_name or "").lower().rsplit(".", 1)[-1]
    if extension == "csv":
        decoded = None
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                decoded = file_bytes.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if decoded is None:
            raise ValueError("Could not decode the uploaded Index CSV.")
        sample = decoded[:8192]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\\t|")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.reader(io.StringIO(decoded), dialect))
        result = extract_rows(rows)
    elif extension == "xlsx":
        workbook = load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
        result = []
        try:
            for sheet in workbook.worksheets:
                rows = list(sheet.iter_rows(values_only=True))
                result = extract_rows(rows)
                if result:
                    break
        finally:
            workbook.close()
    else:
        raise ValueError("Upload an Index file in .xlsx or .csv format.")

    if not result:
        raise ValueError(
            "No usable index rows found. The file must contain INDEX, CURRENT, %CHANGE, OPEN, HIGH and LOW columns."
        )
    return result


def merge_uploaded_index_fallback(yahoo_csv_bytes, fallback_bytes, fallback_name):
    """Keep Yahoo rows first and add only index rows missing from Yahoo."""
    import csv

    columns = ["INDEX", "CURRENT", "%CHANGE", "OPEN", "HIGH", "LOW"]
    merged = {}
    if yahoo_csv_bytes:
        reader = csv.DictReader(io.StringIO(yahoo_csv_bytes.decode("utf-8-sig")))
        for row in reader:
            key = normalize_index_name(row.get("INDEX"))
            if key:
                merged[key] = {column: row.get(column, "") for column in columns}

    fallback_added = 0
    fallback_error = None
    if fallback_bytes and fallback_name:
        try:
            fallback_rows = parse_uploaded_index_fallback(fallback_bytes, fallback_name)
            allowed_groups = set(load_github_index_groups().keys())
            for row in fallback_rows:
                key = normalize_index_name(row.get("INDEX"))
                if not key or key not in allowed_groups or key in merged:
                    continue
                merged[key] = {
                    column: row.get(column, "")
                    for column in columns
                }
                fallback_added += 1
        except Exception as error:
            fallback_error = str(error)

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    for row in merged.values():
        writer.writerow(row)
    return output.getvalue().encode("utf-8"), len(merged), fallback_added, fallback_error


@st.cache_data(ttl=60, max_entries=1, show_spinner=False)
def load_live_yahoo_index_csv():
    """
    Fetch Yahoo Finance intraday index values for configured groups.
    Yahoo does not provide every custom group in the GitHub constituent CSV.
    Unsupported or unavailable tickers are skipped, never estimated.
    """
    import csv
    import yfinance as yf
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from zoneinfo import ZoneInfo

    # Yahoo Finance symbols for supported NSE indices.
    # Custom constituent groups without a verified Yahoo index ticker are
    # intentionally omitted instead of substituting a different index.
    yahoo_index_tickers = {
        "50": "^NSEI",
        "MID 50": "^NSEMDCP50",
        "AUTO": "^CNXAUTO",
        "FIN": "^CNXFIN",
        "FMCG": "^CNXFMCG",
        "IT": "^CNXIT",
        "MEDIA": "^CNXMEDIA",
        "METAL": "^CNXMETAL",
        "PHARMA": "^CNXPHARMA",
        "PSU": "^CNXPSUBANK",
        "BANK": "^NSEBANK",
        "REALTY": "^CNXREALTY",
        "ENERGY": "^CNXENERGY",
    }

    configured_groups = load_github_index_groups()
    jobs = {
        group: ticker
        for group, ticker in yahoo_index_tickers.items()
        if group in configured_groups
    }
    if not jobs:
        raise ValueError("No configured groups have a Yahoo Finance ticker mapping.")

    def fetch_one(group, ticker):
        history = yf.Ticker(ticker).history(
            period="5d",
            interval="1m",
            auto_adjust=False,
            actions=False,
            prepost=False,
            timeout=15,
        )
        if history is None or history.empty or "Close" not in history:
            return group, ticker, None

        history = history.dropna(subset=["Close"])
        if history.empty:
            return group, ticker, None

        # Use only the latest trading session for current OHLC values.
        latest_date = _autogreen_market_dates(history.index)[-1]
        current_session = history[_autogreen_market_dates(history.index) == latest_date]
        previous_sessions = history[_autogreen_market_dates(history.index) < latest_date]
        if current_session.empty:
            return group, ticker, None

        current = float(current_session["Close"].iloc[-1])
        previous_close = (
            float(previous_sessions["Close"].iloc[-1])
            if not previous_sessions.empty else None
        )
        change_pct = (
            ((current - previous_close) / previous_close) * 100
            if previous_close not in (None, 0) else None
        )

        first_open = (
            float(current_session["Open"].dropna().iloc[0])
            if "Open" in current_session and not current_session["Open"].dropna().empty
            else None
        )
        session_high = (
            float(current_session["High"].max())
            if "High" in current_session and not current_session["High"].dropna().empty
            else None
        )
        session_low = (
            float(current_session["Low"].min())
            if "Low" in current_session and not current_session["Low"].dropna().empty
            else None
        )

        return group, ticker, {
            "INDEX": {
                "50": "NIFTY 50",
                "MID 50": "NIFTY MIDCAP 50",
                "FIN": "NIFTY FINANCIAL SERVICES",
                "PSU": "NIFTY PSU BANK",
            }.get(group, "NIFTY " + group),
            "CURRENT": current,
            "%CHANGE": change_pct,
            "OPEN": first_open,
            "HIGH": session_high,
            "LOW": session_low,
        }

    fetched = {}
    failures = []
    with ThreadPoolExecutor(max_workers=min(8, len(jobs))) as executor:
        futures = {
            executor.submit(fetch_one, group, ticker): (group, ticker)
            for group, ticker in jobs.items()
        }
        for future in as_completed(futures):
            group, ticker = futures[future]
            try:
                result_group, result_ticker, row = future.result()
                if row is not None:
                    fetched[result_group] = row
                else:
                    failures.append(f"{group} ({ticker}): no intraday data")
            except Exception as exc:
                failures.append(f"{group} ({ticker}): {str(exc)[:160]}")

    if not fetched:
        details = "; ".join(failures[:4])
        raise ValueError(
            "Yahoo Finance returned no usable intraday index values. "
            + details
        )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["INDEX", "CURRENT", "%CHANGE", "OPEN", "HIGH", "LOW"])
    for group in configured_groups:
        if group in fetched:
            row = fetched[group]
            writer.writerow([
                row["INDEX"], row["CURRENT"], row["%CHANGE"],
                row["OPEN"], row["HIGH"], row["LOW"],
            ])

    fetched_at = datetime.now(timezone.utc).astimezone(
        ZoneInfo("Asia/Kolkata")
    ).strftime("%d %b %Y, %I:%M:%S %p")
    return output.getvalue().encode("utf-8"), fetched_at, len(fetched), len(jobs)


def normalize_stock_symbol(value):
    """Normalize common NSE symbol formats before matching Master column A."""
    if value is None:
        return ""
    symbol = str(value).strip().upper()
    symbol = re.sub(r"^NSE\s*[:_-]\s*", "", symbol)
    symbol = re.sub(r"\.NS$", "", symbol)
    symbol = re.sub(r"-(EQ|BE|SM)$", "", symbol)
    symbol = re.sub(r"[^A-Z0-9&-]", "", symbol)
    return symbol




# ============================================================
# AUTOGREEN MASTER WORKBOOK SIGNALS
# Vardaan reads its own Master Excel from its own Supabase storage.
# This app has no runtime dependency on the Signal repository.
# Only the AutoGreen worksheet is used for these Buy cards.
# ============================================================

def get_autogreen_master_bytes():
    """Read Vardaan's own Master Excel from its own Supabase Storage."""
    workbook_bytes = get_master()
    if not workbook_bytes:
        raise RuntimeError()
    return workbook_bytes




def _autogreen_market_dates(index):
    """Return candle dates in the NSE exchange timezone (Asia/Kolkata)."""
    try:
        if getattr(index, "tz", None) is not None:
            return index.tz_convert("Asia/Kolkata").date
        return index.date
    except Exception:
        return index.date


def _validate_quote_ohlc(price, open_price, high, low):
    """Validate the session OHLC independently from the displayed last price.

    A delayed live tick can sit outside a stale/incomplete candle range. Keep
    the last price visible; suppress only an invalid OHLC set rather than
    blanking all four quote fields.
    """
    open_price, high, low = (
        _autogreen_number(open_price),
        _autogreen_number(high),
        _autogreen_number(low),
    )
    if any(value is None or value <= 0 for value in (open_price, high, low)):
        return None, None, None
    if high < low or open_price < low or open_price > high:
        return None, None, None
    return open_price, high, low


def _autogreen_number(value):
    """Convert Excel numeric cells and formatted numeric strings safely."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    try:
        cleaned = str(value).replace(",", "").replace("%", "").strip()
        if not cleaned or cleaned in {"-", "—", "N/A", "NA"}:
            return None
        return float(cleaned)
    except (TypeError, ValueError):
        return None


def _autogreen_db_parenthetical_number(value):
    """Read the final numeric value in parentheses from the formatted D-B cell."""
    if value is None or isinstance(value, bool):
        return None
    numeric_value = _autogreen_number(value)
    if numeric_value is not None:
        return numeric_value
    cleaned = str(value).replace(",", "")
    matches = re.findall(r"\(\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s*\)", cleaned)
    if not matches:
        return None
    try:
        return float(matches[-1])
    except (TypeError, ValueError):
        return None


@st.cache_data(ttl=60, max_entries=1, show_spinner=False)
def load_autogreen_buy_signals():
    """
    Read only AutoGreen from the GitHub master workbook.
    Base: both volume expansions > 100000 and Vol.Expand 1 > Vol.Expand 2.
    Colour priority: Green (4 negative), Blue (first 3 negative),
    Purple (first 2 negative).
    """
    workbook_bytes = get_autogreen_master_bytes()
    workbook = load_workbook(
        io.BytesIO(workbook_bytes),
        data_only=True,
        read_only=True
    )
    try:
        sheet = next(
            (ws for ws in workbook.worksheets
             if ws.title.strip().casefold() == "autogreen"),
            None
        )
        if sheet is None:
            raise ValueError(
                "The GitHub workbook does not contain an AutoGreen worksheet."
            )

        def header_key(value):
            return " ".join(str(value or "").strip().casefold().split())

        required = [
            "Vol.Expand 1", "Vol.Expand 2",
            "%Chg.1", "%Chg.2", "%Chg.3", "%Chg.4"
        ]
        wanted = {header_key(name): name for name in required}
        header_row_number = None
        column_map = {}

        for row_number, row in enumerate(
            sheet.iter_rows(
                min_row=1,
                max_row=min(sheet.max_row or 1, 30),
                values_only=True
            ),
            start=1
        ):
            found = {
                header_key(value): index
                for index, value in enumerate(row)
                if value is not None
            }
            if all(key in found for key in wanted):
                header_row_number = row_number
                column_map = {
                    original: found[normalized]
                    for normalized, original in wanted.items()
                }
                symbol_index = next(
                    (
                        found[header_key(label)]
                        for label in ("Symbol", "NSE Symbol", "Ticker")
                        if header_key(label) in found
                    ),
                    0
                )
                break

        if header_row_number is None:
            raise ValueError(
                "Could not find all six required headings in AutoGreen."
            )

        base_qualified = []
        signals = []
        for row in sheet.iter_rows(
            min_row=header_row_number + 1,
            values_only=True
        ):
            if not row or symbol_index >= len(row):
                continue
            symbol = normalize_stock_symbol(row[symbol_index])
            if not symbol:
                continue

            values = {}
            for name in required:
                index = column_map[name]
                values[name] = (
                    _autogreen_number(row[index])
                    if index < len(row) else None
                )

            vol1 = values["Vol.Expand 1"]
            vol2 = values["Vol.Expand 2"]
            if (
                vol1 is None or vol2 is None
                or vol1 <= 100000 or vol2 <= 100000
                or vol1 <= vol2
            ):
                continue

            record = {
                "Symbol": symbol,
                "Vol.Expand 1": vol1,
                "Vol.Expand 2": vol2,
                "%Chg.1": values["%Chg.1"],
                "%Chg.2": values["%Chg.2"],
                "%Chg.3": values["%Chg.3"],
                "%Chg.4": values["%Chg.4"],
            }
            base_qualified.append(record)

            changes = [
                values["%Chg.1"], values["%Chg.2"],
                values["%Chg.3"], values["%Chg.4"]
            ]
            if all(value is not None and value < 0 for value in changes):
                record["Signal"] = "GREEN BUY"
                record["Card Colour"] = "Green"
                signals.append(record)
            elif all(
                value is not None and value < 0 for value in changes[:3]
            ):
                record["Signal"] = "BLUE BUY"
                record["Card Colour"] = "Blue"
                signals.append(record)
            elif all(
                value is not None and value < 0 for value in changes[:2]
            ):
                record["Signal"] = "PURPLE BUY"
                record["Card Colour"] = "Purple"
                signals.append(record)

        priority = {"Green": 0, "Blue": 1, "Purple": 2}
        signals.sort(key=lambda item: (
            priority[item["Card Colour"]],
            item["Symbol"]
        ))
        return base_qualified, signals
    finally:
        workbook.close()


@st.cache_data(ttl=300, max_entries=10, show_spinner=False)
def load_stock_of_the_day_rows(db_threshold=-2.0):
    """Use AutoGreen volume-qualified stocks only; never apply the High - 0.20% layer."""
    # Take the base volume-expansion list, not colour-qualified or High - 0.20% candidates.
    base_rows, _ = load_autogreen_buy_signals()
    if not base_rows:
        return []

    workbook_bytes = get_autogreen_master_bytes()
    workbook = load_workbook(
        io.BytesIO(workbook_bytes),
        data_only=True,
        read_only=True
    )
    try:
        def header_key(value):
            return " ".join(str(value or "").strip().casefold().split())

        # The two O2H readings are the first two columns immediately after
        # Vol.Expand 2 on the AutoGreen worksheet.
        auto_sheet = next(
            (ws for ws in workbook.worksheets
             if ws.title.strip().casefold() == "autogreen"),
            None
        )
        if auto_sheet is None:
            raise ValueError("The Master workbook does not contain an AutoGreen worksheet.")

        auto_header_row = None
        auto_symbol_col = 0
        o2h_columns = []
        for row_number, row in enumerate(
            auto_sheet.iter_rows(
                min_row=1,
                max_row=min(auto_sheet.max_row or 1, 30),
                values_only=True
            ),
            start=1
        ):
            found = {
                header_key(value): index
                for index, value in enumerate(row)
                if value is not None
            }
            vol2_key = header_key("Vol.Expand 2")
            if vol2_key in found:
                auto_header_row = row_number
                vol2_col = found[vol2_key]
                auto_symbol_col = next(
                    (found[header_key(label)]
                     for label in ("Symbol", "NSE Symbol", "Ticker")
                     if header_key(label) in found),
                    0
                )
                o2h_columns = [vol2_col + 1, vol2_col + 2]
                break

        if auto_header_row is None:
            raise ValueError("Could not locate Vol.Expand 2 on the AutoGreen worksheet.")

        o2h_by_symbol = {}
        for row in auto_sheet.iter_rows(
            min_row=auto_header_row + 1,
            values_only=True
        ):
            if not row or auto_symbol_col >= len(row):
                continue
            symbol = normalize_stock_symbol(row[auto_symbol_col])
            if not symbol:
                continue
            readings = [
                _autogreen_number(row[index]) if index < len(row) else None
                for index in o2h_columns
            ]
            o2h_by_symbol[symbol] = readings

        # Read D-B and every dated O2L column from the AutoGreen worksheet.
        # Stock of the Day uses the same qualifying-stock source, not a separate Summary tab.
        # The first two O2L readings are mandatory; later readings are tie-break advantages.
        summary_sheet = auto_sheet

        summary_header_row = None
        summary_symbol_col = 0
        db_col = None
        sum_o2l_10_col = None
        sum_i_col = None
        o2l_columns = []
        o2l_headings = []
        db_key = header_key("16< D-B / Avg.4")
        sum_o2l_10_key = header_key("Sum O2L.10")
        sum_i_key = header_key("Sum I")
        for row_number, row in enumerate(
            summary_sheet.iter_rows(
                min_row=1,
                max_row=min(summary_sheet.max_row or 1, 30),
                values_only=True
            ),
            start=1
        ):
            found = {
                header_key(value): index
                for index, value in enumerate(row)
                if value is not None
            }
            dated_o2l = [
                (index, str(value).strip())
                for index, value in enumerate(row)
                if value is not None and re.search(r"\bO2L\b", str(value), re.IGNORECASE)
            ]
            if (
                db_key in found
                and sum_o2l_10_key in found
                and sum_i_key in found
                and len(dated_o2l) >= 2
            ):
                summary_header_row = row_number
                db_col = found[db_key]
                sum_o2l_10_col = found[sum_o2l_10_key]
                sum_i_col = found[sum_i_key]
                summary_symbol_col = next(
                    (found[header_key(label)]
                     for label in ("Symbol", "NSE Symbol", "Ticker")
                     if header_key(label) in found),
                    0
                )
                o2l_columns = [index for index, _ in dated_o2l]
                o2l_headings = [heading for _, heading in dated_o2l]
                break

        if summary_header_row is None:
            raise ValueError(
                "Could not locate 16< D-B / Avg.4, Sum O2L.10, Sum I, and at least two O2L columns on AutoGreen."
            )

        summary_by_symbol = {}
        for row in summary_sheet.iter_rows(
            min_row=summary_header_row + 1,
            values_only=True
        ):
            if not row or summary_symbol_col >= len(row):
                continue
            symbol = normalize_stock_symbol(row[summary_symbol_col])
            if not symbol:
                continue
            db_value = _autogreen_db_parenthetical_number(row[db_col]) if db_col < len(row) else None
            sum_o2l_10_value = (
                _autogreen_number(row[sum_o2l_10_col])
                if sum_o2l_10_col < len(row) else None
            )
            sum_i_value = (
                _autogreen_number(row[sum_i_col])
                if sum_i_col < len(row) else None
            )
            o2l_values = [
                _autogreen_number(row[index]) if index < len(row) else None
                for index in o2l_columns
            ]
            summary_by_symbol[symbol] = (
                db_value, o2l_values, sum_o2l_10_value, sum_i_value
            )

        matches = []
        for item in base_rows:
            symbol = item["Symbol"]
            o2h_values = o2h_by_symbol.get(symbol, [None, None])
            db_value, o2l_values, sum_o2l_10_value, sum_i_value = summary_by_symbol.get(
                symbol, (None, [None] * len(o2l_columns), None, None)
            )
            change1 = item.get("%Chg.1")
            change2 = item.get("%Chg.2")
            change3 = item.get("%Chg.3")
            change4 = item.get("%Chg.4")

            # Mandatory Stock of the Day conditions.
            if (
                len(o2h_values) < 2
                or any(value is None or value >= 0.50 for value in o2h_values[:2])
                or db_value is None or db_value > db_threshold
                or sum_o2l_10_value is None or sum_o2l_10_value >= -20.00
                or sum_i_value is None or sum_i_value >= 0
                or len(o2l_values) < 2
                or any(value is None or value >= -1.50 for value in o2l_values[:2])
                or change1 is None or change1 >= 0
                or change2 is None or change2 >= 0
            ):
                continue

            # Tie-break score: each additional dated O2L below -1.50,
            # plus %Chg.3 and %Chg.4 below zero, adds one advantage.
            extra_o2l_advantages = sum(
                1 for value in o2l_values[2:]
                if value is not None and value < -1.50
            )
            extra_change_advantages = sum(
                1 for value in (change3, change4)
                if value is not None and value < 0
            )
            advantage_score = extra_o2l_advantages + extra_change_advantages

            record = {
                "Stock": symbol,
                "O2H 1": round(o2h_values[0], 2),
                "O2H 2": round(o2h_values[1], 2),
                "16< D-B / Avg.4": round(db_value, 2),
                "Sum O2L.10": round(sum_o2l_10_value, 2),
                "Sum I": round(sum_i_value, 2),
            }
            dated_o2l_position = 0
            for position, value in enumerate(o2l_values, start=1):
                heading = o2l_headings[position - 1] if position <= len(o2l_headings) else ""
                if re.search(r"sum\s*o2l[.\s]*10", heading, re.IGNORECASE):
                    column_name = "Sum O2L.10"
                else:
                    dated_o2l_position += 1
                    column_name = f"O2L.{dated_o2l_position}" + (f" · {heading}" if heading else "")
                record[column_name] = round(value, 2) if value is not None else "—"
            record["%Chg.1"] = round(change1, 2)
            record["%Chg.2"] = round(change2, 2)
            record["%Chg.3"] = round(change3, 2) if change3 is not None else "—"
            record["%Chg.4"] = round(change4, 2) if change4 is not None else "—"
            record["Extra Advantages"] = advantage_score
            matches.append((advantage_score, record))

        # Every stock that passes ALL mandatory conditions is a Stock of the Day.
        # Extra advantages only determine display order; they never disqualify a match.
        selected_matches = [
            record for _, record in sorted(
                matches,
                key=lambda item: (-item[0], item[1]["Stock"])
            )
        ]
        return selected_matches

    finally:
        workbook.close()


def render_stock_of_the_day():
    """Show only Stock of the Day BUY cards in the main signal-card presentation."""
    st.markdown(
        """
        <style>
        [data-testid="stMainBlockContainer"] { padding-top: 3.5rem !important; }
        .block-container { padding-top: 3.5rem !important; }
        h1 { position: relative; }
                
        @keyframes dependentSignalShimmer {
            0% { background-position:0% 50%; filter:brightness(1); }
            50% { background-position:100% 50%; filter:brightness(1.12); }
            100% { background-position:0% 50%; filter:brightness(1); }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.title("6thSense-Vardaan")

    try:
        master_bytes = get_autogreen_master_bytes()
        ranks = get_autogreen_sum_o2l_ranks(master_bytes)
    except Exception:
        render_master_missing_no_signal_card()
        return

    try:
        is_next_session_mode = is_stock_of_day_next_session_window()
        db_threshold = float(st.session_state.get("stock_day_db_threshold_value", -2.0))
        rows = load_stock_of_the_day_rows(db_threshold)

        # White-font stocks are reserved exclusively for TR Repeat.

        if not rows:
            st.markdown(
                """
                <style>
                @keyframes sotdNoSignalShimmer {
                    0% { background-position:200% 50%; }
                    100% { background-position:-100% 50%; }
                }
                @keyframes sotdNoSignalFloat {
                    0%,100% { transform:translateY(0); }
                    50% { transform:translateY(-3px); }
                }
                @keyframes sotdNoSignalGlow {
                    0% { transform:translate3d(-35%,-5%,0) rotate(18deg); opacity:0; }
                    18% { opacity:.62; }
                    52% { transform:translate3d(115%,3%,0) rotate(18deg); opacity:.42; }
                    82% { opacity:.18; }
                    100% { transform:translate3d(190%,-4%,0) rotate(18deg); opacity:0; }
                }
                @media (prefers-reduced-motion: reduce) {
                    .stock-day-no-signal-card { animation:none !important; }
                }
                </style>
                <div class="stock-day-no-signal-card" style="
                    position:relative;overflow:hidden;isolation:isolate;
                    border:2px solid transparent;border-radius:21px;
                    padding:30px 23px 28px;margin:12px 0 18px;color:#202833;text-align:center;
                    background:
                        linear-gradient(135deg,#FFFFFF 0%,#FFFFFF 48%,#FFFFFF 100%) padding-box,
                        linear-gradient(110deg,#202833 0%,#687383 24%,#FFFFFF 38%,
                                        #111827 54%,#202833 76%,#687383 100%) border-box;
                    background-size:100% 100%,300% 300%;
                    animation:sotdNoSignalShimmer 5.8s linear infinite,
                              sotdNoSignalFloat 3.1s ease-in-out infinite;
                    box-shadow:0 0 0 1px rgba(255,255,255,.92) inset,
                               0 14px 30px rgba(17,24,39,.18),
                               0 0 22px rgba(17,24,39,.30),
                               0 0 38px rgba(104,115,131,.22);
                ">
                  <div aria-hidden="true" style="position:absolute;top:-55%;left:-72%;width:72%;height:210%;
                              pointer-events:none;z-index:0;filter:blur(7px);
                              background:linear-gradient(105deg,transparent 0%,rgba(17,24,39,.13) 25%,
                              rgba(17,24,39,.72) 48%,rgba(255,255,255,.9) 58%,transparent 82%);
                              animation:sotdNoSignalGlow 6s ease-in-out infinite;"></div>
                  <div style="position:absolute;right:-35px;top:-75px;width:205px;height:205px;
                              border-radius:50%;background:radial-gradient(circle,rgba(17,24,39,.18),transparent 70%);
                              pointer-events:none;"></div>
                  <div style="position:relative;z-index:1;text-align:center;font-size:11px;
                              font-weight:900;letter-spacing:3px;color:#202833;margin:0 0 15px;">
                    6THSENSE · VARDAAN
                  </div>
                  <div style="position:relative;z-index:1;font-size:clamp(30px,5vw,42px);
                              line-height:1.1;font-weight:950;letter-spacing:2.2px;
                              margin:13px 0 10px;color:#111827;text-shadow:0 2px 12px rgba(17,24,39,.12);">
                    NO SIGNAL
                  </div>
                  <div style="position:relative;z-index:1;width:74px;height:1px;margin:0 auto 15px;
                              background:linear-gradient(90deg,transparent,#202833,transparent);"></div>
                  <div style="position:relative;z-index:1;font-size:12px;font-weight:900;
                              letter-spacing:1.65px;color:#374151;">
                    WAIT FOR A QUALIFIED SETUP
                  </div>
                  <div style="position:relative;z-index:1;font-size:13px;line-height:1.65;
                              font-weight:600;color:#596273;margin-top:10px;">
                    No Stock of the Day BUY signal is available.
                  </div>
                </div>
                """,
                unsafe_allow_html=True
            )



        symbols = list(dict.fromkeys(
            normalize_stock_symbol(row.get("Stock"))
            for row in rows
            if normalize_stock_symbol(row.get("Stock"))
        ))
        with st.spinner("Preparing Stock of the Day BUY card..."):
            quotes = get_autogreen_live_prices(tuple(symbols))
    except Exception as error:
        st.error(f"Stock of the Day could not be loaded: {error}")
        return

    # This page contains only the Stock of the Day signal, so its metallic
    # black/silver card is the topmost card and controls the page theme.
    st.markdown(
        """
        <style>
        .stApp {
            background:radial-gradient(ellipse at 10% 0%,#DDE2E8 0%,transparent 44%),
                       linear-gradient(135deg,#E7EAEE 0%,#D7DCE2 52%,#E9ECEF 100%) !important;
        }
        [data-testid="stHeader"] { background:rgba(225,229,235,.94) !important; }
        [data-testid="stSidebar"] {
            background:linear-gradient(180deg,#D8DDE4 0%,#EEF0F3 100%) !important;
            border-right:1px solid #929EAC !important;
        }
        h1,h2,h3 { color:#202833 !important; }
        @keyframes stockDayCardShimmer {
            0% { background-position:200% 50%; }
            100% { background-position:-100% 50%; }
        }
        @keyframes stockDayCardFloat {
            0%,100% { transform:translateY(0); }
            50% { transform:translateY(-3px); }
        }
        @keyframes stockDayCardGlow {
            0% { transform:translate3d(-35%,-5%,0) rotate(18deg); opacity:0; }
            18% { opacity:.62; }
            52% { transform:translate3d(115%,3%,0) rotate(18deg); opacity:.42; }
            82% { opacity:.18; }
            100% { transform:translate3d(190%,-4%,0) rotate(18deg); opacity:0; }
        }
        @media (prefers-reduced-motion: reduce) {
            .stock-day-buy-card { animation:none !important; }
        }
        </style>
        """,
        unsafe_allow_html=True
    )

    # Alphabet-based Stock of the Day border and shimmer colours.
    stock_day_palettes = {
        "A": ("#A8D5A2", "#63C96B"), "B": ("#A9DDF2", "#4FC4F2"),
        "C": ("#CBB6EF", "#9869E2"), "D": ("#E8D18A", "#D5A32D"),
        "E": ("#E9A0B4", "#E34F78"), "F": ("#F4B8D0", "#EF68A5"),
        "G": ("#A9CFF5", "#4D9FF0"), "H": ("#C9D0D8", "#8794A5"),
        "I": ("#A8DED4", "#36BDA8"), "J": ("#A9E8E8", "#35C5C5"),
        "K": ("#B8E2C1", "#55BD79"), "L": ("#D5E99B", "#A6CE39"),
        "M": ("#F4C7A1", "#ED9858"), "N": ("#F3B0A8", "#E87868"),
        "O": ("#F2D39A", "#E5AD3D"), "P": ("#D8C4F0", "#A987DF"),
        "Q": ("#BCC8F2", "#8298E8"), "R": ("#E7A0A8", "#D94C60"),
        "S": ("#C6D9B7", "#8EBA68"), "T": ("#A5DDD9", "#42B8B0"),
        "U": ("#D0B9EF", "#9A72D8"), "V": ("#D7B5D9", "#AE70B5"),
        "W": ("#B7DDF0", "#68B9E5"), "X": ("#D5D9DE", "#9AA4B0"),
        "Y": ("#F1E3A0", "#D9C13F"), "Z": ("#B9C5D4", "#71839B"),
    }

    # Match the page heading to the same alphabet-based text colour as the BUY card.
    if rows:
        heading_symbol = normalize_stock_symbol(rows[0].get("Stock", "A"))
        heading_colour = stock_day_palettes.get(heading_symbol[:1].upper(), stock_day_palettes["A"])[1]
    else:
        # With no qualifying stock, match the black text used by the NO SIGNAL card.
        heading_colour = "#202833"
    # Use the first Stock of the Day card's alphabet palette for the full sidebar.
    if rows:
        sidebar_border, sidebar_accent = stock_day_palettes.get(
            heading_symbol[:1].upper(), stock_day_palettes["A"]
        )
        sidebar_soft = {
            "A": "#E7F2E5", "B": "#E5F3F9", "C": "#F0EAF8", "D": "#F8F1DF",
            "E": "#F8E9ED", "F": "#FBEAF1", "G": "#E9F1FB", "H": "#EDF0F3",
            "I": "#E6F3F0", "J": "#E5F5F5", "K": "#E9F4EC", "L": "#F1F6E4",
            "M": "#FBF0E7", "N": "#F9EBE9", "O": "#F8F1E4", "P": "#F1ECF8",
            "Q": "#EBEEF9", "R": "#F8E9EB", "S": "#EEF3E9", "T": "#E7F3F2",
            "U": "#F0EBF8", "V": "#F3EAF3", "W": "#E8F3F8", "X": "#EEF0F2",
            "Y": "#F8F5E5", "Z": "#EAEFF4",
        }.get(heading_symbol[:1].upper(), "#E7F2E5")
        sidebar_text = "#344456"
    else:
        sidebar_border, sidebar_accent, sidebar_soft, sidebar_text = (
            "#8794A5", "#202833", "#E7EAEE", "#344456"
        )
    st.session_state["_vardaan_active_theme"] = {
        "deep": sidebar_text, "primary": heading_colour, "accent": sidebar_border,
        "ink": sidebar_text, "accent_text": sidebar_text,
        "tint": sidebar_soft, "canvas": "#FFFFFF",
        "border": sidebar_border, "soft_text": sidebar_text,
    }
    st.markdown(
        f"""
        <style>
        .stApp {{ --brand-flower-color:{heading_colour}; }}
        h1 {{ color:{heading_colour} !important; }}
        /* Match the complete workspace shell to the first visible Stock of the Day card. */
        .vardaan-welcome {{
            border-color:{sidebar_border}88 !important;
            background:radial-gradient(circle at 88% 12%,rgba(255,255,255,.30),transparent 27%),
                       linear-gradient(115deg,{sidebar_text} 0%,{heading_colour} 52%,{sidebar_border} 100%) !important;
            box-shadow:0 14px 34px {sidebar_border}28,inset 0 1px 0 rgba(255,255,255,.22) !important;
        }}
        .vardaan-kicker {{ color:#FFFFFF !important; }}
        .vardaan-heading {{ color:#FFFFFF !important; }}
        .vardaan-subheading {{ color:rgba(255,255,255,.88) !important; }}
        .vardaan-nav-label {{ color:{sidebar_text} !important; }}
        [data-testid="stMainBlockContainer"] [data-testid="stRadio"] > div[role="radiogroup"] {{
            border-color:{sidebar_border}88 !important;
            background:linear-gradient(135deg,#FFFFFF 0%,{sidebar_soft} 100%) !important;
            box-shadow:0 5px 18px {sidebar_border}18 !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stRadio"] [role="radiogroup"] label p {{
            color:{sidebar_text} !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {{
            border-color:{sidebar_border} !important;
            background:linear-gradient(135deg,{sidebar_text} 0%,{heading_colour} 100%) !important;
            box-shadow:0 5px 13px {sidebar_border}35 !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) p {{
            color:#FFFFFF !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stMetric"] {{
            border-color:{sidebar_border}88 !important;
            background:linear-gradient(145deg,#FFFFFF 0%,{sidebar_soft} 100%) !important;
            box-shadow:0 6px 18px {sidebar_border}18 !important;
        }}
        [data-testid="stMainBlockContainer"] .stButton > button,
        [data-testid="stMainBlockContainer"] .stDownloadButton > button {{
            border-color:{sidebar_border} !important;
            color:{sidebar_text} !important;
            background:linear-gradient(135deg,#FFFFFF 0%,{sidebar_soft} 100%) !important;
        }}
        /* Sidebar follows the current topmost Stock of the Day card palette. */
        [data-testid="stSidebar"] {{
            background:linear-gradient(180deg,{sidebar_soft} 0%,#FFFFFF 100%) !important;
            border-right:1.5px solid {sidebar_border} !important;
            box-shadow:inset -8px 0 24px {sidebar_border}18 !important;
        }}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {{
            color:{sidebar_text} !important;
        }}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] div[style*="border-bottom"] {{
            border-color:{sidebar_border}88 !important;
        }}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] div[style*="border:1px solid"] {{
            border-color:{sidebar_border}99 !important;
            background:linear-gradient(135deg,#FFFFFF 0%,{sidebar_soft} 100%) !important;
        }}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] div[style*="font-size:1.35rem"] {{
            color:{sidebar_accent} !important;
        }}
        [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label {{
            border:1px solid {sidebar_border}88 !important;
            background:linear-gradient(135deg,#FFFFFF 0%,{sidebar_soft} 100%) !important;
            box-shadow:0 2px 8px {sidebar_border}18 !important;
        }}
        [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:hover {{
            border-color:{sidebar_accent} !important;
            background:linear-gradient(110deg,{sidebar_soft} 0%,#FFFFFF 100%) !important;
        }}
        [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {{
            border:1.5px solid {sidebar_accent} !important;
            background:linear-gradient(110deg,{sidebar_soft} 0%,#FFFFFF 100%) !important;
            box-shadow:inset 4px 0 0 {sidebar_accent},0 3px 10px {sidebar_border}28 !important;
        }}
        [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label p {{
            color:{sidebar_text} !important;
        }}
        [data-testid="stSidebar"] .stButton > button {{
            border-color:{sidebar_border} !important;
            color:{sidebar_text} !important;
            background:linear-gradient(135deg,#FFFFFF 0%,{sidebar_soft} 100%) !important;
        }}
        [data-testid="stSidebar"] .stButton > button:hover {{
            border-color:{sidebar_accent} !important;
            background:linear-gradient(110deg,{sidebar_soft} 0%,#FFFFFF 100%) !important;
        }}
        </style>
        """,
        unsafe_allow_html=True
    )

    rendered = 0
    for row in rows:
        symbol = normalize_stock_symbol(row.get("Stock"))
        border_colour, shimmer_colour = stock_day_palettes.get(symbol[:1].upper(), stock_day_palettes["A"])
        quote = quotes.get(symbol, {})
        day_open = quote.get("open")
        day_high = quote.get("high")
        live_price = quote.get("price")
        if not is_next_session_mode and (
            day_open is None or day_open <= 0 or day_high is None or day_high <= 0
        ):
            continue

        if is_next_session_mode:
            # No live quote is required after hours; the card announces the
            # next-session plan using the next session's opening price.
            entry = None
            target1 = None
            target2 = None
            status_text = "NEXT SESSION · BUY CONFIRMATION"
            rank_label = "Stock of the Day- Next Session"
            entry_display = "Open Price"
            target1_label = "TARGET PRICE"
            target1_display = "Open +0.50%"
            target2_html = ""
            grid_columns = 2
        else:
            # Preserve the existing daytime Stock of the Day calculations.
            entry = day_open
            target1 = entry * 1.005
            target2 = entry * 1.01
            if live_price is not None and live_price > target2:
                status_text = "TODAY TARGET HIT · PRICE RUNNING ABOVE TARGET PRICE"
            elif day_high > target2:
                status_text = "TARGET 1 & 2 ACHIEVED FOR THE DAY"
            elif day_high >= target2:
                status_text = "TARGET 2 ACHIEVED"
            elif day_high >= target1:
                status_text = "TARGET 1 ACHIEVED"
            else:
                status_text = "TARGETS PENDING"
            rank_value = ranks.get(symbol)
            rank_text = f"{rank_value:g}" if isinstance(rank_value, (int, float)) else "—"
            rank_label = f"RANK {rank_text}"
            entry_display = "Open Price"
            target1_label = "TARGET PRICE"
            target1_display = "Open +0.50%"
            target2_html = ""
            grid_columns = 2

        card_html = f"""
        <div class="stock-day-buy-card" style="
            position:relative;overflow:hidden;isolation:isolate;
            border:2px solid transparent;border-radius:21px;
            padding:23px 23px 22px;margin:12px 0 18px;color:#253047;
            background:
                linear-gradient(135deg,#FFFFFF 0%,#FFFFFF 48%,#FFFFFF 100%) padding-box,
                linear-gradient(110deg,{border_colour} 0%,{shimmer_colour} 24%,#FFFFFF 38%,
                                {shimmer_colour} 54%,{border_colour} 76%,{shimmer_colour} 100%) border-box;
            background-size:100% 100%,300% 300%;
            animation:stockDayCardShimmer 5.8s linear infinite,
                      stockDayCardFloat 3.1s ease-in-out infinite;
            box-shadow:0 0 0 1px rgba(255,255,255,.92) inset,
                       0 14px 30px {shimmer_colour}30,
                       0 0 22px {shimmer_colour}88,
                       0 0 38px {shimmer_colour}55;
        ">
          <div aria-hidden="true" style="position:absolute;top:-55%;left:-72%;width:72%;height:210%;
                      pointer-events:none;z-index:0;filter:blur(7px);
                      background:linear-gradient(105deg,transparent 0%,{shimmer_colour}22 25%,
                      {shimmer_colour}CC 48%,rgba(255,255,255,.72) 58%,transparent 82%);
                      animation:stockDayCardGlow 6s ease-in-out infinite;"></div>
          <div style="position:absolute;right:-35px;top:-75px;width:205px;height:205px;
                      border-radius:50%;background:radial-gradient(circle,{shimmer_colour}66,transparent 70%);
                      pointer-events:none;"></div>
          <div style="position:relative;z-index:1;text-align:center;font-size:11px;
                      font-weight:900;letter-spacing:3px;
                      color:{shimmer_colour};margin:0 0 15px;">
            6THSENSE · VARDAAN
          </div>
          <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;
                      position:relative;z-index:1;">
            <div style="font-size:1.78rem;line-height:1.15;font-weight:950;letter-spacing:.7px;
                        color:{shimmer_colour};overflow-wrap:anywhere;">{html.escape(symbol)}</div>
            <div style="font-size:.72rem;font-weight:950;letter-spacing:1.15px;padding:8px 12px;
                        border:1px solid {border_colour};border-radius:999px;color:{shimmer_colour};
                        background:linear-gradient(135deg,#F1F8EA,#FFF9E8);white-space:nowrap;">
              {"BUY CONFIRMATION" if is_next_session_mode else "BUY SIGNAL"}
            </div>
          </div>
          <div style="font-size:.72rem;font-weight:900;letter-spacing:1.25px;color:#C5CFDC;
                      margin-top:9px;position:relative;z-index:1;color:{shimmer_colour};">{rank_label}</div>
          <div style="height:1px;background:linear-gradient(90deg,transparent,#C69B43,
                      rgba(255,236,184,.95),#C69B43,transparent);margin:19px 0 17px;
                      position:relative;z-index:1;"></div>
          <div style="display:grid;grid-template-columns:repeat({grid_columns},minmax(0,1fr));
                      align-items:center;gap:10px;position:relative;z-index:1;">
            <div style="min-width:0;">
              <div style="font-size:.66rem;font-weight:850;letter-spacing:.8px;color:{shimmer_colour};">ENTRY PRICE</div>
              <div style="font-size:1.25rem;line-height:1.25;font-weight:950;color:{shimmer_colour};
                          margin-top:7px;white-space:nowrap;">{entry_display}</div>
            </div>
            <div style="min-width:0;">
              <div style="font-size:.66rem;font-weight:850;letter-spacing:.8px;color:{shimmer_colour};">{target1_label}</div>
              <div style="font-size:1.25rem;line-height:1.25;font-weight:950;color:{shimmer_colour};
                          margin-top:7px;white-space:nowrap;">{target1_display}</div>
            </div>
{target2_html}
          </div>
          <div style="position:relative;z-index:1;margin-top:18px;padding:10px 12px;
                      border:1px solid {border_colour};border-radius:11px;
                      background:#FFFFFF;text-align:center;
                      background-clip:padding-box;
                      color:{shimmer_colour};font-size:.72rem;font-weight:950;letter-spacing:.8px;">
            {html.escape(status_text)}
          </div>
        </div>
        """
        st.markdown(card_html, unsafe_allow_html=True)
        rendered += 1

    # Do not show a separate message when live price data is unavailable.

    # Match MORE DETAILS text and its border to the Stock of the Day card palette.
    if rendered > 0:
        details_symbol = normalize_stock_symbol(rows[0].get("Stock", "A"))
        details_border, details_shimmer = stock_day_palettes.get(details_symbol[:1].upper(), stock_day_palettes["A"])
        st.markdown(
            f"""
            <style>
            @keyframes sotdDetailsBorderOnlyFlow {{
                0% {{ background-position:0% 50%; }}
                100% {{ background-position:300% 50%; }}
            }}
            div[data-testid="stExpander"] {{
                background:linear-gradient(135deg,#FFFFFF 0%,#FFFFFF 48%,#FFFFFF 100%) padding-box,
                           linear-gradient(110deg,{details_border} 0%,{details_shimmer} 24%,#FFFFFF 38%,
                                           {details_shimmer} 54%,{details_border} 76%,{details_shimmer} 100%) border-box !important;
                border:2px solid transparent !important;
                border-radius:14px !important;
                box-shadow:0 8px 22px {details_shimmer}30,0 0 18px {details_shimmer}35,
                           inset 0 1px 0 rgba(255,255,255,.95);
                overflow:hidden;
                background-size:100% 100%,300% 300% !important;
                animation:sotdDetailsBorderOnlyFlow 7s linear infinite !important;
            }}
            div[data-testid="stExpander"] summary {{
                background:none !important;
                color:{details_shimmer} !important;
                font-weight:950 !important;
                letter-spacing:1.2px;
                padding:12px 16px !important;
            }}
            div[data-testid="stExpander"] summary:hover {{
                background:{details_shimmer}12 !important;
            }}
            div[data-testid="stExpander"] [data-testid="stExpanderDetails"] {{
                background:#FFFFFF;
                border-top:1px solid {details_shimmer}88;
                color:{details_shimmer};
                padding:12px 16px 16px;
            }}
            div[data-testid="stExpander"] [data-testid="stMarkdownContainer"] p,
            div[data-testid="stExpander"] [data-testid="stMarkdownContainer"] li {{
                color:{details_shimmer} !important;
            }}
            div[data-testid="stExpander"] [data-testid="stMarkdownContainer"] strong {{
                color:{details_shimmer} !important;
            }}
            </style>
            """,
            unsafe_allow_html=True
        )
        with st.expander("MORE DETAILS", expanded=False):
            # Present selected stock metrics in a compact black/silver data panel.
            if rows:
                table_headers = list(rows[0].keys())
            core_columns = [column for column in ("O2H 1", "O2H 2", "16< D-B / Avg.4") if column in table_headers]
            o2l_columns = [column for column in table_headers if column == "Sum O2L.10" or re.match(r"^O2L\.[1-4](?:\s|$)", column)]
            change_columns = [column for column in table_headers if column.startswith("%Chg.")]

            def metric_tiles(row, columns):
                return "".join(
                    f'<div class="sotd-metric-tile"><div class="sotd-metric-label">{html.escape(str(column))}</div>'
                    f'<div class="sotd-metric-value">{html.escape("" if row.get(column) is None else str(row.get(column)))}</div></div>'
                    for column in columns
                )

            stock_panels = []
            for row in rows:
                raw_symbol = normalize_stock_symbol(row.get("Stock", "STOCK"))
                symbol = html.escape(raw_symbol)
                panel_border, panel_shimmer = stock_day_palettes.get(raw_symbol[:1].upper(), stock_day_palettes["A"])
                groups = []
                for heading, columns, css_class in (
                    ("CORE READINGS", core_columns, "core"),
                    ("O2L HISTORY", o2l_columns, "history"),
                    ("% CHANGE HISTORY", change_columns, "change"),
                ):
                    if columns:
                        groups.append(
                            f'<section class="sotd-metric-group {css_class}">'
                            f'<div class="sotd-group-heading">{heading}</div>'
                            f'<div class="sotd-metric-grid">{metric_tiles(row, columns)}</div></section>'
                        )
                stock_panels.append(
                    f'<article class="sotd-stock-panel" style="--sotd-border:{panel_border};--sotd-shimmer:{panel_shimmer};--sotd-text:{panel_shimmer};background:linear-gradient(135deg,#FFFFFF 0%,#FFFFFF 48%,#FFFFFF 100%) padding-box,linear-gradient(110deg,{panel_border} 0%,{panel_shimmer} 24%,#FFFFFF 38%,{panel_shimmer} 54%,{panel_border} 76%,{panel_shimmer} 100%) border-box;">'
                    f'<div aria-hidden="true" class="sotd-static-glow" style="background:radial-gradient(circle,{panel_shimmer}45,transparent 72%);"></div><div class="sotd-stock-panel-content"><div class="sotd-stock-panel-head">'
                    f'<span class="sotd-stock-symbol" style="color:{panel_shimmer};">{symbol}</span>'
                    f'<span class="sotd-stock-tag" style="color:{panel_shimmer};">STOCK OF THE DAY</span></div>'
                    f'{"".join(groups)}</div></article>'
                )

            table_symbol = normalize_stock_symbol(rows[0].get("Stock", "STOCK")) if rows else "STOCK"
            table_border, table_shimmer = stock_day_palettes.get(table_symbol[:1].upper(), stock_day_palettes["A"])
            st.markdown(
                f"""
                <div class="sotd-table-heading" style="--sotd-table-border:{table_border};--sotd-table-shimmer:{table_shimmer};background:linear-gradient(135deg,#FFFFFF 0%,#FFFFFF 48%,#FFFFFF 100%) padding-box,linear-gradient(110deg,{table_border} 0%,{table_shimmer} 24%,#FFFFFF 38%,{table_shimmer} 54%,{table_border} 76%,{table_shimmer} 100%) border-box;">
                  <div>
                    <div class="sotd-table-title">STOCK DATA</div>
                    <div class="sotd-table-subtitle">All qualifying readings · grouped for quick review</div>
                  </div>
                  <div class="sotd-table-count">{len(rows)} STOCK{"S" if len(rows) != 1 else ""}</div>
                </div>
                <style>
                @keyframes sotdBorderOnlyFlow {{
                    0% {{ background-position:0% 50%; }}
                    100% {{ background-position:300% 50%; }}
                }}
                .sotd-table-heading,
                .sotd-stock-panel {{
                    background-size:100% 100%,300% 300% !important;
                    animation:sotdBorderOnlyFlow 7s linear infinite !important;
                }}
                .sotd-table-heading {{
                    position:relative;overflow:hidden;isolation:isolate;
                    display:flex;align-items:center;justify-content:space-between;gap:12px;
                    margin:18px 0 12px;padding:14px 16px;border:2px solid transparent;
                    border-radius:18px;background-clip:padding-box;
                    box-shadow:0 0 0 1px rgba(255,255,255,.92) inset,
                               0 14px 30px var(--sotd-table-shimmer)30,
                               0 0 22px var(--sotd-table-shimmer)55,
                               0 0 34px var(--sotd-table-shimmer)30;
                }}
                .sotd-table-title {{position:relative;z-index:1;color:var(--sotd-table-shimmer);font-size:.86rem;font-weight:950;letter-spacing:1.65px;}}
                .sotd-table-subtitle {{position:relative;z-index:1;color:var(--sotd-table-shimmer);font-size:.72rem;font-weight:600;margin-top:4px;}}
                .sotd-table-count {{position:relative;z-index:1;flex:0 0 auto;padding:6px 10px;border-radius:999px;
                    border:1px solid var(--sotd-table-border);background:#FFFFFF;
                    color:var(--sotd-table-shimmer);font-size:.65rem;font-weight:900;letter-spacing:.8px;}}
                .sotd-stock-panel {{position:relative;isolation:isolate;overflow:hidden;margin:0 0 16px;padding:15px;
                    border:2px solid transparent;border-radius:19px;background-clip:padding-box;
                    box-shadow:0 0 0 1px rgba(255,255,255,.92) inset,
                               0 14px 30px var(--sotd-shimmer)30,
                               0 0 22px var(--sotd-shimmer)66,
                               0 0 36px var(--sotd-shimmer)40;}}
                .sotd-static-glow {{position:absolute;right:-38px;top:-76px;width:190px;height:190px;
                    border-radius:50%;pointer-events:none;z-index:0;}}
                .sotd-stock-panel-content {{position:relative;z-index:1;}}
                .sotd-stock-panel-head {{display:flex;align-items:center;justify-content:space-between;gap:10px;
                    padding:0 2px 10px;border-bottom:1px solid var(--sotd-border);margin-bottom:12px;}}
                .sotd-stock-symbol {{color:var(--sotd-text,#76539A);font-size:1rem;font-weight:950;letter-spacing:.8px;}}
                .sotd-stock-tag {{color:var(--sotd-text,#76539A);font-size:.58rem;font-weight:900;letter-spacing:1px;
                    padding:5px 8px;border:1px solid var(--sotd-border,#D5B66D);border-radius:20px;background:#FFFFFF;}}
                .sotd-metric-group {{margin-top:9px;}}
                .sotd-group-heading {{color:var(--sotd-text,#76539A);font-size:.68rem;font-weight:950;letter-spacing:1.25px;
                    margin:0 0 7px 2px;}}
                .sotd-metric-grid {{display:grid;grid-template-columns:repeat(auto-fit,minmax(92px,1fr));gap:7px;}}
                .sotd-metric-tile {{min-width:0;padding:9px 8px;border:1px solid var(--sotd-border);
                    border-radius:10px;background:linear-gradient(135deg,#FFFFFF 0%,#FFFFFF 72%,var(--sotd-border)18);}}
                .sotd-metric-label {{color:var(--sotd-text,#806C48);font-size:.66rem;font-weight:850;line-height:1.3;
                    overflow-wrap:anywhere;}}
                .sotd-metric-value {{color:var(--sotd-text,#24466F);font-size:.95rem;font-weight:900;font-variant-numeric:tabular-nums;
                    margin-top:5px;overflow-wrap:anywhere;}}
                .sotd-metric-group.history .sotd-metric-tile {{background:#FFFFFF;}}
                .sotd-metric-group.change .sotd-metric-value {{color:var(--sotd-text,#21835B);}}
                @media(max-width:640px) {{
                    .sotd-table-heading {{padding:11px 12px;}}
                    .sotd-table-subtitle {{font-size:.64rem;}}
                    .sotd-stock-panel {{padding:11px;}}
                    .sotd-metric-grid {{grid-template-columns:repeat(auto-fit,minmax(82px,1fr));gap:6px;}}
                    .sotd-metric-tile {{padding:7px 5px;}}
                    .sotd-metric-label {{font-size:.61rem;}}
                    .sotd-metric-value {{font-size:.84rem;}}
                }}
                </style>
                {''.join(stock_panels)}
                """,
                unsafe_allow_html=True
            )

    if not rows:
        st.markdown(
            """
            <style>
            @keyframes sotdThresholdBorderFlow {
                0% { background-position:0% 50%; }
                100% { background-position:300% 50%; }
            }
            div[data-testid="stExpander"] {
                background:linear-gradient(135deg,#FFFFFF 0%,#FFFFFF 48%,#FFFFFF 100%) padding-box,
                           linear-gradient(110deg,#202833 0%,#687383 24%,#FFFFFF 38%,
                                           #111827 54%,#202833 76%,#687383 100%) border-box !important;
                border:2px solid transparent !important;
                border-radius:14px !important;
                box-shadow:0 8px 22px rgba(17,24,39,.18),0 0 18px rgba(32,40,51,.25),
                           inset 0 1px 0 rgba(255,255,255,.95);
                overflow:hidden;
                background-size:100% 100%,300% 300% !important;
                animation:sotdThresholdBorderFlow 7s linear infinite !important;
            }
            div[data-testid="stExpander"] summary {
                background:none !important;
                color:#202833 !important;
                font-weight:950 !important;
                letter-spacing:1.2px;
                padding:12px 16px !important;
            }
            div[data-testid="stExpander"] summary:hover {
                background:rgba(32,40,51,.08) !important;
            }
            div[data-testid="stExpander"] [data-testid="stExpanderDetails"] {
                background:#FFFFFF;
                border-top:1px solid #687383;
                color:#202833;
                padding:12px 16px 16px;
            }
            div[data-testid="stExpander"] label,
            div[data-testid="stExpander"] label p,
            div[data-testid="stExpander"] [data-testid="stMarkdownContainer"],
            div[data-testid="stExpander"] [data-testid="stMarkdownContainer"] p,
            div[data-testid="stExpander"] [data-testid="stTickBar"] div,
            div[data-testid="stExpander"] [data-testid="stThumbValue"],
            div[data-testid="stExpander"] [role="slider"] {
                color:#000000 !important;
            }
            div[data-testid="stExpander"] [data-baseweb="slider"] div[role="slider"] {
                background-color:#000000 !important;
                border-color:#000000 !important;
            }
            div[data-testid="stExpander"] [data-baseweb="slider"] div[data-testid="track"],
            div[data-testid="stExpander"] [data-baseweb="slider"] div[data-testid="track"] > div {
                background-color:#000000 !important;
            }
            div[data-testid="stExpander"] [data-baseweb="slider"] div[aria-hidden="true"] {
                border-color:#000000 !important;
            }
            </style>
            """,
            unsafe_allow_html=True
        )
        with st.expander("THRESHOLD FREQUENCY", expanded=False):
            st.markdown(
                '<div style="font-weight:850;color:var(--text-color);">Find Next Stock at Your Own Risk</div>',
                unsafe_allow_html=True
            )
            # Restore the standard slider, keeping the permitted range -4.00 to -1.00.
            threshold_options = [-4.0, -3.5, -3.0, -2.5, -2.0, -1.5, -1.0]
            db_threshold = max(-4.0, min(-1.0, float(db_threshold)))
            saved_threshold = st.session_state.get(
                "stock_day_db_threshold_radio",
                st.session_state.get(
                    "stock_day_db_threshold_slider_v2",
                    st.session_state.get("stock_day_db_threshold_slider", -2.0)
                )
            )
            try:
                saved_threshold = max(-4.0, min(-1.0, float(saved_threshold)))
            except (TypeError, ValueError):
                saved_threshold = -2.0
            saved_threshold = round(round((saved_threshold + 4.0) / 0.5) * 0.5 - 4.0, 2)
            # Count stocks at every level from the complete -1.00 eligible set.
            # Each lower threshold is a stricter subset; all other mandatory conditions stay applied.
            threshold_base_rows = load_stock_of_the_day_rows(-1.0)
            threshold_counts = {
                option: sum(
                    1 for stock in threshold_base_rows
                    if float(stock.get("16< D-B / Avg.4", 9999)) <= option
                )
                for option in threshold_options
            }
            selected_db_threshold = st.slider(
                "D-B threshold",
                min_value=-4.0,
                max_value=-1.0,
                value=saved_threshold,
                step=0.5,
                format="%.2f",
                key="stock_day_db_threshold_slider_v2",
                help="Move the slider from -4.00 to -1.00. Stock counts update for the selected threshold."
            )
            selected_db_threshold = max(-4.0, min(-1.0, float(selected_db_threshold)))
            st.session_state["stock_day_db_threshold_value"] = selected_db_threshold
    

def is_stock_of_day_next_session_window():
    """Return True from 5:00 PM until 9:00 AM the next day, India time."""
    current_time = datetime.now(ZoneInfo("Asia/Kolkata")).time()
    return current_time >= datetime.strptime("17:00", "%H:%M").time() or current_time < datetime.strptime("09:00", "%H:%M").time()


def is_white_font_color(color):
    """Recognise explicit white font colours in common Excel encodings."""
    if color is None:
        return False
    if color.type == "rgb":
        return str(color.rgb or "").upper()[-6:] == "FFFFFF"
    if color.type == "indexed":
        # Excel's standard indexed palette uses 1 and 9 for white.
        return color.indexed in (1, 9)
    if color.type == "theme":
        # Theme 0 is Light 1 (white) in the standard Office theme.
        return color.theme == 0 and float(color.tint or 0) == 0
    return False


def get_white_font_master_column_a_symbols(workbook_bytes):
    """Collect every stock with an explicitly white font in AutoGreen Column A."""
    workbook = load_workbook(io.BytesIO(workbook_bytes), data_only=True, read_only=False)
    try:
        if "AutoGreen" not in workbook.sheetnames:
            return []

        ws = workbook["AutoGreen"]
        selected_symbols = []
        ignored_labels = {
            "SYMBOL", "STOCK", "STOCKNAME", "STOCK_NAME", "NAME",
            "SCRIP", "NSE", "TICKER", "COMPANY",
        }

        for row_number in range(1, (ws.max_row or 0) + 1):
            cell = ws.cell(row=row_number, column=1)
            if not isinstance(cell.value, str):
                continue

            symbol = normalize_stock_symbol(cell.value)
            if not symbol or symbol in ignored_labels or len(symbol) > 30:
                continue

            if is_white_font_color(cell.font.color):
                selected_symbols.append(symbol)

        return list(dict.fromkeys(selected_symbols))
    finally:
        workbook.close()


def _excel_font_color_rgb(color, workbook=None):
    """Resolve RGB, indexed, and workbook-theme Excel font colours to RGB."""
    if color is None:
        return None
    if color.type == "rgb":
        raw = str(color.rgb or "").upper()[-6:]
        return raw if len(raw) == 6 else None
    if color.type == "indexed":
        try:
            from openpyxl.styles.colors import COLOR_INDEX
            raw = str(COLOR_INDEX[int(color.indexed)]).upper()[-6:]
            return raw if len(raw) == 6 else None
        except Exception:
            return None
    if color.type == "theme" and workbook is not None:
        try:
            from xml.etree import ElementTree as ET
            import colorsys
            root = ET.fromstring(workbook.loaded_theme)
            ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
            scheme = root.find(".//" + ns + "clrScheme")
            theme_names = ["lt1", "dk1", "lt2", "dk2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink"]
            index = int(color.theme)
            if scheme is None or index < 0 or index >= len(theme_names):
                return None
            entry = scheme.find(ns + theme_names[index])
            if entry is None or len(entry) == 0:
                return None
            node = entry[0]
            raw = (node.attrib.get("lastClr") or node.attrib.get("val") or "").upper()[-6:]
            if len(raw) != 6:
                return None
            rgb = [int(raw[i:i + 2], 16) / 255 for i in (0, 2, 4)]
            tint = float(color.tint or 0)
            if tint:
                hue, lightness, saturation = colorsys.rgb_to_hls(*rgb)
                lightness = lightness * (1 + tint) if tint < 0 else lightness * (1 - tint) + tint
                rgb = colorsys.hls_to_rgb(hue, max(0, min(1, lightness)), saturation)
                raw = "".join(f"{round(channel * 255):02X}" for channel in rgb)
            return raw
        except Exception:
            return None
    return None


def is_white_font_color(color, workbook=None):
    """Recognise white Excel font colours, including theme and indexed colours."""
    raw = _excel_font_color_rgb(color, workbook)
    if raw:
        try:
            red, green, blue = (int(raw[i:i + 2], 16) for i in (0, 2, 4))
            return red >= 235 and green >= 235 and blue >= 235
        except ValueError:
            return False
    return color is not None and color.type == "indexed" and color.indexed == 9


@st.cache_data(ttl=60, max_entries=2, show_spinner=False)
def get_trstar_white_font_symbols(workbook_bytes):
    """Read white-font stock symbols from AutoGreen column A."""
    if not workbook_bytes:
        return []
    workbook = load_workbook(
        io.BytesIO(workbook_bytes),
        data_only=False,
        read_only=False,
    )
    try:
        ws = next(
            (sheet for sheet in workbook.worksheets
             if sheet.title.strip().casefold() == "autogreen"),
            None,
        )
        if ws is None:
            return []

        ignored_labels = {
            "SYMBOL", "STOCK", "STOCKNAME", "STOCK_NAME", "NAME",
            "SCRIP", "NSE", "TICKER", "COMPANY",
        }
        white_symbols = []
        for row_number in range(1, (ws.max_row or 0) + 1):
            cell = ws.cell(row=row_number, column=1)
            if not isinstance(cell.value, str):
                continue
            symbol = normalize_stock_symbol(cell.value)
            if not symbol or symbol in ignored_labels or len(symbol) > 30:
                continue
            if is_white_font_color(cell.font.color, workbook):
                white_symbols.append(symbol)
        return list(dict.fromkeys(white_symbols))
    finally:
        workbook.close()


@st.cache_data(ttl=60, max_entries=1, show_spinner=False)
def get_cached_header_master_bytes():
    """Fetch a fresh-enough Master workbook for Stock of the Day and its mirrored sidebar.

    Do not call get_master() here: that general-purpose helper caches the Vardaan
    workbook for 15 minutes, which delays recognition of updated Excel font colours.
    """
    workbook_bytes = admin.storage.from_(BUCKET).download(MASTER_FILE)
    if not workbook_bytes:
        raise RuntimeError("Supabase Storage returned an empty Master workbook.")
    return workbook_bytes


@st.cache_data(ttl=60, max_entries=2, show_spinner=False)
def get_header_font_signal_symbols(workbook_bytes):
    """Use exactly the same font-colour reader as the Stock of the Day dashboard."""
    return get_stock_day_font_signal_symbols(workbook_bytes)


def render_compact_header_signal_deck(cards):
    """Render a compact, TR-style alphabet-coloured Buy-first/Sell-second flip deck."""
    if not cards:
        return

    cards_json = json.dumps(cards, ensure_ascii=False).replace("</", "<\\/")
    component_html = r"""
<!doctype html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
* { box-sizing:border-box; }
html,body { margin:0; padding:0; overflow:hidden; background:transparent; font-family:Arial,sans-serif; }
.deck { width:100%; height:53px; padding:0; perspective:700px; }
.signal-card {
  width:100%; height:51px; overflow:hidden; position:relative;
  border:2px solid var(--base); border-radius:11px;
  background:linear-gradient(135deg,var(--light) 0%,var(--lighter) 52%,var(--soft) 100%);
  box-shadow:0 2px 8px rgba(25,35,50,.14), inset 0 1px 0 rgba(255,255,255,.8);
  padding:2px 5px; color:#263342;
  transition:transform .28s ease, opacity .18s ease;
  transform-style:preserve-3d;
}
.signal-card::after {
  content:""; position:absolute; inset:-40% -65%; pointer-events:none;
  background:linear-gradient(110deg,transparent 40%,rgba(255,255,255,.58) 49%,transparent 58%);
  transform:translateX(-70%) rotate(12deg);
  animation:headerCardSweep 4.2s ease-in-out infinite;
}
@keyframes headerCardSweep {
  0%,12% { transform:translateX(-70%) rotate(12deg); opacity:0; }
  42% { opacity:.72; }
  78%,100% { transform:translateX(70%) rotate(12deg); opacity:0; }
}
.signal-card.turn { transform:rotateY(78deg) scale(.97); opacity:.45; }
.topline { display:flex; align-items:center; gap:4px; min-width:0; height:13px; position:relative; z-index:1; }
.flower { width:18px; height:11px; flex:0 0 18px; overflow:visible; }
.brand { font-size:6px; line-height:1; font-weight:900; letter-spacing:.35px; white-space:nowrap; overflow:hidden; text-overflow:clip; }
.stockline { display:flex; align-items:center; justify-content:space-between; gap:4px; margin-top:1px; position:relative; z-index:1; min-width:0; }
.symbol { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:9px; line-height:1.05; font-weight:950; letter-spacing:.1px; color:#243247; }
.signal-pill {
  flex:0 0 auto; border:1px solid var(--base); border-radius:999px;
  padding:2px 4px; font-size:6px; line-height:1; font-weight:950;
  letter-spacing:.25px; color:#263342; background:rgba(255,255,255,.58);
  white-space:nowrap; cursor:pointer; font-family:inherit;
}
.price-row { display:flex; justify-content:space-between; gap:3px; margin-top:2px; position:relative; z-index:1; }
.price-cell { min-width:0; width:50%; }
.price-label { font-size:5.5px; line-height:1; letter-spacing:.25px; font-weight:850; color:#526174; white-space:nowrap; }
.price-value { font-size:7px; line-height:1.08; font-weight:950; color:#243247; white-space:nowrap; margin-top:1px; }
</style>
</head>
<body>
<div class="deck">
  <div class="signal-card" id="signalCard">
    <div class="topline">
      <svg class="flower" viewBox="0 0 120 72" aria-hidden="true">
        <defs><linearGradient id="headerFlowerShimmer" x1="-100%" y1="0%" x2="0%" y2="0%">
          <stop id="flowerStop1" offset="0%" stop-color="#1769AA"/>
          <stop id="flowerStop2" offset="38%" stop-color="#1769AA"/>
          <stop offset="50%" stop-color="#FFFFFF"/>
          <stop id="flowerStop3" offset="62%" stop-color="#1769AA"/>
          <stop id="flowerStop4" offset="100%" stop-color="#1769AA"/>
          <animate attributeName="x1" values="-100%;100%;-100%" dur="4.2s" repeatCount="indefinite"/>
          <animate attributeName="x2" values="0%;200%;0%" dur="4.2s" repeatCount="indefinite"/>
        </linearGradient></defs>
        <g fill="none" stroke="url(#headerFlowerShimmer)" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M60 58 C43 43 43 24 60 8 C77 24 77 43 60 58Z"/>
          <path d="M55 58 C34 51 22 35 27 20 C43 26 54 40 55 58Z"/>
          <path d="M65 58 C86 51 98 35 93 20 C77 26 66 40 65 58Z"/>
          <path d="M49 59 C30 60 16 52 10 40 C28 38 43 45 49 59Z"/>
          <path d="M71 59 C90 60 104 52 110 40 C92 38 77 45 71 59Z"/>
          <path d="M34 64 Q60 69 86 64"/>
        </g>
      </svg>
      <div class="brand">6THSENSE-VARDAAN</div>
    </div>
    <div class="stockline">
      <div class="symbol" id="stockSymbol">—</div>
      <button class="signal-pill" id="signalPill" type="button">BUY SIGNAL</button>
    </div>
    <div class="price-row">
      <div class="price-cell">
        <div class="price-label">ENTRY PRICE</div>
        <div class="price-value" id="entryPrice">—</div>
      </div>
      <div class="price-cell">
        <div class="price-label">TARGET PRICE</div>
        <div class="price-value" id="targetPrice">—</div>
      </div>
    </div>
  </div>
</div>
<script>
const cards = __CARDS__;
let cardIndex = 0;
const cardEl = document.getElementById("signalCard");
const symbolEl = document.getElementById("stockSymbol");
const pillEl = document.getElementById("signalPill");
const entryEl = document.getElementById("entryPrice");
const targetEl = document.getElementById("targetPrice");
const flowerStops = ["flowerStop1","flowerStop2","flowerStop3","flowerStop4"].map(id => document.getElementById(id));
function mixWithWhite(hex, amount) {
  const raw = hex.replace("#","");
  const rgb = [0,2,4].map(i => parseInt(raw.slice(i,i+2),16));
  return "#" + rgb.map(v => Math.round(v + (255-v)*amount).toString(16).padStart(2,"0")).join("");
}
function formatPrice(value) {
  return "₹" + Number(value).toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2});
}
function renderCard() {
  const item = cards[cardIndex];
  const base = item.base;
  cardEl.style.setProperty("--base",base);
  cardEl.style.setProperty("--light",mixWithWhite(base,.35));
  cardEl.style.setProperty("--lighter",mixWithWhite(base,.45));
  cardEl.style.setProperty("--soft",mixWithWhite(base,.25));
  flowerStops.forEach(stop => stop.setAttribute("stop-color",base));
  symbolEl.textContent = item.symbol;
  if (item.manual) {
    pillEl.textContent = item.achieved ? "TARGET ACHIEVED" : (item.side === "BUY" ? "BUY SIGNAL" : "SELL SIGNAL");
    entryEl.textContent = item.achieved ? "" : (item.entry ? formatPrice(item.entry) : "Add manually");
    targetEl.textContent = item.achieved ? "TARGET ACHIEVED" : (item.target ? formatPrice(item.target) : "Add manually");
  } else {
    pillEl.textContent = (item.side === "BUY" ? "BUY SIGNAL" : "SELL SIGNAL") + (item.next_session ? " · NEXT SESSION" : "");
    entryEl.textContent = "Open Price";
    targetEl.textContent = item.achieved ? "Target Hit" : (item.side === "BUY" ? "Open +0.50%" : "Open -0.50%");
  }
}
renderCard();
pillEl.addEventListener("click", () => {
  if (cards.length < 2) return;
  cardEl.classList.add("turn");
  window.setTimeout(() => {
    cardIndex = (cardIndex + 1) % cards.length;
    renderCard();
    cardEl.classList.remove("turn");
  },180);
});
</script>
</body>
</html>
"""
    component_html = component_html.replace("__CARDS__", cards_json)
    components.html(component_html, height=55, scrolling=False)



STOCK_DAY_MANUAL_PATH = "stock_day_manual_entries.json"

def load_stock_day_manual_entries():
    """Load permanent custom Stock of the Day signals."""
    try:
        raw = admin.storage.from_(BUCKET).download(STOCK_DAY_MANUAL_PATH)
        return json.loads(raw.decode("utf-8")) if raw else []
    except Exception:
        return []


def save_stock_day_manual_entries(entries):
    """Persist manual Stock of the Day signals independently of Master Excel."""
    payload = json.dumps(entries, ensure_ascii=False, indent=2).encode("utf-8")
    admin.storage.from_(BUCKET).upload(
            STOCK_DAY_MANUAL_PATH, payload,
            {"content-type":"application/json", "upsert":"true"}
        )


def stock_day_manual_key(symbol, side):
    return normalize_stock_symbol(symbol) + "|" + str(side).upper()


def get_stock_day_manual_record(symbol, side, entries=None):
    entries = load_stock_day_manual_entries() if entries is None else entries
    key = stock_day_manual_key(symbol, side)
    return next((item for item in entries
                 if stock_day_manual_key(item.get("symbol"), item.get("side")) == key), None)


def _stock_day_manual_price(symbol, side, field):
    """Return a positive permanent manual Stock of the Day price."""
    key = f"stock_day_manual_{field}_{side}_{normalize_stock_symbol(symbol)}"
    value = st.session_state.get(key, None)
    if value in (None, ""):
        record = get_stock_day_manual_record(symbol, side)
        value = record.get(field) if record else None
    try:
        number = float(value or 0)
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None


def upsert_stock_day_manual_record(symbol, side, entry, target, achieved=None, reset_achieved=False):
    """Create/update a persistent manual signal; optionally start a fresh target cycle."""
    symbol = normalize_stock_symbol(symbol)
    side = str(side or "").upper()
    if not symbol or side not in ("BUY", "SELL"):
        raise ValueError("Enter a stock name and choose Buy or Sell.")
    entries = load_stock_day_manual_entries()
    key = stock_day_manual_key(symbol, side)
    record = next((item for item in entries
                   if stock_day_manual_key(item.get("symbol"), item.get("side")) == key), None)
    if record is None:
        record = {"symbol":symbol, "side":side, "entry":None, "target":None, "achieved":False}
        entries.append(record)
    record.update({"symbol":symbol, "side":side,
                   "entry":float(entry) if entry and float(entry)>0 else None,
                   "target":float(target) if target and float(target)>0 else None})
    if reset_achieved:
        record["achieved"] = False
    elif achieved is not None:
        record["achieved"] = bool(record.get("achieved") or achieved)
    save_stock_day_manual_entries(entries)
    return record


def _stock_day_format_manual_price(value):
    """Format a manual price or show the manual-entry prompt."""
    try:
        number = float(value)
        if number > 0:
            return "₹{:,.2f}".format(number)
    except (TypeError, ValueError):
        pass
    return "Add manually"


def _stock_day_target_was_achieved(quote, side, target_price):
    """Check the current NSE session High/Low against the Open-based target."""
    if not isinstance(quote, dict) or target_price is None:
        return False
    try:
        session_extreme = float(quote.get("high" if side == "BUY" else "low"))
        return session_extreme >= float(target_price) if side == "BUY" else session_extreme <= float(target_price)
    except (TypeError, ValueError):
        return False


def _stock_day_market_is_open():
    """Return whether the NSE cash market is currently in its weekday trading window."""
    market_now = datetime.now(ZoneInfo("Asia/Kolkata"))
    market_minutes = market_now.hour * 60 + market_now.minute
    return market_now.weekday() < 5 and 9 * 60 + 15 <= market_minutes <= 15 * 60 + 30


def build_compact_header_signal_cards(workbook_bytes):
    """Build original automatic green/red font cards plus separate permanent manual cards."""
    # Manual entries must remain available even if the Master workbook/font scan fails.
    try:
        buy_symbols, sell_symbols = get_header_font_signal_symbols(workbook_bytes)
    except Exception:
        buy_symbols, sell_symbols = [], []
    permanent_entries = load_stock_day_manual_entries()
    manual_symbols = [
        normalize_stock_symbol(item.get("symbol"))
        for item in permanent_entries
        if normalize_stock_symbol(item.get("symbol"))
    ]
    ordered_symbols = list(dict.fromkeys(buy_symbols + sell_symbols + manual_symbols))
    if not ordered_symbols:
        return []

    # Build the same dated O2H/O2L streak and Master I/J label for sidebar cards.
    sidebar_pattern_values = {}
    try:
        pattern_headers, dated_pattern_values = get_trstar_dated_o2l_values(
            workbook_bytes, ordered_symbols
        )
        if len(pattern_headers) >= 6:
            for pattern_symbol in ordered_symbols:
                dated_record = dated_pattern_values.get(pattern_symbol, {})
                base_pattern = build_o2h_o2l_pattern(
                    dated_record, dated_record,
                    pattern_headers[:3], pattern_headers[3:6],
                )
                sidebar_pattern_values[pattern_symbol] = base_pattern
        else:
            sidebar_pattern_values = {item: "—" for item in ordered_symbols}
    except Exception:
        sidebar_pattern_values = {item: "—" for item in ordered_symbols}

    sidebar_ij_values = get_master_ij_values(workbook_bytes, ordered_symbols)
    for pattern_symbol in ordered_symbols:
        sidebar_pattern_values[pattern_symbol] = format_pattern_with_master_ij(
            sidebar_pattern_values.get(pattern_symbol, "—"),
            sidebar_ij_values.get(pattern_symbol),
        )

    market_open = _stock_day_market_is_open()
    quotes = get_autogreen_live_prices(tuple(ordered_symbols))
    cards = []

    # Original font-based signals: Open Price and automatic +/-0.50% target.
    for side, symbols in (("BUY", buy_symbols), ("SELL", sell_symbols)):
        for symbol in symbols:
            quote = quotes.get(symbol, {}) if isinstance(quotes, dict) else {}
            open_price = _autogreen_number(quote.get("open"))
            if open_price is None or open_price <= 0:
                continue
            target_price = open_price * (1.005 if side == "BUY" else 0.995)
            achieved = market_open and _stock_day_target_was_achieved(
                quote, side, target_price
            )
            cards.append({
                "symbol": symbol,
                "side": side,
                "entry": round(open_price, 2),
                "target": round(target_price, 2),
                "achieved": achieved,
                "next_session": not market_open,
                "manual": False,
                "pattern": sidebar_pattern_values.get(symbol, "—"),
                "base": _HEADER_SIGNAL_ALPHABET_COLORS.get(
                    symbol[:1].upper(), "#485765"
                ),
            })

    # Manual signals are independent cards and never change the font-based lists.
    changed = False
    for record in permanent_entries:
        symbol = normalize_stock_symbol(record.get("symbol"))
        side = str(record.get("side", "")).upper()
        if not symbol or side not in ("BUY", "SELL"):
            continue
        quote = quotes.get(symbol, {}) if isinstance(quotes, dict) else {}
        try:
            entry_price = float(record.get("entry") or 0)
        except (TypeError, ValueError):
            entry_price = 0.0
        try:
            target_price = float(record.get("target") or 0)
        except (TypeError, ValueError):
            target_price = 0.0
        achieved = bool(record.get("achieved"))
        if (not achieved and market_open and target_price > 0
                and _stock_day_target_was_achieved(quote, side, target_price)):
            record["achieved"] = True
            achieved = True
            changed = True
        cards.append({
            "symbol": symbol,
            "side": side,
            "entry": round(entry_price, 2) if entry_price > 0 else None,
            "target": round(target_price, 2) if target_price > 0 else None,
            "achieved": achieved,
            "next_session": False,
            "manual": True,
            "pattern": sidebar_pattern_values.get(symbol, "—"),
            "base": _HEADER_SIGNAL_ALPHABET_COLORS.get(
                symbol[:1].upper(), "#485765"
            ),
        })
    if changed:
        save_stock_day_manual_entries(permanent_entries)
    cards.sort(key=lambda item: pattern_sort_key(
        item.get("pattern", "—"), item.get("symbol", "")
    ))
    return cards


_HEADER_SIGNAL_ALPHABET_COLORS = {
    "A": "#E63946", "B": "#1769AA", "C": "#7B2CBF", "D": "#168B45",
    "E": "#F28C18", "F": "#D633A6", "G": "#526B16", "H": "#00A6C7",
    "I": "#343A9B", "J": "#F05A28", "K": "#A2B51C", "L": "#087F8C",
    "M": "#8B4513", "N": "#C2185B", "O": "#6B8E23", "P": "#49306B",
    "Q": "#C49A00", "R": "#8B0000", "S": "#4F7942", "T": "#005F73",
    "U": "#5967D8", "V": "#A0522D", "W": "#365A7A", "X": "#9C27B0",
    "Y": "#B8860B", "Z": "#36454F",
}



def get_autogreen_sum_o2l_ranks(workbook_bytes):
    """Rank all Master stocks by Sum O2L.10; lowest value receives rank 1."""
    workbook = load_workbook(io.BytesIO(workbook_bytes), data_only=True, read_only=True)
    try:
        def key(value):
            return " ".join(str(value or "").strip().casefold().split())

        selected_sheet = None
        header_row = None
        symbol_col = 0
        rank_col = None
        for ws in sorted(workbook.worksheets,
                         key=lambda item: (item.title.casefold() != "summary", item.title.casefold())):
            for row_number, row in enumerate(
                ws.iter_rows(min_row=1, max_row=min(ws.max_row or 1, 30), values_only=True),
                start=1
            ):
                found = {key(value): index for index, value in enumerate(row) if value is not None}
                if key("Sum O2L.10") in found:
                    selected_sheet = ws
                    header_row = row_number
                    rank_col = found[key("Sum O2L.10")]
                    symbol_col = next(
                        (found[key(label)] for label in ("Symbol", "NSE Symbol", "Ticker")
                         if key(label) in found), 0
                    )
                    break
            if selected_sheet is not None:
                break

        if selected_sheet is None:
            raise ValueError("Could not find the Sum O2L.10 heading in the Master workbook.")

        values = []
        for row in selected_sheet.iter_rows(min_row=header_row + 1, values_only=True):
            if not row or symbol_col >= len(row):
                continue
            symbol = normalize_stock_symbol(row[symbol_col])
            raw = row[rank_col] if rank_col < len(row) else None
            number = _autogreen_number(raw)
            if symbol and number is not None:
                values.append((number, symbol))

        values.sort(key=lambda item: item[0])
        ranks = {}
        previous = None
        current_rank = 0
        for position, (value, symbol) in enumerate(values, start=1):
            if previous is None or value != previous:
                current_rank = position
            ranks[symbol] = current_rank
            previous = value
        return ranks
    finally:
        workbook.close()


@st.cache_data(ttl=10, max_entries=1, show_spinner=False)
def get_autogreen_live_prices(symbols):
    """Fetch live NSE quotes, with Yahoo fallbacks for delayed/missing intraday bars."""
    import yfinance as yf
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def fetch_one(symbol):
        empty = {
            "price": None, "open": None, "high": None, "low": None,
            "previous_close": None, "change_pct": None,
            "tr_t": None, "tr_y": None, "tr_py": None,
            "tr7": None, "tr20": None
        }
        try:
            ticker = yf.Ticker(f"{symbol}.NS")
            history = ticker.history(
                period="1d", interval="1m", auto_adjust=False,
                actions=False, prepost=False, timeout=15
            )

            # Yahoo sometimes returns no 1-minute bars; retry with 5-minute bars.
            if history is None or history.empty or "Close" not in history:
                history = ticker.history(
                    period="5d", interval="5m", auto_adjust=False,
                    actions=False, prepost=False, timeout=15
                )
            if history is None or history.empty or "Close" not in history:
                # Intraday feeds can be empty (market closed, Yahoo outage, or
                # symbol-specific delay). Fall back to a complete daily candle
                # instead of returning an empty quote and hiding every price.
                history = ticker.history(
                    period="3mo", interval="1d", auto_adjust=False,
                    actions=False, prepost=False, timeout=20
                )
            if history is None or history.empty or "Close" not in history:
                return symbol, empty

            history = history.dropna(subset=["Close"])
            if history.empty:
                return symbol, empty

            # Preserve intraday bars before daily history is fetched. Daily
            # candles can be stale or rounded differently from the intraday feed.
            intraday_session = pd.DataFrame()
            intraday_session_date = None
            if not history.index.empty:
                candidate_date = _autogreen_market_dates(history.index)[-1]
                candidate_session = history[
                    _autogreen_market_dates(history.index) == candidate_date
                ]
                if len(candidate_session) > 1:
                    intraday_session = candidate_session.copy()
                    intraday_session_date = candidate_date

            # The 5-day fallback must use only its latest session for today's OHLC.
            latest_session_date = _autogreen_market_dates(history.index)[-1]
            current_session = history[
                _autogreen_market_dates(history.index) == latest_session_date
            ]
            if current_session.empty:
                return symbol, empty

            closes = current_session["Close"].dropna()
            highs = current_session["High"].dropna() if "High" in current_session else []
            opens = current_session["Open"].dropna() if "Open" in current_session else []
            lows = current_session["Low"].dropna() if "Low" in current_session else []

            price = _autogreen_number(closes.iloc[-1]) if not closes.empty else None
            high = _autogreen_number(highs.max()) if len(highs) else None
            open_price = _autogreen_number(opens.iloc[0]) if len(opens) else None
            low = _autogreen_number(lows.min()) if len(lows) else None

            # Three months of daily candles provide enough sessions for TR20.
            daily = ticker.history(
                period="3mo", interval="1d", auto_adjust=False,
                actions=False, prepost=False, timeout=15
            )
            # Use the newest complete daily candle returned by Yahoo, so all
            # displayed OHLC and Price values belong to one trading session.
            daily_quote = None
            if daily is not None and not daily.empty and {"Open", "High", "Low", "Close"}.issubset(daily.columns):
                daily_clean = daily.dropna(subset=["Open", "High", "Low", "Close"]).sort_index()
                if not daily_clean.empty:
                    daily_quote = daily_clean.iloc[-1]
                    daily_session_date = _autogreen_market_dates(daily_clean.index)[-1]
                    daily_price = _autogreen_number(daily_quote.get("Close"))
                    daily_open = _autogreen_number(daily_quote.get("Open"))
                    daily_high = _autogreen_number(daily_quote.get("High"))
                    daily_low = _autogreen_number(daily_quote.get("Low"))
                    latest_session_date = daily_session_date
                    price = daily_price
                    open_price, high, low = daily_open, daily_high, daily_low

                    # Same-session daily and intraday candles are complementary:
                    # retain the wider observed range so a missing/rounded daily
                    # high or low cannot erase a more precise intraday extreme.
                    if not intraday_session.empty and intraday_session_date == daily_session_date:
                        intraday_highs = intraday_session["High"].dropna() if "High" in intraday_session else []
                        intraday_lows = intraday_session["Low"].dropna() if "Low" in intraday_session else []
                        intraday_opens = intraday_session["Open"].dropna() if "Open" in intraday_session else []
                        intraday_closes = intraday_session["Close"].dropna()
                        if len(intraday_highs):
                            observed_high = _autogreen_number(intraday_highs.max())
                            high = max(value for value in (daily_high, observed_high) if value is not None)
                        if len(intraday_lows):
                            observed_low = _autogreen_number(intraday_lows.min())
                            low = min(value for value in (daily_low, observed_low) if value is not None)
                        if len(intraday_opens) and daily_open is None:
                            open_price = _autogreen_number(intraday_opens.iloc[0])
                        if len(intraday_closes):
                            price = _autogreen_number(intraday_closes.iloc[-1])
                    elif not intraday_session.empty and intraday_session_date > daily_session_date:
                        # Intraday feed is for a newer NSE session than daily data.
                        intraday_opens = intraday_session["Open"].dropna() if "Open" in intraday_session else []
                        intraday_highs = intraday_session["High"].dropna() if "High" in intraday_session else []
                        intraday_lows = intraday_session["Low"].dropna() if "Low" in intraday_session else []
                        intraday_closes = intraday_session["Close"].dropna()
                        if len(intraday_opens):
                            open_price = _autogreen_number(intraday_opens.iloc[0])
                        if len(intraday_highs):
                            high = _autogreen_number(intraday_highs.max())
                        if len(intraday_lows):
                            low = _autogreen_number(intraday_lows.min())
                        if len(intraday_closes):
                            price = _autogreen_number(intraday_closes.iloc[-1])
                        latest_session_date = intraday_session_date

                    current_session = daily_clean.iloc[[-1]]
                    open_price, high, low = _validate_quote_ohlc(price, open_price, high, low)

            # True Range percentage for today, yesterday and the prior session.
            # TR = ((session High - session Low) / session Low) * 100.
            def _tr_percent(session_high, session_low):
                h = _autogreen_number(session_high)
                l = _autogreen_number(session_low)
                return ((h - l) / l) * 100 if h is not None and l is not None and l > 0 else None

            tr_t = _tr_percent(high, low)
            tr_y = None
            tr_py = None
            tr7 = None
            tr20 = None
            if daily is not None and not daily.empty and {"High", "Low"}.issubset(daily.columns):
                daily_sessions = daily.dropna(subset=["High", "Low"]).sort_index().copy()

                # Use the current live session's latest High/Low in the averages.
                current_rows = [
                    session_date == latest_session_date
                    for session_date in _autogreen_market_dates(daily_sessions.index)
                ]
                if any(current_rows):
                    current_index = daily_sessions.index[current_rows][-1]
                    if high is not None and high > 0:
                        daily_sessions.loc[current_index, "High"] = high
                    if low is not None and low > 0:
                        daily_sessions.loc[current_index, "Low"] = low

                prior_sessions = daily_sessions[
                    [session_date < latest_session_date for session_date in _autogreen_market_dates(daily_sessions.index)]
                ]
                if len(prior_sessions) >= 1:
                    prior = prior_sessions.iloc[-1]
                    tr_y = _tr_percent(prior.get("High"), prior.get("Low"))
                if len(prior_sessions) >= 2:
                    prior_prior = prior_sessions.iloc[-2]
                    tr_py = _tr_percent(prior_prior.get("High"), prior_prior.get("Low"))

                # Average the individual daily TR values across the latest 7/20 sessions.
                session_tr_values = [
                    _tr_percent(row.get("High"), row.get("Low"))
                    for _, row in daily_sessions.iterrows()
                ]
                valid_tr_values = [value for value in session_tr_values if value is not None]
                if len(valid_tr_values) >= 7:
                    tr7 = sum(valid_tr_values[-7:]) / 7
                if len(valid_tr_values) >= 20:
                    tr20 = sum(valid_tr_values[-20:]) / 20

            quote_date = latest_session_date
            previous_close = None
            if daily is not None and not daily.empty and "Close" in daily:
                daily_valid = daily.dropna(subset=["Close"]).sort_index()
                daily_dates = _autogreen_market_dates(daily_valid.index)
                prior_daily = daily_valid[daily_dates < quote_date]
                if not prior_daily.empty:
                    previous_close = _autogreen_number(prior_daily["Close"].iloc[-1])

            # If Yahoo supplies only one daily candle, use its explicit prior close.
            if previous_close is None:
                try:
                    fast_info = ticker.fast_info
                    previous_close = _autogreen_number(
                        fast_info.get("previous_close")
                    )
                except Exception:
                    previous_close = None

            change_pct = (
                ((price - previous_close) / previous_close) * 100
                if price is not None and previous_close is not None and previous_close > 0
                else None
            )
            return symbol, {
                "price": price, "open": open_price, "high": high, "low": low,
                "quote_date": str(quote_date),
                "previous_close": previous_close, "change_pct": change_pct,
                "tr_t": tr_t, "tr_y": tr_y, "tr_py": tr_py,
                "tr7": tr7, "tr20": tr20
            }
        except Exception:
            return symbol, empty

    results = {}
    unique_symbols = list(dict.fromkeys(symbols))
    if not unique_symbols:
        return results
    with ThreadPoolExecutor(max_workers=min(8, len(unique_symbols))) as pool:
        futures = [pool.submit(fetch_one, symbol) for symbol in unique_symbols]
        for future in as_completed(futures):
            symbol, quote = future.result()
            results[symbol] = quote
    return results



@st.cache_data(ttl=300, max_entries=2, show_spinner=False)
def get_trstar_master_symbols(workbook_bytes):
    """Read the complete stock universe from the Master workbook's summary table."""
    workbook = load_workbook(io.BytesIO(workbook_bytes), data_only=True, read_only=True)
    ignored = {
        "SYMBOL", "STOCK", "STOCKNAME", "STOCK_NAME", "NAME", "SCRIP",
        "NSE", "TICKER", "COMPANY", "TOTAL", "INDEX", "DATE"
    }

    def key(value):
        return " ".join(str(value or "").strip().casefold().split())

    try:
        ordered_sheets = sorted(
            workbook.worksheets,
            key=lambda ws: (ws.title.casefold() != "summary", ws.title.casefold())
        )
        for ws in ordered_sheets:
            header_row = None
            symbol_col = 0
            for row_number, row in enumerate(
                ws.iter_rows(min_row=1, max_row=min(ws.max_row or 1, 30), values_only=True),
                start=1
            ):
                found = {key(value): index for index, value in enumerate(row) if value is not None}
                symbol_col_found = next(
                    (found[key(label)] for label in ("Symbol", "NSE Symbol", "Ticker", "Stock", "Stock Name")
                     if key(label) in found),
                    None
                )
                has_master_metrics = any(
                    key(value) in {key("Sum O2L.10"), key("16< D-B / Avg.4"), key("16> C-B / Avg.4")}
                    for value in row if value is not None
                )
                if symbol_col_found is not None or has_master_metrics:
                    header_row = row_number
                    if symbol_col_found is not None:
                        symbol_col = symbol_col_found
                    break

            if header_row is None:
                if ws.title.casefold() == "summary":
                    header_row = 0
                    symbol_col = 0
                else:
                    continue

            symbols = []
            start_row = header_row + 1 if header_row else 1
            for row in ws.iter_rows(min_row=start_row, values_only=True):
                if not row or symbol_col >= len(row):
                    continue
                symbol = normalize_stock_symbol(row[symbol_col])
                if not symbol or symbol in ignored or len(symbol) > 30:
                    continue
                if not re.fullmatch(r"[A-Z0-9&-]+", symbol):
                    continue
                symbols.append(symbol)

            symbols = list(dict.fromkeys(symbols))
            if symbols:
                return symbols

        return []
    finally:
        workbook.close()


@st.cache_data(ttl=30, max_entries=1, show_spinner=False)
def get_trstar_live_prices(symbols):
    """TR.Star quotes with daily-history fallback so every Master stock gets historical TR values."""
    import yfinance as yf
    import time
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def fetch_one_once(symbol):
        empty = {
            "price": None, "open": None, "high": None, "low": None,
            "previous_close": None, "change_pct": None,
            "tr_t": None, "tr_y": None, "tr_py": None,
            "tr7": None, "tr20": None
        }
        try:
            ticker = yf.Ticker(f"{symbol}.NS")

            # Daily candles are the reliable source for yesterday, prior day,
            # and the 7/20-session averages. They also provide OHLC fallback
            # when Yahoo has no intraday bars for an individual stock.
            daily = ticker.history(
                period="3mo", interval="1d", auto_adjust=False,
                actions=False, prepost=False, timeout=20
            )
            if daily is None or daily.empty or not {"High", "Low", "Close"}.issubset(daily.columns):
                return symbol, empty

            daily = daily.dropna(subset=["High", "Low", "Close"]).sort_index().copy()
            if daily.empty:
                return symbol, empty

            latest_index = daily.index[-1]
            latest_date = _autogreen_market_dates(daily.index)[-1]
            latest = daily.iloc[-1]
            # Keep every quote field tied to the same latest trading-day candle.
            open_price = _autogreen_number(latest.get("Open"))
            high = _autogreen_number(latest.get("High"))
            low = _autogreen_number(latest.get("Low"))
            price = _autogreen_number(latest.get("Close"))
            quote_date = str(latest_date)
            open_price, high, low = _validate_quote_ohlc(price, open_price, high, low)

            def tr_percent(session_high, session_low):
                h = _autogreen_number(session_high)
                l = _autogreen_number(session_low)
                return ((h - l) / l) * 100 if h is not None and l is not None and l > 0 else None

            # Replace latest daily candle with the freshest available session range.
            daily.loc[latest_index, "High"] = high
            daily.loc[latest_index, "Low"] = low

            tr_t = tr_percent(high, low)
            tr_y = tr_py = None
            if len(daily) >= 2:
                previous = daily.iloc[-2]
                tr_y = tr_percent(previous.get("High"), previous.get("Low"))
            if len(daily) >= 3:
                previous_previous = daily.iloc[-3]
                tr_py = tr_percent(previous_previous.get("High"), previous_previous.get("Low"))

            daily_tr = [
                tr_percent(row.get("High"), row.get("Low"))
                for _, row in daily.tail(20).iterrows()
            ]
            valid = [value for value in daily_tr if value is not None]
            tr7 = sum(valid[-7:]) / 7 if len(valid) >= 7 else None
            tr20 = sum(valid[-20:]) / 20 if len(valid) >= 20 else None

            daily_dates = _autogreen_market_dates(daily.index)
            previous_sessions = daily[daily_dates < latest_date]
            previous_close = (
                _autogreen_number(previous_sessions["Close"].iloc[-1])
                if not previous_sessions.empty else None
            )
            change_pct = (
                ((price - previous_close) / previous_close) * 100
                if price is not None and previous_close is not None and previous_close > 0
                else None
            )
            return symbol, {
                "price": price, "open": open_price, "high": high, "low": low,
                "quote_date": str(quote_date),
                "previous_close": previous_close, "change_pct": change_pct,
                "tr_t": tr_t, "tr_y": tr_y, "tr_py": tr_py,
                "tr7": tr7, "tr20": tr20
            }
        except Exception:
            return symbol, empty

    # Yahoo Finance can intermittently return an empty response or rate-limit a
    # symbol. Retry empty results once instead of immediately blanking its row.
    def fetch_one(symbol):
        last_quote = None
        for attempt in range(3):
            result_symbol, quote = fetch_one_once(symbol)
            last_quote = quote
            if quote and any(
                quote.get(field) is not None
                for field in ("price", "open", "high", "low", "tr_t", "tr_y", "tr_py", "tr7", "tr20")
            ):
                return result_symbol, quote
            # Give Yahoo more breathing room after an empty/throttled response.
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
        return symbol, last_quote or {}

    results = {}
    unique_symbols = list(dict.fromkeys(symbols))
    if not unique_symbols:
        return results
    # Keep concurrency low: large Master lists can otherwise trigger Yahoo throttling.
    with ThreadPoolExecutor(max_workers=min(2, len(unique_symbols))) as pool:
        futures = [pool.submit(fetch_one, symbol) for symbol in unique_symbols]
        for future in as_completed(futures):
            symbol, quote = future.result()
            results[symbol] = quote
    return results


@st.cache_data(ttl=20, max_entries=1, show_spinner=False)
def get_stock_day_open_price_fallback(symbols):
    """Read latest daily candle Open independently of High/Low validation."""
    import yfinance as yf
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def fetch_open(symbol):
        try:
            history = yf.Ticker(f"{symbol}.NS").history(
                period="10d", interval="1d", auto_adjust=False,
                actions=False, prepost=False, timeout=20
            )
            if history is None or history.empty or "Open" not in history.columns:
                return symbol, None
            for value in reversed(history["Open"].dropna().tolist()):
                price = _autogreen_number(value)
                if price is not None and price > 0:
                    return symbol, price
        except Exception:
            pass
        return symbol, None

    results = {}
    unique_symbols = list(dict.fromkeys(symbols))
    if not unique_symbols:
        return results
    with ThreadPoolExecutor(max_workers=min(5, len(unique_symbols))) as pool:
        futures = [pool.submit(fetch_open, symbol) for symbol in unique_symbols]
        for future in as_completed(futures):
            symbol, price = future.result()
            results[symbol] = price
    return results





@st.cache_data(ttl=900, max_entries=2, show_spinner=False)
def _parse_uploaded_20d_hl_ranges(file_bytes):
    """Build per-symbol 20-session High/Low ranges from the admin-uploaded workbook."""
    if not file_bytes:
        return {}
    try:
        excel = pd.ExcelFile(io.BytesIO(file_bytes))
        valid_sheets = []
        for position, sheet_name in enumerate(excel.sheet_names):
            try:
                frame = pd.read_excel(excel, sheet_name=sheet_name)
                columns = {str(column).strip().lower(): column for column in frame.columns}
                symbol_col = columns.get("symbol") or columns.get("stock") or columns.get("nse symbol")
                high_col = columns.get("high")
                low_col = columns.get("low")
                if symbol_col is None or high_col is None or low_col is None:
                    continue
                parsed_date = pd.to_datetime(str(sheet_name), dayfirst=True, errors="coerce")
                valid_sheets.append((sheet_name, position, parsed_date, frame,
                                     symbol_col, high_col, low_col))
            except Exception:
                continue
        if not valid_sheets:
            return {}
        dated = [item for item in valid_sheets if not pd.isna(item[2])]
        if dated:
            selected = sorted(dated, key=lambda item: item[2], reverse=True)[:20]
        else:
            selected = valid_sheets[:20]
        ranges = {}
        for sheet_name, _, _, frame, symbol_col, high_col, low_col in selected:
            for _, row in frame[[symbol_col, high_col, low_col]].iterrows():
                symbol = normalize_stock_symbol(row.get(symbol_col))
                high = pd.to_numeric(row.get(high_col), errors="coerce")
                low = pd.to_numeric(row.get(low_col), errors="coerce")
                if not symbol:
                    continue
                item = ranges.setdefault(symbol, {"high": None, "low": None})
                if pd.notna(high) and float(high) > 0:
                    item["high"] = max(float(high), item["high"]) if item["high"] is not None else float(high)
                if pd.notna(low) and float(low) > 0:
                    item["low"] = min(float(low), item["low"]) if item["low"] is not None else float(low)
        return ranges
    except Exception:
        return {}


def get_uploaded_20d_hl_ranges():
    try:
        file_bytes = get_20d_hl_file()
        return _parse_uploaded_20d_hl_ranges(file_bytes) if file_bytes else {}
    except Exception:
        return {}


@st.cache_data(ttl=60, max_entries=1, show_spinner=False)

def get_20d_hl_signal_data(symbols):
    """Use the same daily + 1-minute Yahoo data basis as Lowest Price."""
    import yfinance as yf

    rows = []
    unique_symbols = list(dict.fromkeys(symbols))
    batch_size = 35

    for start in range(0, len(unique_symbols), batch_size):
        batch = unique_symbols[start:start + batch_size]
        tickers = [symbol + ".NS" for symbol in batch]
        try:
            daily = yf.download(
                tickers=tickers, period="2mo", interval="1d",
                group_by="ticker", auto_adjust=False, progress=False,
                threads=True, timeout=25
            )
            intraday = yf.download(
                tickers=tickers, period="1d", interval="1m",
                group_by="ticker", auto_adjust=False, progress=False,
                threads=True, timeout=25
            )
        except Exception:
            continue

        for symbol, ticker in zip(batch, tickers):
            try:
                if isinstance(daily.columns, pd.MultiIndex):
                    d = daily[ticker].dropna(how="all") if ticker in daily.columns.get_level_values(0) else pd.DataFrame()
                else:
                    d = daily.dropna(how="all") if len(batch) == 1 else pd.DataFrame()

                required = {"Open", "High", "Low", "Close"}
                if d.empty or not required.issubset(d.columns):
                    continue

                d = d.dropna(subset=["High", "Low", "Close"]).sort_index()
                if d.empty:
                    continue

                # Previous 20 completed sessions plus the latest/current session.
                history20 = d.iloc[:-1].tail(20)
                daily_row = d.iloc[-1]
                day_open = _autogreen_number(daily_row.get("Open"))
                day_low = _autogreen_number(daily_row.get("Low"))
                day_high = _autogreen_number(daily_row.get("High"))
                history_high = _autogreen_number(history20["High"].max()) if not history20.empty else None
                history_low = _autogreen_number(history20["Low"].min()) if not history20.empty else None
                highest20 = max(v for v in (history_high, day_high) if v is not None) if any(v is not None for v in (history_high, day_high)) else None
                lowest20 = min(v for v in (history_low, day_low) if v is not None) if any(v is not None for v in (history_low, day_low)) else None
                price = _autogreen_number(daily_row.get("Close"))
                session_date = pd.Timestamp(d.index[-1]).strftime("%d %b %Y")
                quote_status = "Daily candle only — " + session_date + "; not live"
                newer_intraday_session = False

                if isinstance(intraday.columns, pd.MultiIndex):
                    intr = intraday[ticker].dropna(how="all") if ticker in intraday.columns.get_level_values(0) else pd.DataFrame()
                else:
                    intr = intraday.dropna(how="all") if len(batch) == 1 else pd.DataFrame()

                if not intr.empty and required.issubset(intr.columns):
                    intr = intr.dropna(subset=["Close"]).sort_index()
                    if not intr.empty:
                        intraday_date = pd.Timestamp(intr.index[-1]).strftime("%d %b %Y")
                        first_open = intr["Open"].dropna()
                        highs = intr["High"].dropna()
                        lows = intr["Low"].dropna()
                        # Use matching intraday data; if today's intraday feed is
                        # newer than Yahoo's daily candle, treat the daily rows as
                        # the previous completed sessions and include today's feed.
                        # Compare dates in the NSE timezone; Yahoo daily and
                        # intraday indexes can carry different timezone metadata.
                        daily_session_date = _autogreen_market_dates(d.index)[-1]
                        intraday_session_date = _autogreen_market_dates(intr.index)[-1]
                        same_session = intraday_session_date == daily_session_date
                        newer_intraday_session = intraday_session_date > daily_session_date
                        if (same_session or newer_intraday_session) and not first_open.empty and not highs.empty and not lows.empty:
                            if newer_intraday_session:
                                history20 = d.tail(20)
                                history_high = _autogreen_number(history20["High"].max()) if not history20.empty else None
                                history_low = _autogreen_number(history20["Low"].min()) if not history20.empty else None
                            day_open = _autogreen_number(first_open.iloc[0])
                            intraday_high = _autogreen_number(highs.max())
                            intraday_low = _autogreen_number(lows.min())
                            if newer_intraday_session:
                                day_high = intraday_high
                                day_low = intraday_low
                            else:
                                day_high = max(v for v in (day_high, intraday_high) if v is not None)
                                day_low = min(v for v in (day_low, intraday_low) if v is not None)
                            price = _autogreen_number(intr["Close"].iloc[-1])
                            session_date = intraday_date
                            quote_status = "1-minute session OHLC — " + session_date + "; Yahoo data may be delayed"

                # 21-session range: previous 20 completed sessions + latest session's full range.
                highest20 = max(v for v in (history_high, day_high) if v is not None) if any(v is not None for v in (history_high, day_high)) else None
                lowest20 = min(v for v in (history_low, day_low) if v is not None) if any(v is not None for v in (history_low, day_low)) else None

                below_high = (
                    ((highest20 - price) / highest20) * 100
                    if price is not None and highest20 is not None and highest20 > 0
                    else None
                )
                above_low = (
                    ((price - lowest20) / lowest20) * 100
                    if price is not None and lowest20 is not None and lowest20 > 0
                    else None
                )
                # If Yahoo's 1-minute feed is for a newer session than
                # its daily feed, the last daily close is the previous close.
                previous_close_index = -1 if newer_intraday_session else -2
                previous_close = (
                    _autogreen_number(d["Close"].iloc[previous_close_index])
                    if len(d) >= (1 if newer_intraday_session else 2) else None
                )
                live_change_pct = (
                    ((price - previous_close) / previous_close) * 100
                    if price is not None and previous_close not in (None, 0)
                    else None
                )

                rows.append({
                    "Symbol": symbol,
                    "Session Date": session_date,
                    "Live Price": price,
                    "20D Highest High": highest20,
                    "20D High Distance": below_high,
                    "20D Lowest Low": lowest20,
                    "20D Low Distance": above_low,
                    "Today Open": day_open,
                    "Today High": day_high,
                    "Today Low": day_low,
                    "Previous Close": previous_close,
                    "% Chg": live_change_pct,
                    "O2L (%)": ((day_low - day_open) / day_open * 100) if day_low is not None and day_open not in (None, 0) else None,
                    "O2H (%)": ((day_high - day_open) / day_open * 100) if day_high is not None and day_open not in (None, 0) else None,
                    "Quote status": quote_status,
                    "Sessions Checked": len(history20) + 1,
                })
            except Exception:
                continue

    # Yahoo batch downloads can omit individual NSE tickers or return a row
    # without a usable daily % change. Recover those constituents one-by-one so
    # index T1..T5 / B1..B5 ranks are not silently lost from the rank universe.
    rows_by_symbol = {
        normalize_stock_symbol(item.get("Symbol")): item
        for item in rows
        if normalize_stock_symbol(item.get("Symbol"))
    }
    for symbol in unique_symbols:
        normalized = normalize_stock_symbol(symbol)
        existing = rows_by_symbol.get(normalized)
        if existing is not None and pd.notna(existing.get("% Chg")):
            continue
        ticker = str(symbol).strip().upper() + ".NS"
        try:
            # Try the download endpoint first, then Yahoo's per-ticker
            # history endpoint. Some NSE symbols intermittently return an
            # empty or differently-shaped batch/download response.
            try:
                one_daily = yf.download(
                    tickers=ticker, period="2mo", interval="1d",
                    auto_adjust=False, progress=False, threads=False, timeout=20
                )
            except Exception:
                one_daily = pd.DataFrame()

            def _normalise_single_ticker_frame(frame):
                if frame is None or frame.empty:
                    return pd.DataFrame()
                if isinstance(frame.columns, pd.MultiIndex):
                    if ticker in frame.columns.get_level_values(0):
                        frame = frame[ticker]
                    elif ticker in frame.columns.get_level_values(-1):
                        frame = frame.xs(ticker, axis=1, level=-1)
                    elif frame.columns.get_level_values(0).nunique() == 1:
                        frame.columns = frame.columns.get_level_values(0)
                    elif frame.columns.get_level_values(-1).nunique() == 1:
                        frame.columns = frame.columns.get_level_values(-1)
                return frame

            one_daily = _normalise_single_ticker_frame(one_daily)
            if one_daily.empty or "Close" not in one_daily.columns:
                try:
                    one_daily = yf.Ticker(ticker).history(
                        period="2mo", interval="1d", auto_adjust=False
                    )
                except Exception:
                    one_daily = pd.DataFrame()
                one_daily = _normalise_single_ticker_frame(one_daily)

            if one_daily.empty or "Close" not in one_daily.columns:
                continue

            daily_frame = one_daily.dropna(how="all").sort_index()
            daily_frame = daily_frame.dropna(subset=["Close"])
            if len(daily_frame) < 2:
                continue
            latest = daily_frame.iloc[-1]
            previous_close = _autogreen_number(daily_frame["Close"].iloc[-2])
            latest_close = _autogreen_number(latest.get("Close"))
            if latest_close is None or previous_close in (None, 0):
                continue
            daily_pct_change = ((latest_close - previous_close) / previous_close) * 100
            if existing is not None:
                existing["% Chg"] = daily_pct_change
                continue
            # Start with the latest daily candle, then upgrade to today's
            # 1-minute session data whenever Yahoo supplies a matching/newer NSE session.
            history20_daily = daily_frame.iloc[:-1].tail(20)
            day_open = _autogreen_number(latest.get("Open"))
            day_high = _autogreen_number(latest.get("High"))
            day_low = _autogreen_number(latest.get("Low"))
            session_date_ts = pd.Timestamp(daily_frame.index[-1])
            session_date = session_date_ts.strftime("%d %b %Y")
            quote_status = "Yahoo daily candle only — " + session_date + "; not live"
            fallback_previous_close = previous_close
            try:
                intraday_frame = yf.Ticker(ticker).history(
                    period="1d", interval="1m", auto_adjust=False,
                    actions=False, prepost=False, timeout=20
                )
            except Exception:
                intraday_frame = pd.DataFrame()
            if intraday_frame is not None and not intraday_frame.empty and {"Open", "High", "Low", "Close"}.issubset(intraday_frame.columns):
                intraday_frame = intraday_frame.dropna(subset=["Close"]).sort_index()
                if not intraday_frame.empty:
                    daily_market_date = _autogreen_market_dates(daily_frame.index)[-1]
                    intraday_market_date = _autogreen_market_dates(intraday_frame.index)[-1]
                    if intraday_market_date >= daily_market_date:
                        intraday_today = intraday_frame[
                            _autogreen_market_dates(intraday_frame.index) == intraday_market_date
                        ]
                        opens = intraday_today["Open"].dropna()
                        highs = intraday_today["High"].dropna()
                        lows = intraday_today["Low"].dropna()
                        closes = intraday_today["Close"].dropna()
                        if not opens.empty and not highs.empty and not lows.empty and not closes.empty:
                            if intraday_market_date > daily_market_date:
                                history20_daily = daily_frame.tail(20)
                                fallback_previous_close = _autogreen_number(daily_frame["Close"].iloc[-1])
                            else:
                                fallback_previous_close = _autogreen_number(daily_frame["Close"].iloc[-2]) if len(daily_frame) >= 2 else None
                            day_open = _autogreen_number(opens.iloc[0])
                            intraday_high = _autogreen_number(highs.max())
                            intraday_low = _autogreen_number(lows.min())
                            if intraday_market_date > daily_market_date:
                                day_high = intraday_high
                                day_low = intraday_low
                            else:
                                day_high = max(v for v in (day_high, intraday_high) if v is not None)
                                day_low = min(v for v in (day_low, intraday_low) if v is not None)
                            latest_close = _autogreen_number(closes.iloc[-1])
                            session_date = pd.Timestamp(intraday_today.index[-1]).strftime("%d %b %Y")
                            quote_status = "1-minute session OHLC — " + session_date + "; Yahoo data may be delayed"
            history_high = _autogreen_number(history20_daily["High"].max()) if "High" in history20_daily.columns and not history20_daily.empty else None
            history_low = _autogreen_number(history20_daily["Low"].min()) if "Low" in history20_daily.columns and not history20_daily.empty else None
            highest20 = max(v for v in (history_high, day_high) if v is not None) if any(v is not None for v in (history_high, day_high)) else None
            lowest20 = min(v for v in (history_low, day_low) if v is not None) if any(v is not None for v in (history_low, day_low)) else None
            rows.append({
                "Symbol": normalized,
                "Session Date": session_date,
                "Live Price": latest_close,
                "20D Highest High": highest20,
                "20D High Distance": ((highest20 - latest_close) / highest20 * 100) if highest20 and highest20 > 0 else None,
                "20D Lowest Low": lowest20,
                "20D Low Distance": ((latest_close - lowest20) / lowest20 * 100) if lowest20 and lowest20 > 0 else None,
                "Today Open": day_open,
                "Today High": day_high,
                "Today Low": day_low,
                "Previous Close": fallback_previous_close,
                "% Chg": ((latest_close - fallback_previous_close) / fallback_previous_close * 100) if fallback_previous_close not in (None, 0) else None,
                "O2L (%)": ((day_low - day_open) / day_open * 100) if day_low is not None and day_open not in (None, 0) else None,
                "O2H (%)": ((day_high - day_open) / day_open * 100) if day_high is not None and day_open not in (None, 0) else None,
                "Quote status": quote_status,
                "Sessions Checked": len(history20_daily) + 1,
            })
        except Exception:
            continue

    result = pd.DataFrame(rows)
    if not result.empty:
        # An optional admin-uploaded 20-session workbook replaces Yahoo's
        # historical range. Live session High/Low and live price remain current.
        uploaded_ranges = get_uploaded_20d_hl_ranges()
        if uploaded_ranges:
            for row_index, result_row in result.iterrows():
                symbol_key = normalize_stock_symbol(result_row.get("Symbol"))
                uploaded_range = uploaded_ranges.get(symbol_key)
                if not uploaded_range:
                    continue
                current_high = _autogreen_number(result_row.get("Today High"))
                current_low = _autogreen_number(result_row.get("Today Low"))
                highs = [value for value in (uploaded_range.get("high"), current_high) if value is not None]
                lows = [value for value in (uploaded_range.get("low"), current_low) if value is not None]
                highest20 = max(highs) if highs else None
                lowest20 = min(lows) if lows else None
                live_price = _autogreen_number(result_row.get("Live Price"))
                result.at[row_index, "20D Highest High"] = highest20
                result.at[row_index, "20D Lowest Low"] = lowest20
                result.at[row_index, "20D High Distance"] = (
                    ((highest20 - live_price) / highest20) * 100
                    if highest20 and highest20 > 0 and live_price is not None else None
                )
                result.at[row_index, "20D Low Distance"] = (
                    ((live_price - lowest20) / lowest20) * 100
                    if lowest20 and lowest20 > 0 and live_price is not None else None
                )
        result["_Nearest Distance"] = result[
            ["20D High Distance", "20D Low Distance"]
        ].min(axis=1)
        result = result.sort_values(
            "_Nearest Distance", ascending=True, na_position="last"
        ).drop(columns=["_Nearest Distance"])
    return result




def _refresh_all_dashboard_data():
    """Refresh the read-only data sources used by every dashboard without rendering pages."""
    errors = []

    def refresh_step(label, callback):
        try:
            callback()
        except Exception as error:
            errors.append(f"{label}: {error}")

    # Clear all Streamlit caches first so every dashboard reloads from its source.
    try:
        st.cache_data.clear()
    except Exception as error:
        errors.append(f"Cache clear: {error}")
    try:
        st.cache_resource.clear()
    except Exception as error:
        errors.append(f"Resource cache clear: {error}")

    # Shared Master workbook and stock universe.
    master_bytes = None
    symbols = []
    def load_master_and_symbols():
        nonlocal master_bytes, symbols
        master_bytes = get_autogreen_master_bytes()
        if master_bytes:
            symbols = list(dict.fromkeys(get_trstar_master_symbols(master_bytes) or []))
    refresh_step("Master workbook / stock list", load_master_and_symbols)

    # Index Toppers: current index values, constituents, and live constituent quotes.
    refresh_step("Index constituent groups", load_github_index_groups)
    refresh_step("Index live values", load_live_yahoo_index_csv)
    if symbols:
        refresh_step("Index Toppers live quotes", lambda: get_autogreen_live_prices(tuple(symbols)))

    # TR.Star: live prices and Master-derived dated/OHLC information.
    if symbols:
        refresh_step("TR.Star live prices", lambda: get_trstar_live_prices(tuple(symbols)))
        refresh_step(
            "TR.Star dated Master values",
            lambda: get_trstar_dated_o2l_values(master_bytes, symbols),
        )
        refresh_step(
            "TR.Star Master I/J values",
            lambda: get_master_ij_values(master_bytes, symbols),
        )
        refresh_step(
            "Index Toppers dated O2L values",
            lambda: get_index_toppers_dated_o2l_values(symbols),
        )
        refresh_step(
            "Index Toppers Master values",
            lambda: get_index_toppers_master_values(symbols),
        )

    # 20D HL: use the same stock + index universe as the dashboard itself.
    index_hl_symbols = []
    def build_20d_universe():
        groups = load_github_index_groups()
        members = []
        for group_name in ("50", "NEXT 50", "MID 50"):
            members.extend(
                item.get("NSE Symbol")
                for item in groups.get(group_name, [])
                if item.get("NSE Symbol")
            )
        index_hl_symbols.extend(dict.fromkeys(symbols + members))
    refresh_step("20D HL stock universe", build_20d_universe)
    if index_hl_symbols:
        refresh_step(
            "20D High / Low history",
            lambda: get_20d_hl_signal_data(tuple(index_hl_symbols)),
        )

    # AutoGreen and Stock of the Day data/quotes. These are read-only fetches;
    # do not call dashboard render functions, which may update signal history.
    refresh_step("AutoGreen signal rows", load_autogreen_buy_signals)
    refresh_step("Stock of the Day source rows", load_stock_of_the_day_rows)

    stock_day_symbols = []
    def load_stock_day_sources():
        stock_master = get_cached_header_master_bytes()
        buys, sells = get_stock_day_font_signal_symbols(stock_master)
        entries = load_stock_day_manual_entries()
        manual = [
            normalize_stock_symbol(item.get("symbol"))
            for item in entries
            if normalize_stock_symbol(item.get("symbol"))
        ]
        stock_day_symbols.extend(
            dict.fromkeys(
                [normalize_stock_symbol(s) for s in (buys or []) + (sells or []) if normalize_stock_symbol(s)]
                + manual
            )
        )
        if stock_day_symbols:
            quotes = get_trstar_live_prices(tuple(stock_day_symbols))
            missing_open = []
            for symbol in stock_day_symbols:
                try:
                    if float((quotes.get(symbol) or {}).get("open") or 0) <= 0:
                        missing_open.append(symbol)
                except (TypeError, ValueError):
                    missing_open.append(symbol)
            if missing_open:
                get_stock_day_open_price_fallback(tuple(missing_open))
            get_trstar_dated_o2l_values(stock_master, stock_day_symbols)
            get_master_ij_values(stock_master, stock_day_symbols)
    refresh_step("Stock of the Day data and prices", load_stock_day_sources)

    return errors


def render_header_flower_refresh():
    """Render a click-to-advance, solid-colour refresh flower with no shimmer."""
    refresh_colours = [["#123D78","#4E9BFF","#D5E9FF"],["#8F2858","#FF78B7","#FFD7EA"],["#43206F","#A66BFF","#E7D6FF"],["#075B5B","#39C6B5","#C8F4ED"],["#7D1725","#F04D5E","#FFD0D5"],["#365314","#A3D65C","#E8F5C8"],["#00566B","#00B8D9","#CFF7FF"],["#8C3A2B","#FF8066","#FFE0D6"],["#762078","#D946EF","#F8D7FF"],["#14532D","#45C878","#C8F5D8"]]
    colour_index = int(st.session_state.get("header_flower_colour_index", 0)) % len(refresh_colours)
    dark_colour, flower_colour, light_colour = refresh_colours[colour_index]
    css = """
        <style>
        [data-testid="stAppViewContainer"] .st-key-header_flower_refresh {
            position:relative !important; display:flex !important; justify-content:center !important;
            align-items:center !important; width:100% !important; height:5.5rem !important;
            z-index:10 !important; margin:0.65rem auto 0.08rem auto !important; padding:0 !important;
        }
        [data-testid="stAppViewContainer"] .st-key-header_flower_refresh,
        [data-testid="stAppViewContainer"] .st-key-header_flower_refresh [data-testid="stButton"] {
            display:flex !important; justify-content:center !important; align-items:center !important;
            width:100% !important; margin-left:auto !important; margin-right:auto !important;
        }
        [data-testid="stAppViewContainer"] .st-key-header_flower_refresh [data-testid="stButton"] > button {
            margin-left:auto !important; margin-right:auto !important;
        }
        [data-testid="stAppViewContainer"] .st-key-header_flower_refresh button {
            position:relative !important; display:flex !important; align-items:center !important;
            justify-content:center !important; width:5.5rem !important; min-width:5.5rem !important;
            max-width:5.5rem !important; height:5.5rem !important; min-height:5.5rem !important;
            padding:0 !important; margin:0 !important; border:2px solid __LIGHT__ !important;
            border-radius:50% !important; color:transparent !important;
            -webkit-text-fill-color:transparent !important; background:#E8F5E9 !important;
            box-shadow:0 0 0 2px __LIGHT__, 0 1px 4px rgba(39,135,71,.12) !important;
            cursor:pointer !important; animation:none !important; transition:none !important;
        }
        [data-testid="stAppViewContainer"] .st-key-header_flower_refresh button::after {
            content:"" !important; position:absolute !important; inset:0 !important;
            display:block !important; border-radius:50% !important; pointer-events:none !important;
            z-index:3 !important; box-shadow:0 0 0 4px __LIGHT__ !important;
            animation:none !important; background:none !important; opacity:1 !important;
        }
        [data-testid="stAppViewContainer"] .st-key-header_flower_refresh button::before {
            content:"" !important; display:block !important; position:absolute !important;
            left:50% !important; top:50% !important; width:72px !important; height:44px !important;
            margin:0 !important; transform:translate(-50%,-50%) !important;
            background-color:__FLOWER__ !important; background-image:none !important;
            background-size:100% 100% !important; animation:none !important;
            transition:none !important; filter:drop-shadow(0 0 3px __LIGHT__) !important;
            -webkit-mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 120 72' fill='none' stroke='white' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M60 58 C43 43 43 24 60 8 C77 24 77 43 60 58Z'/%3E%3Cpath d='M55 58 C34 51 22 35 27 20 C43 26 54 40 55 58Z'/%3E%3Cpath d='M65 58 C86 51 98 35 93 20 C77 26 66 40 65 58Z'/%3E%3Cpath d='M49 59 C30 60 16 52 10 40 C28 38 43 45 49 59Z'/%3E%3Cpath d='M71 59 C90 60 104 52 110 40 C92 38 77 45 71 59Z'/%3E%3Cpath d='M34 64 Q60 69 86 64'/%3E%3C/svg%3E") center / contain no-repeat !important;
            mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 120 72' fill='none' stroke='white' stroke-width='3' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M60 58 C43 43 43 24 60 8 C77 24 77 43 60 58Z'/%3E%3Cpath d='M55 58 C34 51 22 35 27 20 C43 26 54 40 55 58Z'/%3E%3Cpath d='M65 58 C86 51 98 35 93 20 C77 26 66 40 65 58Z'/%3E%3Cpath d='M49 59 C30 60 16 52 10 40 C28 38 43 45 49 59Z'/%3E%3Cpath d='M71 59 C90 60 104 52 110 40 C92 38 77 45 71 59Z'/%3E%3Cpath d='M34 64 Q60 69 86 64'/%3E%3C/svg%3E") center / contain no-repeat !important;
            pointer-events:none !important; opacity:1 !important;
        }
        [data-testid="stAppViewContainer"] .st-key-header_flower_refresh button:hover {
            transform:none !important; border-color:__LIGHT__ !important; background:#DCEEDD !important;
        }
        [data-testid="stAppViewContainer"] .st-key-header_flower_refresh button:focus-visible {
            outline:2px solid __LIGHT__ !important; outline-offset:3px !important;
        }
        [data-testid="stAppViewContainer"] .st-key-header_flower_refresh button p { display:none !important; }
        [data-testid="stMainBlockContainer"] h1 { text-align:center !important; }
        @media (max-width:640px) {
            [data-testid="stAppViewContainer"] .st-key-header_flower_refresh { margin:0.65rem auto 0.08rem auto !important; }
        }
        </style>
    """
    css = css.replace("__FLOWER__", flower_colour).replace("__LIGHT__", light_colour)
    st.markdown(css, unsafe_allow_html=True)
    if st.button(
        " ",
        key="header_flower_refresh",
        help="Click to change the flower colour and refresh the app",
    ):
        st.session_state["header_flower_colour_index"] = (colour_index + 1) % len(refresh_colours)
        with st.spinner("Refreshing all dashboard data..."):
            st.session_state["_global_refresh_errors"] = _refresh_all_dashboard_data()
        st.rerun()

    refresh_errors = st.session_state.pop("_global_refresh_errors", [])
    if refresh_errors:
        st.warning("Some dashboard data sources could not refresh: " + " | ".join(refresh_errors[:5]))


def render_20d_hl_signal_dashboard():
    """Show 20-day High and Low distances together in one stock table."""
    from zoneinfo import ZoneInfo

    market_now = datetime.now(ZoneInfo("Asia/Kolkata"))
    market_open = (
        market_now.weekday() < 5
        and market_now.hour * 60 + market_now.minute >= 9 * 60 + 15
        and market_now.hour * 60 + market_now.minute <= 15 * 60 + 30
    )


    render_header_flower_refresh()


    st.title("20D HL Signal")
    if st.button("🔄 Refresh 20D High / Low data", key="refresh_20d_hl_signal"):
        get_20d_hl_signal_data.clear()

    try:
        master_bytes = get_autogreen_master_bytes()
        display_symbols = get_trstar_master_symbols(master_bytes)
        index_groups = load_github_index_groups()
        index_members = {
            "Nifty 50": [item["NSE Symbol"] for item in index_groups.get("50", [])],
            "Nifty Next 50": [item["NSE Symbol"] for item in index_groups.get("NEXT 50", [])],
            "Nifty Midcap 50": [item["NSE Symbol"] for item in index_groups.get("MID 50", [])],
        }
        symbols = list(dict.fromkeys(display_symbols + [s for members in index_members.values() for s in members]))
    except Exception as error:
        st.error(f"Could not read the Master file: {error}")
        return

    if not symbols:
        st.warning("No stock symbols were found in the Master file.")
        return

    with st.spinner(f"Calculating 20-day High / Low for {len(symbols)} stocks..."):
        display = get_20d_hl_signal_data(symbols)

    # Keep every stock from the Master file in the table, even when Yahoo
    # has no 20-session history for that symbol. Missing market values stay blank.
    _history_columns = [
        "Symbol", "Session Date", "Live Price", "20D Highest High",
        "20D High Distance", "20D Lowest Low", "20D Low Distance",
        "Today Open", "Today High", "Today Low", "Previous Close", "% Chg",
        "O2L (%)", "O2H (%)", "Quote status", "Sessions Checked",
    ]
    if display.empty:
        display = pd.DataFrame(columns=_history_columns)
    else:
        display = display.reindex(columns=_history_columns)

    _master_stock_rows = pd.DataFrame({
        "Symbol": list(dict.fromkeys(
            str(item).strip().upper() for item in display_symbols
            if str(item).strip() and str(item).strip().lower() not in {"nan", "none"}
        ))
    })
    display = _master_stock_rows.merge(display, on="Symbol", how="left", sort=False)

    # T1-T5/B1-B5 are ranked independently for every index using live % Chg.
    # IMPORTANT: build the ranking pool from ALL official index constituents,
    # never from display (which contains only stocks with 20-session history).
    # 20D history controls whether a stock can appear in this table; it must
    # never change another stock's rank within its index.
    index_rank_labels = {}
    _rank_universe = list(dict.fromkeys(
        normalize_stock_symbol(item)
        for members in index_members.values()
        for item in members
        if normalize_stock_symbol(item)
    ))

    # Use the same live quote source as Index Toppers for every constituent.
    try:
        _rank_quotes = get_autogreen_live_prices(tuple(_rank_universe))
    except Exception:
        _rank_quotes = {}

    # Build ranking data from the complete index-member universe, not display.
    _quote_changes_by_symbol = {}
    for _quote_symbol, _quote in (_rank_quotes or {}).items():
        _normalized_quote_symbol = normalize_stock_symbol(_quote_symbol)
        _quote_change = pd.to_numeric(
            (_quote or {}).get("change_pct"), errors="coerce"
        )
        if _normalized_quote_symbol and pd.notna(_quote_change):
            _quote_changes_by_symbol[_normalized_quote_symbol] = float(_quote_change)

    _rank_data = pd.DataFrame({
        "_normalized_symbol": _rank_universe
    })
    _rank_data["_pct_chg_rank"] = _rank_data["_normalized_symbol"].map(
        _quote_changes_by_symbol
    )

    for index_name, members in index_members.items():
        _member_symbols = {
            normalize_stock_symbol(item) for item in members
            if normalize_stock_symbol(item)
        }
        ranked_members = _rank_data[
            _rank_data["_normalized_symbol"].isin(_member_symbols)
        ].dropna(subset=["_pct_chg_rank"]).drop_duplicates("_normalized_symbol")

        # Exactly the five highest live % Chg values receive T1-T5.
        top_movers = ranked_members.sort_values(
            ["_pct_chg_rank", "_normalized_symbol"],
            ascending=[False, True], kind="stable"
        ).head(5)
        for rank, symbol in enumerate(
            top_movers["_normalized_symbol"].tolist(), start=1
        ):
            index_rank_labels.setdefault(symbol, []).append(f"T{rank}, {index_name}")

        # Exactly the five lowest live % Chg values receive B1-B5.
        bottom_movers = ranked_members.sort_values(
            ["_pct_chg_rank", "_normalized_symbol"],
            ascending=[True, True], kind="stable"
        ).head(5)
        for rank, symbol in enumerate(
            bottom_movers["_normalized_symbol"].tolist(), start=1
        ):
            index_rank_labels.setdefault(symbol, []).append(f"B{rank}, {index_name}")

    # Read the same Avg.4 O2L/O2H reference columns used by Lowest Price dashboard.
    avg_lookup = {}
    try:
        excel_book = pd.ExcelFile(io.BytesIO(master_bytes))
        for sheet_name in excel_book.sheet_names:
            frame = pd.read_excel(excel_book, sheet_name=sheet_name)
            symbol_col = next((col for col in frame.columns if str(col).strip().lower().startswith("symbol")), None)
            low_col = next((col for col in frame.columns if "16<" in str(col) and "avg.4" in str(col).lower()), None)
            high_col = next((col for col in frame.columns if "16>" in str(col) and "avg.4" in str(col).lower()), None)
            if symbol_col is None:
                continue
            for _, excel_row in frame.iterrows():
                symbol = str(excel_row.get(symbol_col, "")).strip().upper()
                if not symbol or symbol in {"NAN", "NONE"}:
                    continue
                def _avg_number(value):
                    if pd.isna(value):
                        return None
                    found = re.findall(r"\\(([-+]?\\d+(?:\\.\\d+)?)\\)", str(value))
                    if found:
                        return float(found[-1])
                    try:
                        return float(value)
                    except (TypeError, ValueError):
                        return None
                low_avg = _avg_number(excel_row.get(low_col)) if low_col else None
                high_avg = _avg_number(excel_row.get(high_col)) if high_col else None
                old = avg_lookup.get(symbol, (None, None))
                avg_lookup[symbol] = (low_avg if low_avg is not None else old[0],
                                      high_avg if high_avg is not None else old[1])
    except Exception:
        avg_lookup = {}

    # Create one visible row for every index-rank slot. If a stock qualifies
    # in more than one index, repeat its row so all 15 Top and 15 Bottom
    # positions remain visible instead of merging several ranks into one row.
    _ranked_display_rows = []
    for _display_row in display.to_dict("records"):
        _normalized_symbol = normalize_stock_symbol(_display_row.get("Symbol"))
        _stock_rank_labels = index_rank_labels.get(_normalized_symbol, []) or ["-"]
        for _rank_label in _stock_rank_labels:
            _separate_rank_row = dict(_display_row)
            _separate_rank_row["Index Rank"] = _rank_label
            _ranked_display_rows.append(_separate_rank_row)
    display = pd.DataFrame(_ranked_display_rows)
    display["Symbol cell colour"] = "—"
    display["Price vs 20-day Low"] = display.apply(
        lambda row: f"₹{row['Live Price']:,.2f} vs ₹{row['20D Lowest Low']:,.2f} ({row['20D Low Distance']:+.2f}%)"
        if pd.notna(row["Live Price"]) and pd.notna(row["20D Lowest Low"]) and pd.notna(row["20D Low Distance"]) else "—", axis=1
    )
    display["Price vs 20-day High"] = display.apply(
        lambda row: f"₹{row['Live Price']:,.2f} vs ₹{row['20D Highest High']:,.2f} ({row['20D High Distance']:+.2f}% below)"
        if pd.notna(row["Live Price"]) and pd.notna(row["20D Highest High"]) and pd.notna(row["20D High Distance"]) else "—", axis=1
    )
    display["O2L Average (%)"] = display["Symbol"].map(lambda symbol: avg_lookup.get(symbol, (None, None))[0])
    display["O2H Average (%)"] = display["Symbol"].map(lambda symbol: avg_lookup.get(symbol, (None, None))[1])
    display["O2L comparison"] = display.apply(
        lambda row: f"{row['O2L (%)']:+.2f}% vs {row['O2L Average (%)']:+.2f}%"
        if pd.notna(row["O2L (%)"]) and pd.notna(row["O2L Average (%)"]) else "—", axis=1
    )
    display["O2H comparison"] = display.apply(
        lambda row: f"{row['O2H (%)']:+.2f}% vs {row['O2H Average (%)']:+.2f}%"
        if pd.notna(row["O2H (%)"]) and pd.notna(row["O2H Average (%)"]) else "—", axis=1
    )
    display["Near 20-day Low"] = pd.to_numeric(
        display["20D Low Distance"], errors="coerce"
    ).abs().le(1.0)
    display["Near 20-day High"] = pd.to_numeric(
        display["20D High Distance"], errors="coerce"
    ).abs().le(1.0)
    # Coerce source values to numeric before comparisons; workbook inputs may be text.
    o2l_values = pd.to_numeric(display["O2L (%)"], errors="coerce")
    o2h_values = pd.to_numeric(display["O2H (%)"], errors="coerce")
    o2l_averages = pd.to_numeric(display["O2L Average (%)"], errors="coerce")
    o2h_averages = pd.to_numeric(display["O2H Average (%)"], errors="coerce")
    display["Low dashboard O2L condition"] = o2l_values.notna() & o2l_averages.notna() & (o2l_values <= o2l_averages)
    display["Low dashboard O2H condition"] = o2h_values.notna() & o2h_averages.notna() & (o2h_values <= o2h_averages)
    display["High dashboard O2H condition"] = o2h_values.notna() & o2h_averages.notna() & (o2h_values > o2h_averages)
    display["High dashboard O2L condition"] = o2l_values.notna() & o2l_averages.notna() & (o2l_values < o2l_averages)
    # MATCH is based only on distance from the 20-day Low or High.
    # O2L/O2H comparisons remain informational and never qualify a stock.
    display["Low dashboard MATCH"] = display["Near 20-day Low"]
    display["High dashboard MATCH"] = display["Near 20-day High"]
    display["MATCH"] = display["Low dashboard MATCH"] | display["High dashboard MATCH"]
    display["Quote status"] = "Daily candle only — not live intraday"
    display["_Nearest 20D Distance"] = pd.concat(
        [
            pd.to_numeric(display["20D Low Distance"], errors="coerce").abs(),
            pd.to_numeric(display["20D High Distance"], errors="coerce").abs(),
        ],
        axis=1,
    ).min(axis=1)
    display = display.sort_values(
        ["MATCH", "_Nearest 20D Distance"],
        ascending=[False, True], na_position="last"
    ).drop(columns=["_Nearest 20D Distance"])

    st.caption(
        f"Date: {market_now:%Y-%m-%d} · Updated time: {market_now:%H:%M:%S} IST"
    )

    # Show only the requested columns, ending at Price vs 20-day High.
    table_columns = [
        "Symbol", "Index Rank",
        "20D High Distance", "20D Low Distance", "Today Open", "Today High", "Today Low",
        "Price vs 20-day Low", "Price vs 20-day High",
    ]
    visible_display = display[[column for column in table_columns if column in display.columns]].copy()

    # Add direction labels to the distance columns for clear interpretation.
    def _format_20d_distance(value, direction):
        if pd.isna(value):
            return "—"
        value = float(value)
        if abs(value) < 0.005:
            return "0.00% at"
        if direction == "high":
            suffix = " below" if value > 0 else " above"
        else:
            suffix = " above" if value > 0 else " below"
        return f"{value:+.2f}%{suffix}"

    if "20D High Distance" in visible_display.columns:
        visible_display["20D High Distance"] = visible_display["20D High Distance"].apply(
            lambda value: _format_20d_distance(value, "high")
        )
    if "20D Low Distance" in visible_display.columns:
        visible_display["20D Low Distance"] = visible_display["20D Low Distance"].apply(
            lambda value: _format_20d_distance(value, "low")
        )

    # Apply pistachio styling to the final visible dataframe.
    styled_display = (
        visible_display.style
        .set_properties(**{
            "background-color": "#FBFDF7",
            "color": "#365B3B",
            "border-color": "#C8DDB5",
        })
        .set_table_styles([
            {"selector": "th", "props": [
                ("background-color", "#DDEBCF"),
                ("color", "#365B3B"),
                ("font-weight", "700"),
                ("border-bottom", "2px solid #8FAF72"),
            ]},
            {"selector": "tbody tr:nth-child(even) td", "props": [
                ("background-color", "#F4F8EF"),
            ]},
            {"selector": "tbody tr:nth-child(odd) td", "props": [
                ("background-color", "#FBFDF7"),
            ]},
            {"selector": "td", "props": [
                ("border-color", "#DDEBCF"),
            ]},
        ])
    )

    st.dataframe(
        styled_display,
        use_container_width=True,
        hide_index=True,
        height=650,
        column_config={
            "Symbol": st.column_config.TextColumn("Symbol", width=100),
            "Index Rank": st.column_config.TextColumn("Index Rank", width=125),
            "Live Price": st.column_config.NumberColumn("Live Price", format="₹%.2f"),
            "20D Highest High": st.column_config.NumberColumn("20D Highest High", format="₹%.2f"),
            "20D High Distance": st.column_config.TextColumn("20D High Distance", width=115),
            "20D Lowest Low": st.column_config.NumberColumn("20D Lowest Low", format="₹%.2f"),
            "20D Low Distance": st.column_config.TextColumn("20D Low Distance", width=105),
            "Today Open": st.column_config.NumberColumn("Today Open", format="₹%.2f"),
            "Today High": st.column_config.NumberColumn("Today High", format="₹%.2f"),
            "Today Low": st.column_config.NumberColumn("Today Low", format="₹%.2f"),
            "% Chg": st.column_config.NumberColumn("% Chg", format="%.2f%%"),
            "O2L (%)": st.column_config.NumberColumn("O2L (%)", format="%.2f%%"),
            "O2H (%)": st.column_config.NumberColumn("O2H (%)", format="%.2f%%"),
        },
    )

    csv_data = visible_display.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        "⬇️ Download 20D High / Low table (CSV)",
        csv_data,
        file_name=f"20d_hl_signal_{datetime.now():%Y%m%d_%H%M}.csv",
        mime="text/csv",
        key="download_20d_hl_signal",
    )


def render_trstar_dashboard():

    st.markdown(
        """
        <style>
        [data-testid="stMainBlockContainer"] { padding-top: 3.5rem !important; }
        .block-container { padding-top: 3.5rem !important; }
        h1 { position: relative; color: #B7D7A8 !important; }
                @keyframes dependentSignalShimmer {
            0% { background-position:0% 50%; filter:brightness(1); }
            50% { background-position:100% 50%; filter:brightness(1.12); }
            100% { background-position:0% 50%; filter:brightness(1); }
        }
        
        /* Reuse the exact light Pistachio Index Toppers signal-card design in TR.Star. */
        @keyframes trstarFlowerShimmer {
            0% { background-position:0% 50%; filter:brightness(1); }
            50% { background-position:100% 50%; filter:brightness(1.2); }
            100% { background-position:0% 50%; filter:brightness(1); }
        }
        .index-topper-card {
            position:relative;overflow:hidden;margin:12px 0 20px;padding:23px 24px;border-radius:20px;
            color:#365B3B;border:2px solid #8FAF72;
            background:linear-gradient(135deg,#FBFDF7 0%,#F4F8EF 42%,#DDEBCF 100%);
            box-shadow:0 10px 28px rgba(101,139,78,.18),0 0 18px rgba(183,215,168,.24);
        }
        /* TR.Star stock cards: force each card's own alphabet colour over generic pistachio styling. */
        .index-topper-card[style*="--trstar-card-light"] {
            background-image:linear-gradient(135deg,var(--trstar-card-light) 0%,var(--trstar-card-lighter) 52%,var(--trstar-card-soft) 100%) !important;
            background-color:var(--trstar-card-light) !important;
        }
        .index-topper-card[style*="--trstar-base"] {
            border:1px solid var(--trstar-base) !important;
            border-color:var(--trstar-base) !important;
            position:relative !important;
        }
        .index-topper-card-label {font-size:11px;font-weight:950;letter-spacing:2.4px;color:var(--trstar-ink,#365B3B);text-align:center;}
        .index-topper-symbol {font-size:clamp(26px,4vw,35px);font-weight:950;color:var(--trstar-ink,#365B3B);letter-spacing:.7px;}
        .index-topper-pill {font-size:11px;font-weight:950;letter-spacing:1.1px;color:var(--trstar-ink,#365B3B);
            background:linear-gradient(110deg,var(--trstar-light,#B7D7A8),var(--trstar-lighter,#DDEBCF)) !important;
            border:1px solid var(--trstar-base,#8FAF72);padding:8px 13px;border-radius:999px;}
        .index-topper-metric-label {font-size:10px;font-weight:850;letter-spacing:1.3px;color:var(--trstar-muted,#658B4E);}
        .index-topper-metric-value {font-size:clamp(21px,3vw,28px);font-weight:950;color:var(--trstar-ink,#365B3B);margin-top:5px;}
        .index-topper-target {color:var(--trstar-base,#658B4E) !important;}
</style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <style>
        /* TR.Star peach theme: sidebar, action buttons and bottom dashboard navigation */
        [data-testid="stSidebar"] > div:first-child {
            background: #FFFFFF !important;
        }
        [data-testid="stSidebar"] [data-testid="stRadio"] label,
        [data-testid="stSidebar"] [data-testid="stWidgetLabel"] {
            color: #365B3B !important;
        }
        [data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) {
            background: #B7D7A8 !important;
            border-radius: 8px !important;
        }
        [data-testid="stSidebar"] button,
        [data-testid="stMain"] button,
        [data-testid="stBottom"] button,
        [data-testid="stFormSubmitButton"] button {
            background: #B7D7A8 !important;
            color: #365B3B !important;
            border: 1px solid #E9B99D !important;
        }
        [data-testid="stSidebar"] button:hover,
        [data-testid="stMain"] button:hover {
            background: #EFAF91 !important;
            color: #4A3026 !important;
        }
        [data-testid="stMainBlockContainer"] [data-testid="stRadio"] label:has(input:checked) {
            background: #B7D7A8 !important;
            border-radius: 8px !important;
        }
        [data-testid="stMainBlockContainer"] [data-testid="stRadio"] label,
        [data-testid="stSidebar"] [data-testid="stRadio"] label {
            border-color: #E9B99D !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )




    render_header_flower_refresh()




    st.title("6thSense-Vardaan")

    market_now = datetime.now(ZoneInfo("Asia/Kolkata"))
    market_open = (
        market_now.weekday() < 5
        and market_now.hour * 60 + market_now.minute >= 9 * 60 + 15
        and market_now.hour * 60 + market_now.minute <= 15 * 60 + 30
    )

    try:
        master_bytes = get_autogreen_master_bytes()
        symbols = get_trstar_master_symbols(master_bytes)
    except Exception:
        st.error("Could not read the Master file. Please check that master.xlsx is available.")
        return

    if not symbols:
        st.warning("No stock symbols were found in the Master file.")
        return

    with st.spinner(f"Loading market prices for {len(symbols)} stocks..."):
        quotes = get_trstar_live_prices(symbols)

    rows = []
    for symbol in symbols:
        quote = quotes.get(symbol, {})
        def display_price(value):
            try:
                return f"{float(value):,.2f}" if value is not None else "—"
            except (TypeError, ValueError):
                return "—"

        change = quote.get("change_pct")
        try:
            change_text = f"{float(change):+.2f}%" if change is not None else "—"
        except (TypeError, ValueError):
            change_text = "—"

        # Keep only stocks meeting every requested TR comparison.
        def tr_number(key):
            try:
                value = quote.get(key)
                return float(value) if value is not None else None
            except (TypeError, ValueError):
                return None

        tr_t = tr_number("tr_t")
        tr_y = tr_number("tr_y")
        tr_py = tr_number("tr_py")
        tr7 = tr_number("tr7")
        tr20 = tr_number("tr20")
        high_raw = quote.get("high")
        low_raw = quote.get("low")
        try:
            high_raw = float(high_raw)
        except (TypeError, ValueError):
            high_raw = None
        try:
            low_raw = float(low_raw)
        except (TypeError, ValueError):
            low_raw = None

        # Show every symbol from Master. Calculate target limits only
        # when all TR values exist and the requested TR conditions match.
        tr_values = (tr_t, tr_y, tr_py, tr7, tr20)
        qualifies = (
            all(value is not None for value in tr_values)
            and tr_t < tr_y
            and tr_t < tr_py
            and tr_t < tr7
            and tr_y < tr_py
            and tr_y < tr7
            and tr7 < tr20
        )
        high_limit = None
        low_limit = None
        if qualifies:
            target_gap_pct = tr7 - tr_t
            if high_raw is not None:
                high_limit = high_raw + high_raw * target_gap_pct / 100
            if low_raw is not None:
                low_limit = low_raw - low_raw * target_gap_pct / 100

        # Today's O2H% = ((Today High - Today Open) / Today Open) * 100.
        try:
            open_for_o2h = float(quote.get("open"))
            high_for_o2h = float(quote.get("high"))
            o2h_pct = (
                f"{((high_for_o2h - open_for_o2h) / open_for_o2h) * 100:.2f}%"
                if open_for_o2h > 0 else "—"
            )
        except (TypeError, ValueError, ZeroDivisionError):
            o2h_pct = "—"

        # Today's O2L% = ((Today Low - Today Open) / Today Open) * 100.
        try:
            open_for_o2l = float(quote.get("open"))
            low_for_o2l = float(quote.get("low"))
            o2l_pct = (
                f"{((low_for_o2l - open_for_o2l) / open_for_o2l) * 100:.2f}%"
                if open_for_o2l > 0 else "—"
            )
        except (TypeError, ValueError, ZeroDivisionError):
            o2l_pct = "—"

        # H2L% and L2H% use Price, High and Low from this same quote session.
        try:
            price_for_h2l_l2h = float(quote.get("price"))
            high_for_h2l_l2h = float(quote.get("high"))
            low_for_h2l_l2h = float(quote.get("low"))
            h2l_pct = (
                f"{((price_for_h2l_l2h - high_for_h2l_l2h) / high_for_h2l_l2h) * 100:+.2f}%"
                if high_for_h2l_l2h > 0 else "—"
            )
            l2h_pct = (
                f"{((price_for_h2l_l2h - low_for_h2l_l2h) / low_for_h2l_l2h) * 100:+.2f}%"
                if low_for_h2l_l2h > 0 else "—"
            )
        except (TypeError, ValueError, ZeroDivisionError):
            h2l_pct = "—"
            l2h_pct = "—"

        rows.append({
            "Stock": symbol,
            "Open": display_price(quote.get("open")),
            "High": display_price(quote.get("high")),
            "Low": display_price(quote.get("low")),
            "% Chg": change_text,
            "Price": display_price(quote.get("price")),
            "H2L%": h2l_pct,
            "L2H%": l2h_pct,
            "TR.t": display_price(quote.get("tr_t")),
            "TR.y": display_price(quote.get("tr_y")),
            "TR.py": display_price(quote.get("tr_py")),
            "TR7": display_price(quote.get("tr7")),
            "TR20": display_price(quote.get("tr20")),
            "High Limit": display_price(high_limit),
            "Low Limit": display_price(low_limit),
            "O2H%": o2h_pct,
            "O2L%": o2l_pct,
        })

    # Attach the latest three dated O2L fields from Master Excel to every TR stock row.
    dated_o2l_columns, dated_o2l_values = get_trstar_dated_o2l_values(
        master_bytes, [row["Stock"] for row in rows]
    )
    master_ij_values = get_master_ij_values(
        master_bytes, [row["Stock"] for row in rows]
    )
    for stock_row in rows:
        symbol_key = normalize_stock_symbol(stock_row["Stock"])
        stock_row.update(dated_o2l_values.get(symbol_key, {}))
        dated_o2h_record = {
            header: stock_row.get(header, "—")
            for header in dated_o2l_columns[:3]
        }
        dated_o2l_record = dated_o2l_values.get(symbol_key, {})
        base_pattern = build_o2h_o2l_pattern(
            dated_o2h_record, dated_o2l_record,
            dated_o2l_columns[:3], dated_o2l_columns[3:6],
        )
        stock_row["3+3 Pattern"] = format_pattern_with_master_ij(
            base_pattern, master_ij_values.get(symbol_key)
        )

    rows.sort(key=lambda row: pattern_sort_key(
        row.get("3+3 Pattern"), row.get("Stock", "")
    ))

    # Keep the dynamically attached dated O2L columns in the All Stocks table too.
    table = pd.DataFrame(rows)
    if "3+3 Pattern" in table.columns:
        ordered = list(table.columns)
        ordered.insert(1, ordered.pop(ordered.index("3+3 Pattern")))
        table = table.reindex(columns=ordered)

    # Show only stocks that pass all six TR conditions in a separate target table.
    target_rows = [
        row for row in rows
        if row["High Limit"] != "—" and row["Low Limit"] != "—"
    ]
    target_master_values = get_index_toppers_master_values(
        [row["Stock"] for row in target_rows]
    ) if target_rows else {}
    target_value_columns = ["16< D-B / Avg.4 (c)", "16> C-B / Avg.4 (c)"]
    for target_row in target_rows:
        master_values = target_master_values.get(
            normalize_stock_symbol(target_row["Stock"]), {}
        )
        target_row[target_value_columns[0]] = master_values.get(
            "16< D-B / Avg.4", "—"
        ).lstrip("+")
        target_row[target_value_columns[1]] = master_values.get(
            "16> C-B / Avg.4", "—"
        ).lstrip("+")
    if target_rows:
        target_table_columns = list(table.columns) + [
            "16< D-B / Avg.4 (c)",
            "16> C-B / Avg.4 (c)",
        ]
        target_table = pd.DataFrame(target_rows).reindex(columns=target_table_columns)
        # TR Repeat: show only Target Stocks whose AutoGreen Column A font is white.
        # Reuse the already-built Target Stocks DataFrame so every value, column,
        # and row order stays exactly the same as the original Target Stocks table.
        st.markdown(
            "<div style='background:#B7D7A8;color:#365B3B;padding:10px 14px;"
            "border-radius:8px;font-size:1.25rem;font-weight:700;margin:16px 0 12px 0;'>"
            "TR Repeat</div>",
            unsafe_allow_html=True,
        )
        if target_rows:
            white_font_symbols = set(get_trstar_white_font_symbols(get_cached_header_master_bytes()))
            if white_font_symbols:
                repeat_mask = target_table["Stock"].map(
                    lambda value: normalize_stock_symbol(value) in white_font_symbols
                )
                repeat_table = target_table.loc[repeat_mask].copy().reset_index(drop=True)
            else:
                repeat_table = target_table.iloc[0:0].copy()

            # Keep the 3+3 Pattern directly after Stock in TR Repeat and its CSV.
            if "3+3 Pattern" in repeat_table.columns:
                repeat_columns = list(repeat_table.columns)
                repeat_columns.insert(1, repeat_columns.pop(repeat_columns.index("3+3 Pattern")))
                repeat_table = repeat_table.reindex(columns=repeat_columns)

            if not repeat_table.empty:
                repeat_styled_table = (
                    repeat_table.style
                    .set_table_styles([
                        {"selector": "th", "props": [
                            ("background-color", "#B7D7A8"),
                            ("color", "#365B3B"),
                            ("font-weight", "700"),
                            ("border-bottom", "1px solid #8FAF72"),
                        ]},
                        {"selector": "td", "props": [
                            ("color", "#365B3B"),
                            ("border-bottom", "1px solid #C8DDB5"),
                        ]},
                    ])
                    .apply(
                        lambda row: [
                            "background-color: #FFFFFF" if row.name % 2 == 0
                            else "background-color: #DDEBCF"
                            for _ in row
                        ],
                        axis=1,
                    )
                    .hide(axis="index")
                )
                st.dataframe(
                    repeat_styled_table,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "16< D-B / Avg.4 (c)": st.column_config.Column(width="small"),
                        "16> C-B / Avg.4 (c)": st.column_config.Column(width="small"),
                    },
                )
                repeat_csv = repeat_table.to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    label="⬇ Download TR Repeat List (CSV)",
                    data=repeat_csv,
                    file_name="TR_Star_Repeat_Stock_List.csv",
                    mime="text/csv",
                    key="trstar_repeat_stock_list_download",
                    use_container_width=True,
                )
            else:
                st.info("No white-font Column A stocks currently match the Target Stocks table.")
        else:
            st.info("TR Repeat will appear when Target Stocks are available.")

        st.markdown(
            "<div style='background:#B7D7A8;color:#365B3B;padding:10px 14px;"
            "border-radius:8px;font-size:1.25rem;font-weight:700;margin:8px 0 12px 0;'>"
            "Target Stocks</div>",
            unsafe_allow_html=True,
        )
        target_styled_table = (
            target_table.style
            .set_table_styles([
                {"selector": "th", "props": [
                    ("background-color", "#B7D7A8"),
                    ("color", "#365B3B"),
                    ("font-weight", "700"),
                    ("border-bottom", "1px solid #8FAF72"),
                ]},
                {"selector": "td", "props": [
                    ("color", "#365B3B"),
                    ("border-bottom", "1px solid #C8DDB5"),
                ]},
            ])
            .apply(
                lambda row: [
                    "background-color: #FFFFFF" if row.name % 2 == 0
                    else "background-color: #DDEBCF"
                    for _ in row
                ],
                axis=1,
            )
            .hide(axis="index")
        )
        st.dataframe(
            target_styled_table,
            use_container_width=True,
            hide_index=True,
            column_config={
                "16< D-B / Avg.4 (c)": st.column_config.Column(width="small"),
                "16> C-B / Avg.4 (c)": st.column_config.Column(width="small"),
            },
        )
        # Download the same complete Target Stocks table shown above.
        target_csv = target_table.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label="⬇ Download Target Stock List (CSV)",
            data=target_csv,
            file_name="TR_Star_Target_Stock_List.csv",
            mime="text/csv",
            key="trstar_target_stock_list_download",
            use_container_width=True,
        )
    else:
        st.info("No stocks currently meet all six TR conditions.")

    # TR.Star signal cards intentionally removed; keep the Target Stocks table only.

    # Add the same two Master c-value columns to every stock in the All Stocks table.
    all_master_values = get_index_toppers_master_values(
        [row["Stock"] for row in rows]
    ) if rows else {}
    for stock_row in rows:
        master_values = all_master_values.get(
            normalize_stock_symbol(stock_row["Stock"]), {}
        )
        stock_row["16< D-B / Avg.4 (c)"] = master_values.get(
            "16< D-B / Avg.4", "—"
        ).lstrip("+")
        stock_row["16> C-B / Avg.4 (c)"] = master_values.get(
            "16> C-B / Avg.4", "—"
        ).lstrip("+")
    all_stock_value_columns = ["16< D-B / Avg.4 (c)", "16> C-B / Avg.4 (c)"]
    # The dated O2L columns are already present in table from the stock rows.
    # Append only the two c-value fields here to avoid duplicating U:W.
    all_stock_columns = list(dict.fromkeys(list(table.columns) + all_stock_value_columns))
    table = pd.DataFrame(rows).reindex(columns=all_stock_columns)

    styled_table = (
        table.style
        .set_table_styles([
            {"selector": "th", "props": [
                ("background-color", "#B7D7A8"),
                ("color", "#365B3B"),
                ("font-weight", "700"),
                ("border-bottom", "1px solid #8FAF72"),
            ]},
            {"selector": "td", "props": [
                ("color", "#365B3B"),
                ("border-bottom", "1px solid #C8DDB5"),
            ]},
        ])
        .apply(
            lambda row: [
                "background-color: #FFFFFF" if row.name % 2 == 0
                else "background-color: #DDEBCF"
                for _ in row
            ],
            axis=1,
        )
    )
    st.markdown(
        "<style>[data-testid='stAppViewContainer'] .main .block-container {"
        "background-color: #DDEBCF; border-radius: 12px;}</style>",
        unsafe_allow_html=True,
    )
    styled_table = styled_table.hide(axis="index")
    # Keep the original peach table appearance and provide explicit
    # ascending/descending choices from each column heading.
    sortable_table_html = """
    <!DOCTYPE html>
    <html>
    <head>
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <style>
        html, body { margin: 0; padding: 0; background: transparent; font-family: sans-serif; }
        .trstar-table-wrap { width: 100%; height: 500px; overflow-x: auto; overflow-y: auto; border-radius: 8px; -webkit-overflow-scrolling: touch; }
        .trstar-table-wrap table { width: 100%; border-collapse: collapse; font-size: 14px; }
        /* Keep the two long Master c-value columns the same compact width as data columns. */
        .trstar-table-wrap thead th:nth-last-child(-n+2),
        .trstar-table-wrap tbody td:nth-last-child(-n+2) {
          width: 100px !important;
          min-width: 100px !important;
          max-width: 100px !important;
          box-sizing: border-box;
        }
        .trstar-table-wrap thead th:nth-last-child(-n+2) {
          white-space: normal !important;
          overflow-wrap: anywhere;
        }
        .trstar-table-wrap thead th {
          position: sticky;
          top: 0;
          background-color: #B7D7A8 !important;
          color: #365B3B !important;
          font-weight: 700 !important;
          padding: 10px 8px !important;
          border-bottom: 2px solid #8FAF72 !important;
          text-align: left !important;
          white-space: nowrap;
          cursor: pointer;
          -webkit-tap-highlight-color: transparent;
        }
        .trstar-table-wrap tbody td {
          color: #365B3B !important;
          padding: 8px !important;
          border-bottom: 1px solid #C8DDB5 !important;
          white-space: nowrap;
        }
        .trstar-sort-menu {
          position: fixed;
          z-index: 99999;
          display: none;
          min-width: 172px;
          padding: 5px;
          border: 1px solid #8FAF72;
          border-radius: 8px;
          background: #F4F8EF;
          box-shadow: 0 4px 14px rgba(91,64,53,.18);
        }
        .trstar-sort-menu button {
          display: block;
          width: 100%;
          padding: 10px 12px;
          border: 0;
          border-radius: 5px;
          background: transparent;
          color: #365B3B;
          text-align: left;
          font-size: 14px;
          cursor: pointer;
        }
        .trstar-sort-menu button:active,
        .trstar-sort-menu button:hover { background: #B7D7A8; }
      </style>
    </head>
    <body>
      <div class="trstar-table-wrap">__TRSTAR_TABLE__</div>
      <div class="trstar-sort-menu" id="trstar-sort-menu">
        <button type="button" data-direction="asc" id="trstar-ascending">A to Z</button>
        <button type="button" data-direction="desc" id="trstar-descending">Z to A</button>
      </div>
      <script>
        (() => {
          const table = document.querySelector(".trstar-table-wrap table");
          const menu = document.getElementById("trstar-sort-menu");
          if (!table || !table.tHead || !table.tBodies.length || !menu) return;
          const headers = Array.from(table.tHead.rows[0].cells);
          const tbody = table.tBodies[0];
          const tableWrap = document.querySelector(".trstar-table-wrap");
          // All rows stay in the table; the wrapper provides Index Toppers-style vertical scrolling.
          window.parent.postMessage({isStreamlitMessage:true, type:"streamlit:setFrameHeight", height:520}, "*");
          let activeColumn = -1;
          let activeHeader = null;

          function isStockColumn(index) {
            return headers[index].innerText.trim().toLowerCase() === "stock";
          }
          function numericValue(value) {
            const cleaned = value.trim().replace(/[₹,%+\\s,]/g, "").replace(/[−]/g, "-");
            if (!cleaned || cleaned === "—" || cleaned === "-") return null;
            const number = Number(cleaned);
            return Number.isFinite(number) ? number : null;
          }
          function sortRows(columnIndex, direction) {
            const rows = Array.from(tbody.rows);
            rows.sort((rowA, rowB) => {
              const aText = rowA.cells[columnIndex].innerText.trim();
              const bText = rowB.cells[columnIndex].innerText.trim();
              if (isStockColumn(columnIndex)) {
                return aText.localeCompare(bText, undefined, {numeric: true, sensitivity: "base"}) *
                  (direction === "asc" ? 1 : -1);
              }
              const aNumber = numericValue(aText);
              const bNumber = numericValue(bText);
              if (aNumber === null && bNumber === null) return 0;
              if (aNumber === null) return 1;
              if (bNumber === null) return -1;
              return (aNumber - bNumber) * (direction === "asc" ? 1 : -1);
            });
            rows.forEach(row => tbody.appendChild(row));
          }

          function closeMenu() {
            menu.style.display = "none";
            activeColumn = -1;
          }
          function openMenu(header, columnIndex) {
            activeColumn = columnIndex;
            const rect = header.getBoundingClientRect();
            menu.style.display = "block";
            const menuWidth = 180;
            menu.style.left = Math.max(6, Math.min(rect.left, window.innerWidth - menuWidth - 6)) + "px";
            menu.style.top = Math.min(rect.bottom + 4, window.innerHeight - 92) + "px";
            const ascending = document.getElementById("trstar-ascending");
            const descending = document.getElementById("trstar-descending");
            if (isStockColumn(columnIndex)) {
              ascending.innerText = "A to Z";
              descending.innerText = "Z to A";
            } else {
              ascending.innerText = "Low to High";
              descending.innerText = "High to Low";
            }
          }
          headers.forEach((header, index) => {
            header.setAttribute("title", "Tap to choose sorting");
            header.addEventListener("click", event => {
              event.stopPropagation();
              openMenu(header, index);
            });
          });
          menu.querySelectorAll("button").forEach(button => {
            button.addEventListener("click", event => {
              event.stopPropagation();
              if (activeColumn >= 0) sortRows(activeColumn, button.dataset.direction);
              closeMenu();
            });
          });
          document.addEventListener("click", event => {
            if (!menu.contains(event.target)) closeMenu();
          });
          window.addEventListener("resize", closeMenu);
          window.addEventListener("scroll", closeMenu, true);

        })();
      </script>
    </body>
    </html>
    """.replace("__TRSTAR_TABLE__", styled_table.hide(axis="index").to_html())
    with st.expander("All Stocks", expanded=True):
        components.html(
            sortable_table_html,
            height=520,
            scrolling=False,
        )

def get_master_ij_values(workbook_bytes, symbols):
    """Read Master Excel columns I and J for matching stocks on the AutoGreen sheet."""
    wanted = {
        normalize_stock_symbol(symbol)
        for symbol in symbols
        if normalize_stock_symbol(symbol)
    }
    if not workbook_bytes or not wanted:
        return {}
    workbook = None

    def numeric_value(value):
        if value is None:
            return None
        raw = str(value).strip().replace(",", "").replace("%", "").replace("−", "-")
        if raw.startswith("+"):
            raw = raw[1:].strip()
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    try:
        workbook = load_workbook(
            io.BytesIO(workbook_bytes), data_only=True, read_only=True
        )
        preferred_names = ("autogreen", "autogreen (2)", "auto green", "autoblue")
        sheets_by_name = {sheet.title.casefold(): sheet for sheet in workbook.worksheets}
        ws = next(
            (sheets_by_name[name] for name in preferred_names if name in sheets_by_name),
            None,
        )
        if ws is None:
            return {}
        result = {}
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row:
                continue
            symbol = normalize_stock_symbol(row[0] if len(row) > 0 else None)
            if symbol in wanted:
                result[symbol] = (
                    numeric_value(row[8] if len(row) > 8 else None),
                    numeric_value(row[9] if len(row) > 9 else None),
                )
        return result
    except Exception:
        return {}
    finally:
        if workbook is not None:
            workbook.close()


def format_pattern_with_master_ij(pattern, ij_values):
    """Bracket patterns when I/J are both positive; add VOL only when I > J."""
    base = str(pattern or "—").strip()
    if base in ("", "—", "None"):
        return "—"
    i_value, j_value = ij_values if ij_values is not None else (None, None)
    if i_value is not None and j_value is not None and i_value > 0 and j_value > 0:
        return f"({base}) + VOL" if i_value > j_value else f"({base})"
    return base


def pattern_sort_key(pattern, symbol=""):
    """Sort patterns by O2H streak descending, then O2L streak descending."""
    import re
    match = re.search(r"(\d+)\s*\+\s*(\d+)", str(pattern or ""))
    if not match:
        return (1, 0, 0, str(symbol).casefold())
    return (0, -int(match.group(1)), -int(match.group(2)), str(symbol).casefold())


def build_o2h_o2l_pattern(dated_o2h_values, dated_o2l_values, o2h_headers, o2l_headers):
    """Count consecutive qualifying dated values from the newest date backwards."""
    def count_consecutive_below(values, headers, threshold):
        count = 0
        # Source headers are ordered newest-to-oldest (current trading date first).
        # A failed, blank, or invalid date ends the streak; older dates are not
        # counted after a break.
        for header in (headers or [])[:3]:
            raw = (values or {}).get(header)
            try:
                number = float(
                    str(raw).replace(",", "").replace("%", "")
                    .replace("+", "").replace("−", "-").strip()
                )
            except (TypeError, ValueError):
                break
            if number < threshold:
                count += 1
            else:
                break
        return count

    o2h_count = count_consecutive_below(dated_o2h_values, o2h_headers, 0.50)
    o2l_count = count_consecutive_below(dated_o2l_values, o2l_headers, -1.00)
    return f"{o2h_count}+{o2l_count}"

@st.cache_data(ttl=60, max_entries=2, show_spinner=False)
def get_trstar_dated_o2l_values(workbook_bytes, symbols):
    """Read TR.Star values from Master Excel columns K:M and U:W."""
    wanted_symbols = {
        normalize_stock_symbol(symbol)
        for symbol in symbols
        if normalize_stock_symbol(symbol)
    }
    if not workbook_bytes or not wanted_symbols:
        return [], {}

    workbook = None
    try:
        workbook = load_workbook(
            io.BytesIO(workbook_bytes), data_only=True, read_only=True
        )

        # Read the three additional Master fields from K:M and dated O2L
        # history from U:W. Preserve the exact headings and source-column order.
        # Prefer AutoGreen; alternate AutoGreen/AutoBlue sheets use the same layout.
        preferred_names = ("autogreen", "autogreen (2)", "auto green", "autoblue")
        sheets_by_name = {sheet.title.casefold(): sheet for sheet in workbook.worksheets}
        selected_sheet = next(
            (sheets_by_name[name] for name in preferred_names if name in sheets_by_name),
            None,
        )
        if selected_sheet is None:
            return [], {}

        source_columns = (11, 12, 13, 21, 22, 23)  # K, L, M, U, V, W
        headers = [
            str(selected_sheet.cell(1, column).value or "").strip()
            for column in source_columns
        ]
        # Fail closed unless K:M are explicitly dated O2H fields and U:W
        # are explicitly dated O2L fields. Never count unrelated columns.
        if not all("o2h" in header.casefold() for header in headers[:3]):
            return [], {}
        if not all("o2l" in header.casefold() for header in headers[3:]):
            return [], {}

        column_names = headers
        values_by_symbol = {}
        for row in selected_sheet.iter_rows(min_row=2, values_only=True):
            if not row:
                continue
            symbol = normalize_stock_symbol(row[0] if len(row) > 0 else None)
            if not symbol or symbol not in wanted_symbols:
                continue

            record = {}
            for label, column in zip(column_names, source_columns):
                value = row[column - 1] if len(row) >= column else None
                if value is None or str(value).strip() == "":
                    record[label] = "—"
                    continue
                try:
                    numeric = float(
                        str(value).replace(",", "").replace("%", "")
                        .replace("−", "-").strip()
                    )
                    record[label] = f"{numeric:+.2f}"
                except (TypeError, ValueError):
                    record[label] = str(value).strip()
            values_by_symbol[symbol] = record

        return column_names, values_by_symbol
    except Exception:
        return [], {}
    finally:
        if workbook is not None:
            workbook.close()


def get_index_toppers_master_values(symbols):
    """Read the two Index Toppers metrics from the same Master sheet and symbol column used by the Master dashboard."""
    wanted_headers = ("16< D-B / Avg.4", "16> C-B / Avg.4")
    wanted_symbols = {
        normalize_stock_symbol(symbol)
        for symbol in symbols
        if normalize_stock_symbol(symbol)
    }
    details = {}
    workbook = None

    def clean_header(value):
        return " ".join(str(value or "").strip().casefold().split())

    def display_master_value(value):
        if value is None or str(value).strip() == "":
            return "—"
        raw_value = str(value).strip().replace(",", "").replace("−", "-")
        # Master cells can contain a value with a parenthetical annotation;
        # use the numeric value inside the parentheses when present.
        matches = re.findall(
            r"\(\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s*\)",
            raw_value,
        )
        if matches:
            try:
                return "{:+.2f}".format(float(matches[-1]))
            except (TypeError, ValueError):
                pass
        try:
            return "{:+.2f}".format(float(raw_value.replace("%", "").strip()))
        except (TypeError, ValueError):
            return "—"

    try:
        master_bytes = get_autogreen_master_bytes()
        if not master_bytes:
            return {}
        workbook = load_workbook(
            io.BytesIO(master_bytes),
            data_only=True,
            read_only=True,
        )

        # Match the Master dashboard's sheet selection: prefer Summary,
        # then use the first sheet containing both required column headings.
        sheets = sorted(
            workbook.worksheets,
            key=lambda ws: (ws.title.casefold() != "summary", ws.title.casefold()),
        )
        selected_sheet = None
        header_row_number = None
        header_columns = {}

        for sheet in sheets:
            for row_number, row in enumerate(
                sheet.iter_rows(
                    min_row=1,
                    max_row=min(sheet.max_row or 1, 30),
                    values_only=True,
                ),
                start=1,
            ):
                found = {
                    clean_header(value): index
                    for index, value in enumerate(row)
                    if value is not None
                }
                if all(clean_header(name) in found for name in wanted_headers):
                    selected_sheet = sheet
                    header_row_number = row_number
                    header_columns = {
                        name: found[clean_header(name)] for name in wanted_headers
                    }
                    break
            if selected_sheet is not None:
                break

        if selected_sheet is None:
            return {}

        # The Master dashboard identifies each stock from column A.
        for row in selected_sheet.iter_rows(
            min_row=header_row_number + 1,
            values_only=True,
        ):
            if not row:
                continue
            matched_symbol = normalize_stock_symbol(row[0] if len(row) else None)
            if matched_symbol not in wanted_symbols:
                continue

            values = details.setdefault(matched_symbol, {})
            for heading in wanted_headers:
                column_index = header_columns[heading]
                raw_value = row[column_index] if column_index < len(row) else None
                rendered = display_master_value(raw_value)
                if rendered != "—" or heading not in values:
                    values[heading] = rendered

        return details
    except Exception:
        return {}
    finally:
        if workbook is not None:
            workbook.close()


_TRSTAR_ALPHABET_COLORS = {
    "A": "#E63946",
    "B": "#1769AA",
    "C": "#7B2CBF",
    "D": "#168B45",
    "E": "#F28C18",
    "F": "#D633A6",
    "G": "#526B16",
    "H": "#00A6C7",
    "I": "#343A9B",
    "J": "#F05A28",
    "K": "#A2B51C",
    "L": "#087F8C",
    "M": "#8B4513",
    "N": "#C2185B",
    "O": "#6B8E23",
    "P": "#49306B",
    "Q": "#C49A00",
    "R": "#8B0000",
    "S": "#4F7942",
    "T": "#005F73",
    "U": "#5967D8",
    "V": "#A0522D",
    "W": "#365A7A",
    "X": "#9C27B0",
    "Y": "#B8860B",
    "Z": "#36454F"
}


def is_blue_font_color(color, workbook=None):
    raw=_excel_font_color_rgb(color,workbook)
    if raw:
        try:
            red,green,blue=(int(raw[i:i+2],16) for i in (0,2,4))
            return blue>=70 and blue>red*1.12 and blue>green*1.08
        except ValueError: return False
    return color is not None and color.type=="indexed" and color.indexed in (4,12)


@st.cache_data(ttl=60, max_entries=2, show_spinner=False)
def get_stock_day_font_signal_symbols(workbook_bytes):
    """White-font stocks are reserved exclusively for the TR Repeat table."""
    return [], []

def _stock_day_card_style(stock_name):
    """Use the same alphabet-colour background and border palette as TR.Star cards."""
    first_letter = str(stock_name or "").strip()[:1].upper()
    base_color = _TRSTAR_ALPHABET_COLORS.get(first_letter, "#485765")
    rgb = tuple(int(base_color[i:i + 2], 16) for i in (1, 3, 5))

    def blend_with_white(amount):
        blended = tuple(round(channel + (255 - channel) * amount) for channel in rgb)
        return "#{:02X}{:02X}{:02X}".format(*blended)

    def blend_with_black(amount):
        blended = tuple(round(channel * (1 - amount)) for channel in rgb)
        return "#{:02X}{:02X}{:02X}".format(*blended)

    light_color = blend_with_white(0.72)
    lighter_color = blend_with_white(0.82)
    card_light = blend_with_white(0.35)
    card_lighter = blend_with_white(0.45)
    card_soft = blend_with_white(0.25)
    ink_color = blend_with_black(0.38)
    muted_color = blend_with_black(0.22)
    return (
        "background:linear-gradient(135deg,"
        + card_light + " 0%,"
        + card_lighter + " 52%,"
        + card_soft + " 100%) !important;"
        + "background-color:" + card_light + " !important;"
        + "border:1px solid " + base_color + " !important;"
        + "--trstar-base:" + base_color + ";"
        + "--trstar-ink:" + ink_color + ";"
        + "--trstar-muted:" + muted_color + ";"
        + "--trstar-light:" + light_color + ";"
        + "--trstar-lighter:" + lighter_color + ";"
        + "--trstar-card-light:" + card_light + ";"
        + "--trstar-card-lighter:" + card_lighter + ";"
        + "--trstar-card-soft:" + card_soft + ";"
    )



def render_stock_day_signal_card(symbol, signal_type, entry_price, target_price, target_achieved=False, next_session=False, manual_prices=False, pattern_value="—"):
    """Render a Stock of the Day card; preserve its dimensions across market/off-market states."""
    is_buy = signal_type == "BUY"
    # Keep the original Buy/Sell pill text and position unchanged.
    signal_label = "Buy Signal" if is_buy else "Sell Signal"
    stock_base = _TRSTAR_ALPHABET_COLORS.get(
        str(symbol or "").strip()[:1].upper(), "#485765"
    )
    next_session_note = (
        f'<div class="index-topper-pill" style="color:{stock_base} !important;margin-top:6px;">Next Session</div>'
        if next_session and not manual_prices else ""
    )
    entry_display = (
        " " if (manual_prices and target_achieved) else
        (_stock_day_format_manual_price(entry_price) if manual_prices else "Open Price")
    )
    target_display = (
        " " if (manual_prices and target_achieved) else
        (_stock_day_format_manual_price(target_price) if manual_prices else
         ("Target Hit" if target_achieved else
          ("Open +0.50%" if is_buy else "Open -0.50%")))
    )
    if manual_prices and target_achieved:
        signal_label = "TARGET ACHIEVED"
    flower_gradient_id = (
        "stockDayFlower_"
        + re.sub(r"[^A-Za-z0-9_-]", "_", str(symbol))
        + "_" + signal_type.lower()
    )
    return (
        f'<div class="index-topper-card" style="{_stock_day_card_style(symbol)}">'
        '<div class="index-topper-card-label">6THSENSE-VARDAAN</div>'
        '<div style="display:flex;align-items:flex-start;justify-content:space-between;'
        'gap:10px;margin-top:8px;flex-wrap:wrap;">'
        '<div style="display:flex;flex-direction:column;align-items:flex-start;">'
        f'<div class="index-topper-symbol">{html.escape(str(symbol))}</div>'
        '<svg aria-hidden="true" viewBox="0 0 120 72" width="76" height="52" '
        'style="display:block;width:76px;height:52px;margin:7px 0 0;overflow:visible;" '
        'xmlns="http://www.w3.org/2000/svg">'
        f'<defs><linearGradient id="{flower_gradient_id}" x1="-100%" y1="0%" x2="0%" y2="0%">'
        f'<stop offset="0%" stop-color="{stock_base}"/><stop offset="38%" stop-color="{stock_base}"/>'
        '<stop offset="50%" stop-color="#FFFFFF"/>'
        f'<stop offset="62%" stop-color="{stock_base}"/>'
        f'<stop offset="100%" stop-color="{stock_base}"/>'
        '<animate attributeName="x1" values="-100%;100%;-100%" dur="4.2s" repeatCount="indefinite"/>'
        '<animate attributeName="x2" values="0%;200%;0%" dur="4.2s" repeatCount="indefinite"/>'
        '</linearGradient></defs>'
        f'<g fill="none" stroke="url(#{flower_gradient_id})" stroke-width="3.2" '
        'stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M60 58 C43 43 43 24 60 8 C77 24 77 43 60 58Z"/>'
        '<path d="M55 58 C34 51 22 35 27 20 C43 26 54 40 55 58Z"/>'
        '<path d="M65 58 C86 51 98 35 93 20 C77 26 66 40 65 58Z"/>'
        '<path d="M49 59 C30 60 16 52 10 40 C28 38 43 45 49 59Z"/>'
        '<path d="M71 59 C90 60 104 52 110 40 C92 38 77 45 71 59Z"/>'
        '<path d="M34 64 Q60 69 86 64"/></g></svg>'
        f'<div style="width:76px;text-align:center;margin-top:1px;font-size:12px;font-weight:950;letter-spacing:1px;color:{stock_base};white-space:nowrap;">{html.escape(str(pattern_value or "—"))}</div>'
        '</div>'
        '<div style="display:flex;flex-direction:column;align-items:flex-end;flex:0 0 auto;">'
        f'<div class="index-topper-pill">{html.escape(signal_label)}</div>'
        f'{next_session_note}'
        '</div>'
        '</div>'
        + (
            '<div style="margin-top:18px;text-align:center;font-weight:950;letter-spacing:1.4px;">TARGET ACHIEVED</div>'
            if (manual_prices and target_achieved) else
            '<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;">'
            '<div><div class="index-topper-metric-label">ENTRY PRICE</div>'
            f'<div class="index-topper-metric-value">{html.escape(entry_display)}</div></div>'
            '<div><div class="index-topper-metric-label">TARGET PRICE</div>'
            f'<div class="index-topper-metric-value index-topper-target">{html.escape(target_display)}</div></div>'
            '</div>'
        )
        + '</div>'
    )


def render_stock_of_the_day_dashboard():
    """Show white-font and manually added Stock of the Day signals."""
    st.markdown(
        """
        <style>
        [data-testid="stMainBlockContainer"] { padding-top:3.5rem !important; }
        .block-container { padding-top:3.5rem !important; }
        h1 { position:relative; color:#B7D7A8 !important; }
                @keyframes stockDayTitleShimmer {
            0% { background-position:0% 50%; filter:brightness(1); }
            50% { background-position:100% 50%; filter:brightness(1.12); }
            100% { background-position:0% 50%; filter:brightness(1); }
        }
        .index-topper-card {
            position:relative; overflow:hidden; margin:12px 0 20px; padding:23px 24px;
            border-radius:20px; color:#365B3B; border:1px solid #8FAF72;
            background:linear-gradient(135deg,#FBFDF7 0%,#F4F8EF 42%,#DDEBCF 100%);
            box-shadow:0 10px 28px rgba(101,139,78,.18),0 0 18px rgba(183,215,168,.24);
        }
        .index-topper-card[style*="--trstar-card-light"] {
            background-image:linear-gradient(135deg,var(--trstar-card-light) 0%,
                var(--trstar-card-lighter) 52%,var(--trstar-card-soft) 100%) !important;
            background-color:var(--trstar-card-light) !important;
        }
        .index-topper-card[style*="--trstar-base"] {
            border:1px solid var(--trstar-base) !important;
            border-color:var(--trstar-base) !important; position:relative !important;
        }
        .index-topper-card-label {
            font-size:11px; font-weight:950; letter-spacing:2.4px;
            color:var(--trstar-ink,#365B3B); text-align:center;
        }
        .index-topper-symbol {
            font-size:clamp(26px,4vw,35px); font-weight:950;
            color:var(--trstar-ink,#365B3B); letter-spacing:.7px;
        }
        .index-topper-pill {
            font-size:11px; font-weight:950; letter-spacing:1.1px;
            color:var(--trstar-ink,#365B3B);
            background:linear-gradient(110deg,var(--trstar-light,#B7D7A8),
                var(--trstar-lighter,#DDEBCF)) !important;
            border:1px solid var(--trstar-base,#8FAF72);
            padding:8px 13px; border-radius:999px;
        }
        .index-topper-metric-label {
            font-size:10px; font-weight:850; letter-spacing:1.3px;
            color:var(--trstar-muted,#658B4E);
        }
        .index-topper-metric-value {
            font-size:clamp(21px,3vw,28px); font-weight:950;
            color:var(--trstar-ink,#365B3B); margin-top:5px;
        }
        .index-topper-target { color:var(--trstar-base,#658B4E) !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    render_header_flower_refresh()

    st.title("6thSense-Vardaan")

    market_now = datetime.now(ZoneInfo("Asia/Kolkata"))
    market_open = (
        market_now.weekday() < 5
        and market_now.hour * 60 + market_now.minute >= 9 * 60 + 15
        and market_now.hour * 60 + market_now.minute <= 15 * 60 + 30
    )

    # Load automatic white-font signals and manually saved signals independently.
    try:
        master_bytes = get_cached_header_master_bytes()
        buy_symbols, sell_symbols = get_stock_day_font_signal_symbols(master_bytes)
    except Exception as error:
        buy_symbols, sell_symbols = [], []
        st.warning(f"White-font Stock of the Day signals are temporarily unavailable: {error}")

    try:
        permanent_entries = load_stock_day_manual_entries()
    except Exception as error:
        permanent_entries = []
        st.error(f"Could not load saved manual Stock of the Day signals: {error}")

    manual_symbols = [
        normalize_stock_symbol(item.get("symbol"))
        for item in permanent_entries
        if normalize_stock_symbol(item.get("symbol"))
    ]
    all_symbols = list(dict.fromkeys(buy_symbols + sell_symbols + manual_symbols))
    # Reuse the exact dated Master Excel O2H/O2L source and consecutive-streak rules.
    stock_day_pattern_values = {}
    try:
        pattern_headers, dated_pattern_values = get_trstar_dated_o2l_values(
            master_bytes, all_symbols
        )
        if len(pattern_headers) >= 6:
            o2h_pattern_headers = pattern_headers[:3]
            o2l_pattern_headers = pattern_headers[3:6]
            for pattern_symbol in all_symbols:
                dated_record = dated_pattern_values.get(pattern_symbol, {})
                stock_day_pattern_values[pattern_symbol] = build_o2h_o2l_pattern(
                    dated_record, dated_record, o2h_pattern_headers, o2l_pattern_headers
                )
        else:
            stock_day_pattern_values = {pattern_symbol: "—" for pattern_symbol in all_symbols}
    except Exception:
        stock_day_pattern_values = {pattern_symbol: "—" for pattern_symbol in all_symbols}

    stock_day_ij_values = get_master_ij_values(master_bytes, all_symbols)
    for pattern_symbol in all_symbols:
        stock_day_pattern_values[pattern_symbol] = format_pattern_with_master_ij(
            stock_day_pattern_values.get(pattern_symbol, "—"),
            stock_day_ij_values.get(pattern_symbol),
        )

    if not all_symbols:
        st.info("No Stock of the Day signals are currently saved.")
        return

    with st.spinner(f"Loading prices for {len(all_symbols)} Stock of the Day signals..."):
        quotes = get_trstar_live_prices(all_symbols)

    # Restore missing session Open values for white-font BUY cards.
    font_symbols = list(dict.fromkeys(buy_symbols + sell_symbols))
    missing_open_symbols = []
    for symbol in font_symbols:
        quote = quotes.get(symbol, {})
        try:
            if float(quote.get("open")) > 0:
                continue
        except (TypeError, ValueError):
            pass
        missing_open_symbols.append(symbol)

    if missing_open_symbols:
        fallback_opens = get_stock_day_open_price_fallback(missing_open_symbols)
        for symbol, fallback_open in fallback_opens.items():
            if fallback_open is not None and fallback_open > 0:
                quotes.setdefault(symbol, {})["open"] = fallback_open

    # WHITE-FONT FUNCTION: white font = BUY, Open-based +0.50% target.
    def render_font_signal_group(title, marked_symbols, signal_type):
        st.markdown(
            "<div style='background:#B7D7A8;color:#365B3B;padding:10px 14px;"
            "border-radius:8px;font-size:1.15rem;font-weight:800;margin:8px 0 10px 0;'>"
            + title + "</div>",
            unsafe_allow_html=True,
        )
        for symbol in marked_symbols:
            quote = quotes.get(symbol, {})
            try:
                open_price = float(quote.get("open"))
            except (TypeError, ValueError):
                open_price = 0.0
            if open_price <= 0:
                st.warning(f"Open Price is not available for {symbol}.")
                continue
            target_price = open_price * (
                1.005 if signal_type == "BUY" else 0.995
            )
            target_hit = (
                market_open
                and _stock_day_target_was_achieved(
                    quote, signal_type, target_price
                )
            )
            st.markdown(
                render_stock_day_signal_card(
                    symbol,
                    signal_type,
                    open_price,
                    target_price,
                    target_achieved=target_hit,
                    next_session=not market_open,
                    pattern_value=stock_day_pattern_values.get(symbol, "—"),
                ),
                unsafe_allow_html=True,
            )

    if buy_symbols or sell_symbols:
        st.markdown("### WHITE-FONT STOCK OF THE DAY")
        if buy_symbols and sell_symbols:
            buy_col, sell_col = st.columns(2)
            with buy_col:
                render_font_signal_group("Buy Signal", buy_symbols, "BUY")
            with sell_col:
                render_font_signal_group("Sell Signal", sell_symbols, "SELL")
        elif buy_symbols:
            render_font_signal_group("Buy Signal", buy_symbols, "BUY")
        else:
            render_font_signal_group("Sell Signal", sell_symbols, "SELL")




    # NEW, SEPARATE FUNCTION: manual signals saved from Master Excel admin panel.
    if permanent_entries:
        st.divider()
        permanent_entries = sorted(
            permanent_entries,
            key=lambda record: pattern_sort_key(
                stock_day_pattern_values.get(
                    normalize_stock_symbol(record.get("symbol")), "—"
                ),
                normalize_stock_symbol(record.get("symbol")),
            ),
        )
        for record in permanent_entries:
            symbol = normalize_stock_symbol(record.get("symbol"))
            signal_type = str(record.get("side", "")).upper()
            if not symbol or signal_type not in ("BUY", "SELL"):
                continue
            quote = quotes.get(symbol, {})
            try:
                entry_price = float(record.get("entry") or 0)
            except (TypeError, ValueError):
                entry_price = 0.0
            try:
                target_price = float(record.get("target") or 0)
            except (TypeError, ValueError):
                target_price = 0.0

            target_achieved = bool(record.get("achieved"))
            if (
                not target_achieved and market_open and target_price > 0
                and _stock_day_target_was_achieved(
                    quote, signal_type, target_price
                )
            ):
                try:
                    upsert_stock_day_manual_record(
                        symbol,
                        signal_type,
                        entry_price,
                        target_price,
                        achieved=True,
                    )
                    target_achieved = True
                    record["achieved"] = True
                except Exception as persist_error:
                    st.warning(
                        f"Target status could not be saved for {symbol}: {persist_error}"
                    )

            st.markdown(
                render_stock_day_signal_card(
                    symbol,
                    signal_type,
                    entry_price if entry_price > 0 else None,
                    target_price if target_price > 0 else None,
                    target_achieved=target_achieved,
                    manual_prices=True,
                    pattern_value=stock_day_pattern_values.get(symbol, "—"),
                ),
                unsafe_allow_html=True,
            )

def get_index_toppers_dated_o2l_values(symbols):
    """Return dated O2L headings and values from Master Excel columns U:W."""
    wanted = {normalize_stock_symbol(symbol) for symbol in symbols if normalize_stock_symbol(symbol)}
    if not wanted:
        return [], {}
    workbook = None
    try:
        master_bytes = get_autogreen_master_bytes()
        if not master_bytes:
            return [], {}
        workbook = load_workbook(io.BytesIO(master_bytes), data_only=True, read_only=True)
        ws = next((sheet for sheet in workbook.worksheets if sheet.title.strip().casefold() == "autogreen"), None)
        if ws is None:
            ws = next((sheet for sheet in workbook.worksheets if "autogreen" in sheet.title.casefold()), None)
        if ws is None:
            return [], {}
        columns = (21, 22, 23)
        headers = [str(ws.cell(1, col).value or "").strip() or f"Column {col} O2L" for col in columns]
        values = {}
        for row in ws.iter_rows(min_row=2, values_only=True):
            symbol = normalize_stock_symbol(row[0] if row else None)
            if symbol not in wanted:
                continue
            record = {}
            for header, col in zip(headers, columns):
                value = row[col - 1] if len(row) >= col else None
                if value is None or str(value).strip() == "":
                    record[header] = "—"
                else:
                    try:
                        number = float(str(value).replace(",", "").replace("%", "").replace("−", "-").strip())
                        record[header] = f"{number:+.2f}"
                    except (TypeError, ValueError):
                        record[header] = str(value).strip()
            values[symbol] = record
        return headers, values
    except Exception:
        return [], {}
    finally:
        if workbook is not None:
            workbook.close()

def render_index_toppers_dashboard():
    """Rank the three requested NSE indices and build the live Top Choice card."""

    # Use the single glowing full-app Refresh control in the original button position.

    st.markdown("""
    <style>
    /* Complete Pistachio theme for the Index Toppers dashboard. */
    .stApp {
        background:radial-gradient(ellipse at 8% 0%,#DDEBCF 0%,transparent 44%),
                   linear-gradient(135deg,#F4F8EF 0%,#DDEBCF 52%,#FBFDF7 100%) !important;
        color:#365B3B !important;
    }
    [data-testid="stHeader"] {
        background:rgba(247,240,234,.97) !important;
        border-bottom:1px solid #C8DDB5 !important;
    }
    /* Unified Pistachio sidebar matching every dashboard. */
    [data-testid="stSidebar"] {
        background:linear-gradient(180deg,#FBFDF7 0%,#F4F8EF 58%,#E7F0D9 100%) !important;
        border-right:1.5px solid #C8DDB5 !important;
        box-shadow:inset -6px 0 18px rgba(138,86,56,.07) !important;
    }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"],
    [data-testid="stSidebar"] [data-testid="stWidgetLabel"] {
        color:#365B3B !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label {
        border:1px solid #C8DDB5 !important;
        border-radius:10px !important;
        background:linear-gradient(135deg,#FBFDF7 0%,#F4F8EF 100%) !important;
        box-shadow:0 2px 7px rgba(74,43,32,.07) !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:hover {
        border-color:#C8DDB5 !important;
        background:linear-gradient(110deg,#F4F8EF 0%,#DDEBCF 100%) !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {
        border:1.5px solid #C8DDB5 !important;
        background:linear-gradient(110deg,#DDEBCF 0%,#F4F8EF 100%) !important;
        box-shadow:inset 4px 0 0 #658B4E,0 3px 10px rgba(74,43,32,.10) !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label p {
        color:#365B3B !important;
        font-weight:750 !important;
    }
    [data-testid="stSidebar"] .stButton > button,
    [data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button {
        border:1px solid #8FAF72 !important;
        color:#365B3B !important;
        background:linear-gradient(135deg,#FBFDF7 0%,#DDEBCF 100%) !important;
        box-shadow:0 3px 9px rgba(74,43,32,.08) !important;
    }
    [data-testid="stSidebar"] .stButton > button:hover,
    [data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button:hover {
        border-color:#658B4E !important;
        background:linear-gradient(110deg,#DDEBCF 0%,#B7D7A8 100%) !important;
        color:#365B3B !important;
    }
    [data-testid="stSidebar"] input,
    [data-testid="stSidebar"] textarea,
    [data-testid="stSidebar"] [data-baseweb="select"] > div {
        border-color:#C8DDB5 !important;
        background:#FBFDF7 !important;
        color:#365B3B !important;
    }
    h1,h2,h3,p,[data-testid="stMarkdownContainer"] {color:#365B3B;}
    [data-testid="stDataFrame"],[data-testid="stTable"] {
        border:1px solid #C8DDB5 !important;
        border-radius:12px !important;
    }
    /* Match Signal's light expander and white table surface in Index Toppers. */
    div[data-testid="stExpander"] {
        background:#FBFDF7 !important;
        border:1px solid #C8DDB5 !important;
        border-radius:14px !important;
        overflow:hidden !important;
    }
    div[data-testid="stExpander"] summary {
        background:#F4F8EF !important;
        color:#365B3B !important;
        font-weight:700 !important;
    }
    div[data-testid="stExpander"] summary:hover {
        background:#DDEBCF !important;
    }
    div[data-testid="stExpander"] [data-testid="stExpanderDetails"] {
        background:#FBFDF7 !important;
        color:#365B3B !important;
        border-top:1px solid #C8DDB5 !important;
    }
    [data-testid="stMainBlockContainer"] .stButton > button,
    [data-testid="stMainBlockContainer"] [data-testid="stDownloadButton"] button {
        border:1px solid #658B4E !important;
        color:#FFF4EB !important;
        background:linear-gradient(110deg,#365B3B 0%,#658B4E 55%,#658B4E 100%) !important;
        box-shadow:0 5px 14px rgba(74,43,32,.18) !important;
        border-radius:10px !important;
    }
    [data-testid="stMainBlockContainer"] .stButton > button:hover,
    [data-testid="stMainBlockContainer"] [data-testid="stDownloadButton"] button:hover {
        border-color:#8FAF72 !important;
        filter:brightness(1.08) !important;
    }
    .index-topper-hero {
        padding:23px 25px;margin:5px 0 18px;border-radius:20px;
        color:#365B3B;border:1px solid #8FAF72;
        background:linear-gradient(135deg,#EAF4DF 0%,#DDEBCF 55%,#CFE3B9 100%);
        box-shadow:0 12px 30px rgba(54,91,59,.12),inset 0 1px 0 rgba(255,255,255,.35);
    }
    .index-topper-kicker {font-size:10px;font-weight:900;letter-spacing:2.5px;color:#365B3B;}
    .index-topper-title {font-size:clamp(27px,4vw,36px);font-weight:950;line-height:1.12;margin:7px 0;color:#365B3B;}
    .index-topper-sub {font-size:13px;line-height:1.55;color:#365B3B;}
    /* BUY / TOP CHOICE card: consistent light Pistachio dashboard theme */
    .index-topper-card {
        position:relative;overflow:hidden;margin:12px 0 20px;padding:23px 24px;border-radius:20px;
        color:#365B3B;border:2px solid #8FAF72;
        background:linear-gradient(135deg,#FBFDF7 0%,#F4F8EF 42%,#DDEBCF 100%);
        box-shadow:0 10px 28px rgba(101,139,78,.18),0 0 18px rgba(183,215,168,.24);
    }
    /* Index Toppers uses the same alphabet-tinted card and thin shimmering outline as TR.Star. */
    .index-topper-card[style*="--trstar-card-light"] {
        background-image:linear-gradient(135deg,var(--trstar-card-light) 0%,var(--trstar-card-lighter) 52%,var(--trstar-card-soft) 100%) !important;
        background-color:var(--trstar-card-light) !important;
    }
    @property --index-topper-border-angle {
        syntax: "<angle>";
        inherits: false;
        initial-value: 0deg;
    }
    @keyframes indexTopperBorderShimmer {
        to { --index-topper-border-angle:360deg; }
    }
    .index-topper-card[style*="--trstar-base"] {
        border:1px solid var(--trstar-base) !important;
        position:relative;
    }
    /* Index Toppers signal card: make the stock's A-Z colour visible throughout the card. */
    .index-topper-card[style*="--trstar-base"] .index-topper-symbol,
    .index-topper-card[style*="--trstar-base"] .index-topper-metric-value,
    .index-topper-card[style*="--trstar-base"] .index-topper-target {
        color:var(--trstar-base) !important;
    }
    .index-topper-card[style*="--trstar-base"] .index-topper-metric-label {
        color:var(--trstar-base) !important;
        opacity:0.88;
    }
    .index-topper-card[style*="--trstar-base"] .index-topper-pill {
        color:var(--trstar-ink,#365B3B) !important;
        background:linear-gradient(110deg,var(--trstar-light),var(--trstar-lighter)) !important;
        border-color:var(--trstar-base) !important;
    }
    .index-topper-card[style*="--trstar-base"]::after {
        content:"";
        position:absolute;
        inset:-1px;
        padding:1px;
        border-radius:inherit;
        pointer-events:none;
        background:conic-gradient(from var(--index-topper-border-angle),var(--trstar-base) 0deg 292deg,#FFFFFF 322deg,var(--trstar-base) 350deg 360deg);
        -webkit-mask:linear-gradient(#fff 0 0) content-box,linear-gradient(#fff 0 0);
        -webkit-mask-composite:xor;
        mask:linear-gradient(#fff 0 0) content-box,linear-gradient(#fff 0 0);
        mask-composite:exclude;
        animation:indexTopperBorderShimmer 3.8s linear infinite;
    }
    @media (prefers-reduced-motion:reduce) {
        .index-topper-card[style*="--trstar-base"]::after { animation:none !important; }
    }
    .index-topper-card-label {font-size:11px;font-weight:950;letter-spacing:2.4px;color:#365B3B;text-align:center;}
    .index-topper-symbol {font-size:clamp(26px,4vw,35px);font-weight:950;color:#365B3B;letter-spacing:.7px;}
    .index-topper-pill {font-size:11px;font-weight:950;letter-spacing:1.1px;color:#365B3B;
        background:linear-gradient(110deg,#B7D7A8,#DDEBCF);border:1px solid #8FAF72;padding:8px 13px;border-radius:999px;}
    .index-topper-metric-label {font-size:10px;font-weight:850;letter-spacing:1.3px;color:#658B4E;}
    .index-topper-metric-value {font-size:clamp(21px,3vw,28px);font-weight:950;color:#365B3B;margin-top:5px;}
    .index-topper-target {color:#658B4E !important;}
    .index-topper-table-wrap {overflow-x:auto;border:1px solid #C8DDB5;border-radius:12px;background:#F4F8EF;}
    .index-topper-table {width:100%;min-width:900px;border-collapse:collapse;color:#365B3B;}
    .index-topper-table th {padding:11px 12px;text-align:left;white-space:nowrap;background:linear-gradient(110deg,#B7D7A8,#DDEBCF);
        color:#365B3B;font-size:12px;font-weight:900;border-bottom:2px solid #658B4E;}
    .index-topper-table td {padding:10px 12px;white-space:nowrap;font-size:12px;font-weight:650;border-bottom:1px solid #C8DDB5;}
    .index-topper-table tr:nth-child(even) {background:#F4F8EF;}
    .index-topper-table tr.top-three {background:#DDEBCF;font-weight:850;}
    .index-topper-table tr.top-choice {background:#8FAF72;font-weight:950;}
    .index-topper-section {color:#658B4E;font-size:14px;font-weight:900;letter-spacing:1px;margin:18px 0 9px;}
    [data-testid="stMainBlockContainer"] {
        --signal-nav-border:#C8DDB5;
        --signal-nav-accent:#658B4E;
        --signal-nav-soft:#DDEBCF;
        --signal-nav-canvas:#E7F0D9;
        --signal-nav-text:#365B3B;
    }
    

    [data-testid="stMainBlockContainer"] { padding-top: 3.5rem !important; }
    .block-container { padding-top: 3.5rem !important; }
    h1 { position: relative; }
        
        @keyframes dependentSignalShimmer {
            0% { background-position:0% 50%; filter:brightness(1); }
            50% { background-position:100% 50%; filter:brightness(1.12); }
            100% { background-position:0% 50%; filter:brightness(1); }
        }
        </style>
    """, unsafe_allow_html=True)

    render_header_flower_refresh()

    st.title("6thSense-Vardaan")
    _index_toppers_updated_at = datetime.now(ZoneInfo("Asia/Kolkata"))
    st.caption(
        "Last updated: "
        + _index_toppers_updated_at.strftime("%d %b %Y, %I:%M:%S %p")
        + " IST"
    )


    index_specs = [
        ("NIFTY 50", "50"),
        ("NIFTY NEXT 50", "NEXT 50"),
        ("NIFTY MIDCAP 50", "MID 50"),
    ]

    try:
        index_groups = load_github_index_groups()
        missing_groups = [label for label, key in index_specs if key not in index_groups]
        if missing_groups:
            raise ValueError("Constituent list is missing: " + ", ".join(missing_groups))

        candidates = []
        loser_candidates = []
        index_totals = {}
        symbols = []
        for index_label, group_key in index_specs:
            for member in index_groups[group_key]:
                symbol = normalize_stock_symbol(member.get("NSE Symbol"))
                if symbol and symbol not in symbols:
                    symbols.append(symbol)

        with st.spinner("Fetching live quotes for the three indices..."):
            quotes = get_autogreen_live_prices(tuple(symbols))

        for index_label, group_key in index_specs:
            index_rows = []
            for member in index_groups[group_key]:
                symbol = normalize_stock_symbol(member.get("NSE Symbol"))
                quote = quotes.get(symbol, {})
                change = quote.get("change_pct")
                if not symbol or change is None:
                    continue
                index_rows.append({
                    "Index": index_label,
                    "Stock Name": symbol,
                    "% Chg": float(change),
                    "Price": quote.get("price"),
                    "Open": quote.get("open"),
                    "High": quote.get("high"),
                    "Low": quote.get("low"),
                    "TR.t": quote.get("tr_t"),
                    "TR.y": quote.get("tr_y"),
                    "TR.py": quote.get("tr_py"),
                    "TR7": quote.get("tr7"),
                    "TR20": quote.get("tr20"),
                })
            index_rows.sort(key=lambda row: row["% Chg"], reverse=True)

            # Calculate O2L/O2H for every live constituent before selecting
            # the five gainers, so the heading totals represent the full index.
            for row in index_rows:
                open_price = row.get("Open")
                low_price = row.get("Low")
                high_price = row.get("High")
                if open_price is not None and open_price > 0 and low_price is not None:
                    row["O2L%"] = ((low_price - open_price) / open_price) * 100
                else:
                    row["O2L%"] = None
                if open_price is not None and open_price > 0 and high_price is not None:
                    row["O2H%"] = ((high_price - open_price) / open_price) * 100
                else:
                    row["O2H%"] = None

            index_totals[index_label] = {
                "change": sum(row["% Chg"] for row in index_rows if row.get("% Chg") is not None),
                "o2l": sum(row["O2L%"] for row in index_rows if row.get("O2L%") is not None),
                "o2h": sum(row["O2H%"] for row in index_rows if row.get("O2H%") is not None),
                # Count across all live-quoted constituents in this index, not only the five displayed rows.
                "o2l_below_minus_2": sum(
                    1 for row in index_rows
                    if row.get("O2L%") is not None and row["O2L%"] < -2.0
                ),
                "o2h_above_plus_2": sum(
                    1 for row in index_rows
                    if row.get("O2H%") is not None and row["O2H%"] > 2.0
                ),
            }
            candidates.extend(index_rows[:5])
            loser_candidates.extend(index_rows[-5:])

        # Load Master values for all candidates before selection so Avg.O2L.4
        # can control each stock's individual Open-based price cap.
        index_toppers_master_values = get_index_toppers_master_values(
            tuple(dict.fromkeys(
                [row["Stock Name"] for row in candidates]
                + [row["Stock Name"] for row in loser_candidates]
            ))
        )
        master_values = index_toppers_master_values

        def get_numeric_avg_o2l4(stock_row):
            master_row = master_values.get(
                normalize_stock_symbol(stock_row["Stock Name"]), {}
            )
            raw_value = master_row.get("16< D-B / Avg.4", "—")
            match = re.search(
                r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)",
                str(raw_value).replace("−", "-").replace(",", ""),
            )
            try:
                return float(match.group(0)) if match else None
            except (TypeError, ValueError):
                return None

        for candidate in candidates:
            candidate["_avg_o2l4_numeric"] = get_numeric_avg_o2l4(candidate)

        # Rank all candidates by lowest (most negative) O2L%.
        o2l_ranked = sorted(
            [row for row in candidates if row.get("O2L%") is not None],
            key=lambda row: row["O2L%"]
        )
        lowest_three = o2l_ranked[:3]
        next_two = o2l_ranked[3:5]

        def get_eligible_stocks(stock_rows):
            eligible_rows = []
            for row in stock_rows:
                open_price = row.get("Open")
                live_price = row.get("Price")
                if (
                    open_price is None or open_price <= 0
                    or live_price is None
                    or row.get("O2H%") is None
                ):
                    continue

                # Avg.O2L.4 below -3.00 gives this stock its own +1.50% cap.
                cap_multiplier = (
                    1.015 if row.get("_avg_o2l4_numeric") is not None
                    and row["_avg_o2l4_numeric"] < -3.00 else 1.01
                )
                row["_open_cap_multiplier"] = cap_multiplier

                # New Index Toppers filter: live % change must be strictly below +2.00%.
                if (
                    open_price < live_price < open_price * cap_multiplier
                    and row.get("% Chg") is not None
                    and row["% Chg"] < 2.00
                ):
                    eligible_rows.append(row)

            eligible_rows.sort(
                key=lambda row: (round(row["O2H%"], 8), row["% Chg"])
            )
            return eligible_rows

        # First attempt: the three lowest O2L% stocks.
        primary_eligible = get_eligible_stocks(lowest_three)
        fallback_mode = False
        fallback_eligible = []

        # If none qualifies, check the next two lowest O2L% stocks (#4 and #5).
        if not primary_eligible:
            fallback_eligible = get_eligible_stocks(next_two)
            if fallback_eligible:
                fallback_mode = True

        eligible = primary_eligible if primary_eligible else fallback_eligible
        top_choice = eligible[0] if eligible else None
        highlighted_candidates = lowest_three + (next_two if fallback_mode else [])

        st.session_state['_index_toppers_pistachio_mode'] = bool(fallback_mode)

        if fallback_mode:
            st.markdown("""
            <style>
            :root { --brand-flower-color:#8FAF72 !important; }
            .stApp {
                background:radial-gradient(ellipse at 8% 0%,#E7F0D9 0%,transparent 44%),
                           linear-gradient(135deg,#F4F8EF 0%,#DDEBCF 52%,#FBFDF7 100%) !important;
                color:#365B3B !important;
            }
            [data-testid="stHeader"] {
                background:rgba(255,247,237,.97) !important;
                border-bottom:1px solid #8FAF72 !important;
            }
            [data-testid="stMainBlockContainer"] {
                --signal-nav-border:#B7D7A8;
                --signal-nav-accent:#658B4E;
                --signal-nav-soft:#DDEBCF;
                --signal-nav-canvas:#F4F8EF;
                --signal-nav-text:#365B3B;
            }
            .index-topper-hero {
                border-color:#8FAF72 !important;
                background:radial-gradient(circle at 88% 12%,rgba(255,255,255,.28),transparent 27%),
                           linear-gradient(115deg,#365B3B 0%,#658B4E 48%,#4D7440 100%) !important;
                box-shadow:0 14px 34px rgba(194,65,12,.22),inset 0 1px 0 rgba(255,255,255,.18) !important;
            }
            .index-topper-kicker { color:#C8DDB5 !important; }
            .index-topper-metric-label { color:var(--trstar-muted,#C8DDB5) !important; }
            .index-topper-sub { color:#DDEBCF !important; }
            .index-topper-card-label { color:var(--trstar-ink,#C8DDB5) !important; }
            .index-topper-pill {
                color:var(--trstar-ink,#365B3B) !important;
                background:linear-gradient(110deg,var(--trstar-light,#DDEBCF),var(--trstar-lighter,#B7D7A8)) !important;
                border-color:var(--trstar-base,#8FAF72) !important;
            }
            .index-topper-target { color:var(--trstar-base,#C8DDB5) !important; }
            .index-topper-table-wrap { border-color:#8FAF72 !important; background:#F4F8EF !important; }
            .index-topper-table { color:#365B3B !important; }
            .index-topper-table th {
                background:linear-gradient(110deg,#B7D7A8,#DDEBCF) !important;
                color:#365B3B !important;border-bottom-color:#658B4E !important;
            }
            .index-topper-table td { border-bottom-color:#C8DDB5 !important; }
            .index-topper-table tr:nth-child(even) { background:#F4F8EF !important; }
            .index-topper-table tr.top-three { background:#DDEBCF !important; }
            .index-topper-table tr.top-choice { background:#B7D7A8 !important; }
            .index-topper-section { color:#4D7440 !important; }
            div[data-testid="stExpander"] { border-color:#B7D7A8 !important; }
            div[data-testid="stExpander"] summary {
                background:#F4F8EF !important;color:#365B3B !important;
            }
            div[data-testid="stExpander"] summary:hover { background:#DDEBCF !important; }
            div[data-testid="stExpander"] [data-testid="stExpanderDetails"] {
                background:#FFFFFF !important;color:#365B3B !important;
                border-top-color:#C8DDB5 !important;
            }
            [data-testid="stMainBlockContainer"] .stButton > button,
            [data-testid="stMainBlockContainer"] [data-testid="stDownloadButton"] button {
                border-color:#658B4E !important;color:#F4F8EF !important;
                background:linear-gradient(110deg,#365B3B 0%,#658B4E 55%,#8FAF72 100%) !important;
                box-shadow:0 5px 14px rgba(194,65,12,.2) !important;
            }
            [data-testid="stMainBlockContainer"] .stButton > button:hover,
            [data-testid="stMainBlockContainer"] [data-testid="stDownloadButton"] button:hover {
                border-color:#B7D7A8 !important;filter:brightness(1.08) !important;
            }

            /* Pistachio applies to the #4/#5 fallback stock dashboard surfaces. */
            [data-testid="stSidebar"] {background:linear-gradient(180deg,#FBFDF7 0%,#F4F8EF 58%,#E7F0D9 100%) !important;border-right:1.5px solid #C8DDB5 !important;}
            [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],[data-testid="stSidebar"] label,[data-testid="stSidebar"] [data-testid="stWidgetLabel"] {color:#365B3B !important;}
            [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label {border-color:#C8DDB5 !important;background:linear-gradient(135deg,#FFFFFF,#F4F8EF) !important;}
            [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {border-color:#8FAF72 !important;background:#DDEBCF !important;box-shadow:inset 4px 0 0 #658B4E,0 3px 10px rgba(54,91,59,.12) !important;}
            [data-testid="stSidebar"] .stButton > button,[data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button {border-color:#8FAF72 !important;color:#365B3B !important;background:linear-gradient(135deg,#FFFFFF,#DDEBCF) !important;}
            [data-testid="stSidebar"] .stButton > button:hover,[data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button:hover {background:linear-gradient(110deg,#DDEBCF,#B7D7A8) !important;}
            [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label {border-color:#C8DDB5 !important;background:linear-gradient(135deg,#FFFFFF,#F4F8EF) !important;}
            [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {border-color:#8FAF72 !important;background:#DDEBCF !important;box-shadow:inset 4px 0 0 #658B4E,0 3px 10px rgba(54,91,59,.12) !important;}
            [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label,[data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label * {color:#365B3B !important;-webkit-text-fill-color:#365B3B !important;}
            </style>
            """, unsafe_allow_html=True)


        # Build the display table rows first. The Top Choice card reads its
        # two Master metrics directly from this same table row.
        master_values = index_toppers_master_values
        # Load dated O2H/O2L and Master I/J values for both Gainers and Losers.
        index_toppers_symbols = list(dict.fromkeys(
            [row["Stock Name"] for row in candidates]
            + [row["Stock Name"] for row in loser_candidates]
        ))
        dated_headers, dated_values = get_index_toppers_dated_o2l_values(
            index_toppers_symbols
        )
        # Reuse the exact dated O2H source columns and formatting from TR.Star (Master K:M).
        dated_o2h_all_headers, dated_o2h_all_values = get_trstar_dated_o2l_values(
            get_autogreen_master_bytes(),
            index_toppers_symbols,
        )
        dated_o2h_headers = dated_o2h_all_headers[:3]
        index_ij_values = get_master_ij_values(
            get_autogreen_master_bytes(), index_toppers_symbols
        )
        table_rows = []
        for row in candidates:
            symbol_key = normalize_stock_symbol(row["Stock Name"])
            dated_o2h_record = dated_o2h_all_values.get(symbol_key, {})
            dated_o2l_record = dated_values.get(symbol_key, {})
            base_pattern = build_o2h_o2l_pattern(
                dated_o2h_record, dated_o2l_record,
                dated_o2h_headers, dated_headers,
            )
            pattern_value = format_pattern_with_master_ij(
                base_pattern, index_ij_values.get(symbol_key)
            )
            table_rows.append({
                "Stock Name": row["Stock Name"],
                "3+3 Pattern": pattern_value,
                "Index": row["Index"],
                "% Chg": row["% Chg"],
                "Price": row.get("Price"),
                "O2L%": row.get("O2L%"),
                "O2H%": row.get("O2H%"),
                "Open": row.get("Open"),
                "High": row.get("High"),
                "Low": row.get("Low"),
                "TR.t": row.get("TR.t"),
                "TR.y": row.get("TR.y"),
                "TR.py": row.get("TR.py"),
                "TR7": row.get("TR7"),
                "TR20": row.get("TR20"),
                **{header: dated_o2h_record.get(header, "—") for header in dated_o2h_headers},
                **dated_values.get(symbol_key, {}),
                "Avg.O2L.4": f'({master_values.get(symbol_key, {}).get("16< D-B / Avg.4", "—")})',
                "Avg.O2H.4": f'({master_values.get(symbol_key, {}).get("16> C-B / Avg.4", "—")})',
            })

        loser_table_rows = []
        for row in loser_candidates:
            symbol_key = normalize_stock_symbol(row["Stock Name"])
            dated_o2h_record = dated_o2h_all_values.get(symbol_key, {})
            dated_o2l_record = dated_values.get(symbol_key, {})
            # Bottom 5 pattern: count consecutive dated values from newest
            # backwards. O2L uses > -0.50%; O2H uses > +1.00%.
            def _count_bottom_streak(record, headers, threshold):
                count = 0
                for header in (headers or [])[:3]:
                    raw = (record or {}).get(header)
                    try:
                        number = float(
                            str(raw).replace(",", "").replace("%", "")
                            .replace("+", "").replace("−", "-").strip()
                        )
                    except (TypeError, ValueError):
                        break
                    if number > threshold:
                        count += 1
                    else:
                        break
                return count

            o2l_streak = _count_bottom_streak(
                dated_o2l_record, dated_headers, -0.50
            )
            o2h_streak = _count_bottom_streak(
                dated_o2h_record, dated_o2h_headers, 1.00
            )
            bottom_base_pattern = f"{o2l_streak}+{o2h_streak}"
            pattern_value = format_pattern_with_master_ij(
                bottom_base_pattern, index_ij_values.get(symbol_key)
            )
            loser_table_rows.append({
                "Stock Name": row["Stock Name"],
                "3+3 Pattern": pattern_value,
                "Index": row["Index"],
                "% Chg": row["% Chg"],
                "Price": row.get("Price"),
                "O2L%": row.get("O2L%"),
                "O2H%": row.get("O2H%"),
                "Open": row.get("Open"),
                "High": row.get("High"),
                "Low": row.get("Low"),
                "TR.t": row.get("TR.t"),
                "TR.y": row.get("TR.y"),
                "TR.py": row.get("TR.py"),
                "TR7": row.get("TR7"),
                "TR20": row.get("TR20"),
                **{header: dated_o2h_record.get(header, "—") for header in dated_o2h_headers},
                **dated_o2l_record,
                "Avg.O2L.4": f'({master_values.get(symbol_key, {}).get("16< D-B / Avg.4", "—")})',
                "Avg.O2H.4": f'({master_values.get(symbol_key, {}).get("16> C-B / Avg.4", "—")})',
            })

        _pattern_by_symbol = {
            normalize_stock_symbol(item.get("Stock Name")): item.get("3+3 Pattern", "—")
            for item in table_rows + loser_table_rows
        }

        # 20D HL-based Index Toppers signal card.
        # BUY requires proximity to the 20-day high plus a T1-T5 index rank.
        # SELL requires proximity to the 20-day low plus a B1-B5 index rank.
        hl_signal_rows = []
        try:
            # Load index constituents in this dashboard scope. The similarly
            # named mapping in 20D HL Signal belongs to a different function.
            _hl_index_groups = load_github_index_groups()
            index_members = {
                "Nifty 50": [item["NSE Symbol"] for item in _hl_index_groups.get("50", [])],
                "Nifty Next 50": [item["NSE Symbol"] for item in _hl_index_groups.get("NEXT 50", [])],
                "Nifty Midcap 50": [item["NSE Symbol"] for item in _hl_index_groups.get("MID 50", [])],
            }
            # Always fetch every official constituent before calculating T1-T5 / B1-B5.
            # The visible Index Toppers candidate list may be filtered and is not a safe rank universe.
            _all_hl_members = list(dict.fromkeys(
                normalize_stock_symbol(item)
                for _members in index_members.values()
                for item in _members
                if normalize_stock_symbol(item)
            ))
            hl_symbols = list(dict.fromkeys(
                [normalize_stock_symbol(item) for item in symbols if normalize_stock_symbol(item)]
                + _all_hl_members
            ))
            hl_data = get_20d_hl_signal_data(hl_symbols)
            if not hl_data.empty:
                hl_rank_labels = {}
                # Rank every official index constituent, independently of 20D history.
                # The 20D history is used only later to decide which stocks can
                # produce a BUY/SELL signal card, never to change T1-T5/B1-B5.
                try:
                    _hl_rank_quotes = get_autogreen_live_prices(tuple(_all_hl_members))
                except Exception:
                    _hl_rank_quotes = {}
                _hl_live_changes = {}
                for _quote_symbol, _quote in (_hl_rank_quotes or {}).items():
                    _normalized_quote_symbol = normalize_stock_symbol(_quote_symbol)
                    _quote_change = pd.to_numeric(
                        (_quote or {}).get("change_pct"), errors="coerce"
                    )
                    if _normalized_quote_symbol and pd.notna(_quote_change):
                        _hl_live_changes[_normalized_quote_symbol] = float(_quote_change)

                _hl_rank_data = pd.DataFrame({
                    "_normalized_symbol": _all_hl_members
                })
                _hl_rank_data["_pct_chg_rank"] = _hl_rank_data[
                    "_normalized_symbol"
                ].map(_hl_live_changes)

                # If a live quote is missing for a constituent, use its
                # daily % Chg from the already-fetched 20D history as fallback.
                # Live quote values always take priority when available.
                _hl_history_changes = {}
                for _history_row in hl_data.to_dict("records"):
                    _history_symbol = normalize_stock_symbol(
                        _history_row.get("Symbol")
                    )
                    _history_change = pd.to_numeric(
                        _history_row.get("% Chg"), errors="coerce"
                    )
                    if _history_symbol and pd.notna(_history_change):
                        _hl_history_changes[_history_symbol] = float(_history_change)
                _hl_rank_data["_pct_chg_rank"] = _hl_rank_data[
                    "_pct_chg_rank"
                ].combine_first(
                    _hl_rank_data["_normalized_symbol"].map(_hl_history_changes)
                )

                for _index_name, _members in index_members.items():
                    _member_symbols = {
                        normalize_stock_symbol(item) for item in _members
                        if normalize_stock_symbol(item)
                    }
                    _index_rows = _hl_rank_data[
                        _hl_rank_data["_normalized_symbol"].isin(_member_symbols)
                    ].dropna(subset=["_pct_chg_rank"]).drop_duplicates("_normalized_symbol")

                    _top_movers = _index_rows.sort_values(
                        ["_pct_chg_rank", "_normalized_symbol"],
                        ascending=[False, True], kind="stable"
                    ).head(5)
                    for _rank, _symbol in enumerate(
                        _top_movers["_normalized_symbol"].tolist(), start=1
                    ):
                        hl_rank_labels.setdefault(_symbol, []).append(f"T{_rank}, {_index_name}")

                    _bottom_movers = _index_rows.sort_values(
                        ["_pct_chg_rank", "_normalized_symbol"],
                        ascending=[True, True], kind="stable"
                    ).head(5)
                    for _rank, _symbol in enumerate(
                        _bottom_movers["_normalized_symbol"].tolist(), start=1
                    ):
                        hl_rank_labels.setdefault(_symbol, []).append(f"B{_rank}, {_index_name}")

                for _, _hl_row in hl_data.iterrows():
                    _symbol = normalize_stock_symbol(_hl_row.get("Symbol"))
                    _high_distance = pd.to_numeric(_hl_row.get("20D High Distance"), errors="coerce")
                    _low_distance = pd.to_numeric(_hl_row.get("20D Low Distance"), errors="coerce")
                    # Use the same index-specific live % Chg T/B ranks shown in 20D HL.
                    _rank_labels = hl_rank_labels.get(_symbol, [])
                    _index_row = next(
                        (item for item in candidates + loser_candidates
                         if normalize_stock_symbol(item.get("Stock Name")) == _symbol),
                        {},
                    )
                    if pd.notna(_high_distance) and abs(float(_high_distance)) <= 1.0:
                        # BUY eligibility is restricted to T1-T5; distance selects within that group.
                        _buy_ranks = [label for label in _rank_labels if re.match(r"^T[1-5],", str(label))]
                        if _buy_ranks:
                            hl_signal_rows.append({
                                "signal": "BUY", "symbol": _symbol,
                                "distance": float(_high_distance),
                                "rank": " | ".join(_buy_ranks) or "—",
                                "price": _hl_row.get("Live Price"),
                                "previous_close": _hl_row.get("Previous Close"),
                                "index": _index_row.get("Index", ""),
                                "pattern": _pattern_by_symbol.get(_symbol, "—"),
                                "target_price": _hl_row.get("20D Highest High"),
                                "details": {
                                    "D-B": _index_row.get("D-B"),
                                    "C-B": _index_row.get("C-B"),
                                    "O2L%": _index_row.get("O2L%"),
                                    "O2H%": _index_row.get("O2H%"),
                                },
                            })
                    if pd.notna(_low_distance) and abs(float(_low_distance)) <= 1.0:
                        # SELL eligibility is restricted to B1-B5; distance selects within that group.
                        _sell_ranks = [label for label in _rank_labels if re.match(r"^B[1-5],", str(label))]
                        if _sell_ranks:
                            hl_signal_rows.append({
                                "signal": "SELL", "symbol": _symbol,
                                "distance": float(_low_distance),
                                "rank": " | ".join(_sell_ranks) or "—",
                                "price": _hl_row.get("Live Price"),
                                "previous_close": _hl_row.get("Previous Close"),
                                "index": _index_row.get("Index", ""),
                                "pattern": _pattern_by_symbol.get(_symbol, "—"),
                                "target_price": _hl_row.get("20D Lowest Low"),
                                "details": {
                                    "D-B": _index_row.get("D-B"),
                                    "C-B": _index_row.get("C-B"),
                                    "O2L%": _index_row.get("O2L%"),
                                    "O2H%": _index_row.get("O2H%"),
                                },
                            })
            if hl_signal_rows:
                # Pin the first BUY/SELL stock for the trading session.
                # A smaller-distance stock must not replace it during refresh.
                # Once the first stock reaches +/-3% from previous close,
                # permanently reveal the next-best qualifying stock for the session.
                _display_signals = []
                _signal_session = datetime.now().strftime("%Y%m%d")
                for _signal_type in ("BUY", "SELL"):
                    _matching_signals = sorted(
                        [
                            item for item in hl_signal_rows
                            if item.get("signal") == _signal_type
                        ],
                        # Select the stock closest to the 20-day high/low.
                        # Use absolute distance so a negative BUY breakout distance
                        # does not incorrectly outrank a stock that is closer.
                        key=lambda item: abs(float(item["distance"])),
                    )
                    if not _matching_signals:
                        continue

                    _active_key = (
                        "index_topper_20d_hl_active_" + _signal_session + "_" + _signal_type
                    )
                    _active_symbol = st.session_state.get(_active_key)
                    # Always promote the currently lowest-distance qualifying stock.
                    # Keep the current card only while it remains the best candidate.
                    _active_signal = _matching_signals[0]
                    if _active_signal["symbol"] != _active_symbol:
                        st.session_state[_active_key] = _active_signal["symbol"]
                        # A new best-distance primary starts a fresh second-card sequence.
                        st.session_state.pop(
                            "index_topper_20d_hl_second_enabled_" + _signal_session + "_" + _signal_type,
                            None,
                        )
                        st.session_state.pop(
                            "index_topper_20d_hl_second_symbol_" + _signal_session + "_" + _signal_type,
                            None,
                        )

                    _display_signals.append(_active_signal)
                    _first_price = pd.to_numeric(_active_signal.get("price"), errors="coerce")
                    _first_previous_close = pd.to_numeric(
                        _active_signal.get("previous_close"), errors="coerce"
                    )
                    _three_percent_achieved = False
                    if (
                        pd.notna(_first_price)
                        and pd.notna(_first_previous_close)
                        and float(_first_previous_close) > 0
                    ):
                        _three_percent_level = float(_first_previous_close) * (
                            1.03 if _signal_type == "BUY" else 0.97
                        )
                        _three_percent_achieved = (
                            float(_first_price) >= _three_percent_level
                            if _signal_type == "BUY"
                            else float(_first_price) <= _three_percent_level
                        )

                    _second_enabled_key = (
                        "index_topper_20d_hl_second_enabled_"
                        + _signal_session + "_" + _signal_type
                    )
                    if _three_percent_achieved:
                        st.session_state[_second_enabled_key] = True

                    if st.session_state.get(_second_enabled_key) and len(_matching_signals) > 1:
                        _second_symbol_key = (
                            "index_topper_20d_hl_second_symbol_"
                            + _signal_session + "_" + _signal_type
                        )
                        _second_symbol = st.session_state.get(_second_symbol_key)
                        _second_signal = next(
                            (
                                item for item in _matching_signals
                                if item["symbol"] != _active_signal["symbol"]
                                and item["symbol"] == _second_symbol
                            ),
                            None,
                        )
                        if _second_signal is None:
                            _second_signal = next(
                                (
                                    item for item in _matching_signals
                                    if item["symbol"] != _active_signal["symbol"]
                                ),
                                None,
                            )
                            if _second_signal is not None:
                                st.session_state[_second_symbol_key] = _second_signal["symbol"]
                        if _second_signal is not None:
                            _display_signals.append(_second_signal)

                _signal_columns = st.columns(max(1, len(_display_signals)))
                for _signal_col, _chosen_signal in zip(_signal_columns, _display_signals):
                    with _signal_col:
                        _is_buy = _chosen_signal["signal"] == "BUY"
                        _distance_label = "20D High Distance" if _is_buy else "20D Low Distance"
                        _card_symbol = str(_chosen_signal["symbol"])
                        _card_base = _TRSTAR_ALPHABET_COLORS.get(
                            _card_symbol.strip()[:1].upper(), "#485765"
                        )
                        _flower_id = "indexTopperHLFlower_" + re.sub(
                            r"[^A-Za-z0-9_-]", "_", _card_symbol
                        )
                        _signal_label = "Buy Signal" if _is_buy else "Sell Signal"
                        _live_entry_value = _chosen_signal.get("price", "—")
                        _live_entry_number = pd.to_numeric(_live_entry_value, errors="coerce")
                        _entry_state_key = (
                            "index_topper_20d_hl_entry_"
                            + datetime.now().strftime("%Y%m%d") + "_"
                            + ("BUY_" if _is_buy else "SELL_")
                            + re.sub(r"[^A-Za-z0-9_]", "_", _card_symbol)
                        )
                        if (
                            _entry_state_key not in st.session_state
                            and pd.notna(_live_entry_number)
                            and float(_live_entry_number) > 0
                        ):
                            st.session_state[_entry_state_key] = float(_live_entry_number)
                        _entry_value = st.session_state.get(_entry_state_key, _live_entry_value)
                        _entry_number_for_target = pd.to_numeric(_entry_value, errors="coerce")
                        _target_value = None
                        if pd.notna(_entry_number_for_target):
                            _target_value = float(_entry_number_for_target) * (
                                1.0035 if _is_buy else 0.9965
                            )
                        _stock_rgb = tuple(int(_card_base[i:i + 2], 16) for i in (1, 3, 5))

                        def _blend_with_white(amount):
                            return "#{:02X}{:02X}{:02X}".format(*(
                                round(channel + (255 - channel) * amount)
                                for channel in _stock_rgb
                            ))

                        def _blend_with_black(amount):
                            return "#{:02X}{:02X}{:02X}".format(*(
                                round(channel * (1 - amount))
                                for channel in _stock_rgb
                            ))

                        _card_style = (
                            "background:linear-gradient(135deg,"
                            + _blend_with_white(0.35) + " 0%,"
                            + _blend_with_white(0.45) + " 52%,"
                            + _blend_with_white(0.25) + " 100%) !important;"
                            + "background-color:" + _blend_with_white(0.35) + " !important;"
                            + "border:3px solid " + _card_base + " !important;"
                            + "--trstar-base:" + _card_base + ";"
                            + "--trstar-ink:" + _blend_with_black(0.38) + ";"
                            + "--trstar-muted:" + _blend_with_black(0.22) + ";"
                            + "--trstar-light:" + _blend_with_white(0.72) + ";"
                            + "--trstar-lighter:" + _blend_with_white(0.82) + ";"
                            + "--trstar-card-light:" + _blend_with_white(0.35) + ";"
                            + "--trstar-card-lighter:" + _blend_with_white(0.45) + ";"
                            + "--trstar-card-soft:" + _blend_with_white(0.25) + ";"
                        )
                        _flower_gradient_id = "trstarFlowerShimmer_20d_" + re.sub(
                            r"[^A-Za-z0-9_-]", "_", _card_symbol
                        )
                        _badge_light = _blend_with_white(0.72)
                        _badge_lighter = _blend_with_white(0.82)
                        _badge_background = f"linear-gradient(110deg,{_badge_light},{_badge_lighter})"
                        _entry_number = pd.to_numeric(_entry_value, errors="coerce")
                        _target_number = pd.to_numeric(_target_value, errors="coerce")
                        _history_live_price = pd.to_numeric(_chosen_signal.get("price"), errors="coerce")
                        if pd.notna(_history_live_price) and pd.notna(_entry_number) and pd.notna(_target_number):
                            _history_result = _advance_shared_signal_if_needed(
                                _card_symbol, "BUY" if _is_buy else "SELL",
                                float(_history_live_price), float(_entry_number), float(_target_number)
                            )
                            if _history_result.get("action") == "LIMIT_REACHED":
                                continue
                            _history_trade = _history_result.get("trade") or {}
                            if _history_trade:
                                _is_buy = str(_history_trade.get("side", "")).upper() == "BUY"
                                _signal_label = "Buy Signal" if _is_buy else "Sell Signal"
                                _entry_value = _history_trade.get("entry_price", _entry_value)
                                _target_value = _history_trade.get("target_price", _target_value)
                                _entry_number = pd.to_numeric(_entry_value, errors="coerce")
                                _target_number = pd.to_numeric(_target_value, errors="coerce")
                        _entry_display = f"{float(_entry_number):,.2f}" if pd.notna(_entry_number) else html.escape(str(_entry_value))
                        _target_display = f"{float(_target_number):,.2f}" if pd.notna(_target_number) else html.escape(str(_target_value if _target_value is not None else "—"))
                        _previous_close_for_hit = pd.to_numeric(
                            _chosen_signal.get("previous_close"), errors="coerce"
                        )
                        _live_price_for_hit = pd.to_numeric(
                            _chosen_signal.get("price"), errors="coerce"
                        )
                        _move_from_previous_close = (
                            ((_live_price_for_hit - _previous_close_for_hit)
                             / _previous_close_for_hit) * 100
                            if pd.notna(_live_price_for_hit)
                            and pd.notna(_previous_close_for_hit)
                            and float(_previous_close_for_hit) > 0
                            else None
                        )
                        _three_percent_hit = (
                            _move_from_previous_close is not None
                            and (
                                float(_move_from_previous_close) >= 3.0
                                if _is_buy
                                else float(_move_from_previous_close) <= -3.0
                            )
                        )
                        _target_limit_hit = (
                            pd.notna(_live_price_for_hit)
                            and pd.notna(_target_number)
                            and (
                                float(_live_price_for_hit) >= float(_target_number)
                                if _is_buy
                                else float(_live_price_for_hit) <= float(_target_number)
                            )
                        )
                        _hit_state_suffix = (
                            datetime.now().strftime("%Y%m%d") + "_"
                            + ("BUY_" if _is_buy else "SELL_")
                            + re.sub(r"[^A-Za-z0-9_]", "_", _card_symbol)
                        )
                        _three_hit_key = "index_topper_20d_hl_three_hit_" + _hit_state_suffix
                        _limit_hit_key = "index_topper_20d_hl_limit_hit_" + _hit_state_suffix
                        if _three_percent_hit:
                            st.session_state[_three_hit_key] = True
                        if _target_limit_hit:
                            st.session_state[_limit_hit_key] = True
                        _three_percent_hit = bool(st.session_state.get(_three_hit_key, False))
                        _target_limit_hit = bool(st.session_state.get(_limit_hit_key, False))
                        _three_percent_badge = ("+3.00% HIT" if _is_buy else "-3.00% HIT") if _three_percent_hit else ""
                        _limit_badge = ("HIGH LIMIT HIT" if _is_buy else "LOW LIMIT HIT") if _target_limit_hit else ""
                        _hit_badges_html = (
                            '<div style="display:flex;flex-direction:row;flex-wrap:nowrap;'
                            'align-items:center;justify-content:flex-start;gap:5px;margin-top:4px;white-space:nowrap;">'
                            + "".join(
                                f'<span style="display:inline-flex;flex:0 0 auto;padding:3px 8px;'
                                f'border-radius:999px;background:{"#D7F2D5" if _is_buy else "#F8D7DA"};'
                                f'color:{"#176B2C" if _is_buy else "#A61B29"};'
                                f'font-size:10px;font-weight:900;letter-spacing:.25px;line-height:1.2;">'
                                f'{html.escape(_badge_text)}</span>'
                                for _badge_text in (_three_percent_badge, _limit_badge)
                                if _badge_text
                            )
                            + '</div>'
                        )
                        _hit_html = _hit_badges_html
                        st.markdown(
                            f"""
                            <div class="index-topper-card" style="{_card_style}">
                              <div class="index-topper-card-label">6THSENSE-VARDAAN</div>
                              <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;margin-top:4px;flex-wrap:wrap;">
                                <div style="display:flex;flex-direction:column;align-items:flex-start;">
                                  <div class="index-topper-symbol">{html.escape(_card_symbol)}</div>
                                  <svg aria-hidden="true" viewBox="0 0 120 72" width="76" height="52"
                                       style="display:block;width:76px;height:52px;margin:4px 0 0;overflow:visible;"
                                       xmlns="http://www.w3.org/2000/svg">
                                    <defs>
                                      <linearGradient id="{_flower_gradient_id}" x1="-100%" y1="0%" x2="0%" y2="0%">
                                        <stop offset="0%" stop-color="{_card_base}"/>
                                        <stop offset="38%" stop-color="{_card_base}"/>
                                        <stop offset="50%" stop-color="#FFFFFF"/>
                                        <stop offset="62%" stop-color="{_card_base}"/>
                                        <stop offset="100%" stop-color="{_card_base}"/>
                                        <animate attributeName="x1" values="-100%;100%;-100%" dur="4.2s" repeatCount="indefinite"/>
                                        <animate attributeName="x2" values="0%;200%;0%" dur="4.2s" repeatCount="indefinite"/>
                                      </linearGradient>
                                    </defs>
                                    <g fill="none" stroke="url(#{_flower_gradient_id})" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
                                      <path d="M60 58 C43 43 43 24 60 8 C77 24 77 43 60 58Z"/>
                                      <path d="M55 58 C34 51 22 35 27 20 C43 26 54 40 55 58Z"/>
                                      <path d="M65 58 C86 51 98 35 93 20 C77 26 66 40 65 58Z"/>
                                      <path d="M49 59 C30 60 16 52 10 40 C28 38 43 45 49 59Z"/>
                                      <path d="M71 59 C90 60 104 52 110 40 C92 38 77 45 71 59Z"/>
                                      <path d="M34 64 Q60 69 86 64"/>
                                    </g>
                                  </svg>
                                  <div style="display:block;flex:0 0 auto;font-size:13px;line-height:1;font-weight:900;letter-spacing:.25px;color:{_card_base};white-space:nowrap;word-break:keep-all;overflow-wrap:normal;margin-top:1px;width:76px;min-width:76px;max-width:76px;text-align:center;white-space:nowrap;overflow:visible;">{html.escape(str(_chosen_signal.get("pattern", "—")))}</div>
                                </div>
                                <div class="index-topper-pill" style="background:{_badge_background};">{_signal_label}</div>
                              </div>
                              <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;">
                                <div><div class="index-topper-metric-label">ENTRY PRICE</div>
                                  <div class="index-topper-metric-value">₹{_entry_display}</div></div>
                                <div><div class="index-topper-metric-label">TARGET PRICE</div>
                                  <div class="index-topper-metric-value index-topper-target">₹{_target_display}</div>{_hit_html}</div>
                              </div>
                              <div style="font-size:13px;line-height:1.2;font-weight:850;letter-spacing:.3px;color:{_card_base};text-align:center;margin-top:7px;white-space:nowrap;">
                                {html.escape(str(_chosen_signal.get("rank", "20D HL")).split(", ", 1)[0])}, {float(_chosen_signal.get("distance", 0)):.2f}%, {html.escape(str(_chosen_signal.get("rank", "20D HL")).split(", ", 1)[1] if ", " in str(_chosen_signal.get("rank", "20D HL")) else "")}
                              </div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

            else:
                st.info("20D HL Signal: No BUY/SELL candidate currently meets the required T1-T5 / B1-B5 index-rank condition.")
        except Exception as _hl_error:
            st.warning(f"20D HL signal card is temporarily unavailable: {_hl_error}")

        # Signal card is driven by the 20D HL distances and confirmed index rank.


        columns = ["Stock Name", "3+3 Pattern", "Index", "% Chg", "Price", "O2L%", "O2H%", "Open", "High", "Low", "TR.t", "TR.y", "TR.py", "TR7", "TR20", *dated_o2h_headers, *dated_headers, "Avg.O2L.4", "Avg.O2H.4"]

        def render_index_toppers_dataframe(rows_to_show, sort_by_change=False):
            """Render Index Toppers rows with consistent styling and sortable columns."""
            if not rows_to_show:
                st.warning("Live stock quotes are not available for this index right now.")
                return

            table_df = pd.DataFrame(rows_to_show, columns=columns)
            if sort_by_change:
                table_df = table_df.sort_values("% Chg", ascending=True, kind="stable")
            else:
                table_df["_pattern_order"] = table_df.apply(
                    lambda item: pattern_sort_key(
                        item.get("3+3 Pattern"), item.get("Stock Name")
                    ),
                    axis=1,
                )
                table_df = table_df.sort_values("_pattern_order", kind="stable").drop(columns=["_pattern_order"])
            table_df = table_df.reset_index(drop=True)

            # Gainers keep the original pistachio table; Losers use a matching soft-pink table.
            if sort_by_change:
                top_choice_row_style = "background-color: #F8D5E2; color: #873653; font-weight: 900;"
                highlighted_row_style = "background-color: #FCE4EC; color: #873653; font-weight: 800;"
                base_row_style = "background-color: #FFF7FA; color: #873653;"
                table_header_background = "#F2BFD0"
                table_header_text = "#873653"
                table_header_border = "#D982A5"
                table_cell_border = "#EBC1D0"
                table_cell_text = "#873653"
                odd_row_background = "#FFF0F5"
                even_row_background = "#FFF9FB"
                table_background = "#FFF7FA"
                table_border = "#E8A9BE"
            else:
                top_choice_row_style = "background-color: #B7D7A8; color: #365B3B; font-weight: 900;"
                highlighted_row_style = "background-color: #DDEBCF; color: #365B3B; font-weight: 800;"
                base_row_style = "background-color: #F4F8EF; color: #365B3B;"
                table_header_background = "#B7D7A8"
                table_header_text = "#365B3B"
                table_header_border = "#658B4E"
                table_cell_border = "#C8DDB5"
                table_cell_text = "#365B3B"
                odd_row_background = "#F4F8EF"
                even_row_background = "#FFFFFF"
                table_background = "#F4F8EF"
                table_border = "#8FAF72"

            def highlight_index_topper_row(row):
                stock_name = row.get("Stock Name")
                if not sort_by_change and top_choice and stock_name == top_choice["Stock Name"]:
                    style = top_choice_row_style
                elif not sort_by_change and any(stock_name == item["Stock Name"] for item in highlighted_candidates):
                    style = highlighted_row_style
                else:
                    style = base_row_style
                return [style] * len(row)

            styled_table = (
                table_df.style
                .set_table_styles([
                    {
                        "selector": "th, thead th, th.col_heading, th.col_heading.level0, th.blank",
                        "props": [
                            ("background-color", f"{table_header_background} !important"),
                            ("color", f"{table_header_text} !important"),
                            ("font-weight", "900"),
                            ("border-bottom", f"2px solid {table_header_border}"),
                        ],
                    },
                    {
                        "selector": "tbody tr:nth-child(odd) td",
                        "props": [
                            ("background-color", odd_row_background),
                            ("color", table_cell_text),
                            ("border-bottom", f"1px solid {table_cell_border}"),
                        ],
                    },
                    {
                        "selector": "tbody tr:nth-child(even) td",
                        "props": [
                            ("background-color", even_row_background),
                            ("color", table_cell_text),
                            ("border-bottom", f"1px solid {table_cell_border}"),
                        ],
                    },
                    {
                        "selector": "table",
                        "props": [
                            ("background-color", odd_row_background),
                            ("border", f"1px solid {table_border}"),
                            ("border-collapse", "collapse"),
                        ],
                    },
                ])
                .set_table_styles([
                    {
                        "selector": "th:nth-child(10), td:nth-child(10), th:nth-child(11), td:nth-child(11)",
                        "props": [
                            ("width", "112px"),
                            ("min-width", "112px"),
                            ("max-width", "112px"),
                            ("white-space", "nowrap"),
                            ("text-align", "center"),
                        ],
                    },
                ], overwrite=False)
                .apply(highlight_index_topper_row, axis=1)
                .format({
                    "% Chg": "{:+.2f}%",
                    "Price": "₹{:,.2f}",
                    "O2L%": "{:+.2f}%",
                    "O2H%": "{:+.2f}%",
                    "Open": "₹{:,.2f}",
                    "High": "₹{:,.2f}",
                    "Low": "₹{:,.2f}",
                    "TR.t": "{:.2f}",
                    "TR.y": "{:.2f}",
                    "TR.py": "{:.2f}",
                    "TR7": "{:.2f}",
                    "TR20": "{:.2f}",
                }, na_rep="—")
            )
            st.dataframe(
                styled_table,
                hide_index=True,
                use_container_width=True,
            )

        # Build the five lowest % change rows for each index using the same
        # columns as the existing gainers tables. These are display-only rows.
        with st.expander("TOP 5 LIVE % GAINERS · EACH INDEX", expanded=False):
            render_index_toppers_dataframe(table_rows)

        # Count O2L < -2% across all live-quoted constituents in each 50-stock index.
        for index_label, _group_key in index_specs:
            totals = index_totals.get(index_label, {})
            o2l_below_minus_2 = totals.get("o2l_below_minus_2", 0)
            o2h_above_plus_2 = totals.get("o2h_above_plus_2", 0)
            index_table_rows = [
                row for row in table_rows if row.get("Index") == index_label
            ]
            # Keep the original two-line detail layout. The two percentage
            # counts are calculated from the same five rows shown in this table.
            displayed_changes = pd.to_numeric(
                pd.Series([row.get("% Chg") for row in index_table_rows]),
                errors="coerce",
            ).dropna()
            below_2_count = int((displayed_changes < 2.0).sum())
            below_1_count = int((displayed_changes < 1.0).sum())
            top_details = (
                f"O2H > +2% = {o2h_above_plus_2}　 O2L < -2% = {o2l_below_minus_2}　 "
                f"{below_2_count}<2%　 {below_1_count}<1%"
            )
            expander_heading = (
                f"TOP 5 LIVE % GAINERS · {index_label}  \n"
                f"{top_details}"
            )
            with st.expander(expander_heading, expanded=False):
                render_index_toppers_dataframe(index_table_rows)

        # Bottom 5 Losers dropdowns use a separate soft-pink accent.
        st.markdown(
            """
            <style>
            .st-key-bottom-losers-pink [data-testid="stExpander"] {
                background: linear-gradient(135deg, #FFF0F5 0%, #FCE4EC 100%);
                border: 1px solid #E8A9BE;
                border-radius: 12px;
                overflow: hidden;
            }
            .st-key-bottom-losers-pink [data-testid="stExpander"] summary {
                background: linear-gradient(90deg, #FCE4EC 0%, #F8D7E3 100%);
                color: #8E3156;
                font-weight: 800;
            }
            .st-key-bottom-losers-pink [data-testid="stExpander"] summary:hover {
                color: #702342;
                background: #F7D0DE;
            }
            .st-key-bottom-losers-pink [data-testid="stExpander"] [data-testid="stExpanderDetails"] {
                background: #FFF8FA;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        with st.container(key="bottom-losers-pink"):
            with st.expander("BOTTOM 5 LIVE % LOSERS · EACH INDEX", expanded=False):
                render_index_toppers_dataframe(loser_table_rows, sort_by_change=True)
        
            for index_label, _group_key in index_specs:
                totals = index_totals.get(index_label, {})
                o2h_all_total = totals.get("o2h", 0.0)
                o2l_all_total = totals.get("o2l", 0.0)
                index_loser_rows = [
                    row for row in loser_table_rows if row.get("Index") == index_label
                ]
                # Count the two loss thresholds from the exact five rows displayed.
                displayed_loser_changes = pd.to_numeric(
                    pd.Series([row.get("% Chg") for row in index_loser_rows]),
                    errors="coerce",
                ).dropna()
                above_minus_2_count = int((displayed_loser_changes > -2.0).sum())
                above_minus_1_count = int((displayed_loser_changes > -1.0).sum())
                if "MIDCAP" in str(index_label).upper():
                    bottom_details = (
                        f"O2H.All {o2h_all_total:+.2f}　 O2L.All {o2l_all_total:+.2f}　 "
                        f"{above_minus_2_count}>-2%　 {above_minus_1_count}>-1%"
                    )
                else:
                    bottom_details = (
                        f"O2H.All {o2h_all_total:+.2f}　 O2L.All {o2l_all_total:+.2f}　 "
                        f"{above_minus_2_count}> -2%　 {above_minus_1_count}> -1%"
                    )
                loser_heading = (
                    f"BOTTOM 5 LIVE % LOSERS · {index_label}  \n"
                    f"{bottom_details}"
                )
                with st.expander(loser_heading, expanded=False):
                    render_index_toppers_dataframe(index_loser_rows, sort_by_change=True)

    except Exception as error:
        st.error(f"Index Toppers could not be loaded: {error}")
        st.info("The dashboard will retry automatically. Check the index constituent CSV and live quote availability if this continues.")



def render_accent_table(rows, accent, ink, tint, min_width=720, force_pistachio=False, sidebar_background=False):
    """Render a light, readable table with an accent inherited from the top signal card."""
    if not rows:
        return

    if force_pistachio:
        accent, ink, tint = "#658B4E", "#365B3B", "#DDEBCF"

    columns = list(rows[0].keys())
    header_html = "".join(
        f'<th style="padding:12px 14px;text-align:left;white-space:nowrap;'
        f'font-size:13px;font-weight:900;letter-spacing:.7px;color:{ink};'
        f'background:linear-gradient(180deg,#DDEBCF 0%,#F4F8EF 100%);'
        f'border-bottom:2px solid #8FAF72;">'
        f'{html.escape(str(column))}</th>'
        for column in columns
    )
    body_rows = []
    for row_number, record in enumerate(rows):
        cells = "".join(
            f'<td style="padding:11px 14px;white-space:nowrap;'
            f'font-size:13px;font-weight:650;color:{ink};'
            f'border-bottom:1px solid #C8DDB5;">'
            f'{html.escape(str(record.get(column, "—")))}</td>'
            for column in columns
        )
        row_background = "#FBFDF7" if row_number % 2 == 0 else "#DDEBCF"
        body_rows.append(f'<tr style="background:{row_background};">{cells}</tr>')

    outer_background = (
        "linear-gradient(180deg,#FBFDF7 0%,#F4F8EF 54%,#E7F0D9 100%)"
        if sidebar_background else
        "linear-gradient(115deg,#DDEBCF 0%,#FBFDF7 22%,#B7D7A8 52%,#F4F8EF 78%,#DDEBCF 100%)"
    )
    table_html = f"""
    <div class="signal-shimmer-surface" style="position:relative;padding:2px;border-radius:13px;overflow:hidden;
                background:{outer_background};
                box-shadow:0 5px 18px rgba(54,91,59,.10),0 0 0 1px #C8DDB5;">
      <div style="overflow-x:auto;border-radius:11px;background:#F4F8EF;">
        <table style="width:100%;min-width:{min_width}px;border-collapse:separate;
                      border-spacing:0;background:#F4F8EF;">
          <thead><tr>{header_html}</tr></thead>
          <tbody>{''.join(body_rows)}</tbody>
        </table>
      </div>
    </div>
    """
    st.markdown(table_html, unsafe_allow_html=True)


def render_qualified_stock_table(rows, accent, ink, tint):
    """Render qualified stocks in the same light adaptive palette as the top signal card."""
    render_accent_table(rows, accent, ink, tint, min_width=720, force_pistachio=True)


def render_autogreen_dashboard():
    """Select BUY and CONFIRMATION independently from all four base-qualified target stocks."""
    st.markdown(
        """
        <style>
        [data-testid="stMainBlockContainer"] { padding-top: 3.5rem !important; }
        .block-container { padding-top: 3.5rem !important; }
        h1 { position: relative; }
                
        @keyframes dependentSignalShimmer {
            0% { background-position:0% 50%; filter:brightness(1); }
            50% { background-position:100% 50%; filter:brightness(1.12); }
            100% { background-position:0% 50%; filter:brightness(1); }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    render_header_flower_refresh()
    st.title("6thSense-Vardaan")




    try:
        with st.spinner("Reading AutoGreen and Master ranking data..."):
            base_rows, signal_rows = load_autogreen_buy_signals()
            master_bytes = get_autogreen_master_bytes()
            sum_o2l_ranks = get_autogreen_sum_o2l_ranks(master_bytes)
    except Exception:
        render_master_missing_no_signal_card()
        return

    ranked_candidates = []
    for item in signal_rows:
        rank = sum_o2l_ranks.get(item["Symbol"])
        ranked_candidates.append({**item, "Sum O2L.10 Rank": rank})

    # Fetch live price and today's High for EVERY AutoGreen-qualified stock.
    # The High - 0.10% metric uses the full qualified universe, not only colour-qualified stocks.
    quote_map = {}
    if base_rows:
        with st.spinner("Fetching live NSE prices and today's highs from Yahoo Finance..."):
            quote_map = get_autogreen_live_prices(tuple(item["Symbol"] for item in base_rows))

    high_010_qualified_count = 0
    for item in base_rows:
        quote = quote_map.get(item["Symbol"], {})
        live_price = quote.get("price")
        day_high = quote.get("high")
        if live_price is None or day_high is None or day_high <= 0:
            continue
        high_gap_pct = ((day_high - live_price) / day_high) * 100
        if high_gap_pct >= 0.10:
            high_010_qualified_count += 1

    # Build the four target stocks from the four lowest qualified D-B values.
    qualified_detail_rows, qualified_detail_error = get_qualified_stock_detail_rows(
        base_rows, master_bytes
    )
    lowest_db_targets = []
    if not qualified_detail_error and qualified_detail_rows:
        # Select strictly the four lowest D-B values; ignore %Chg history.
        def parse_target_db(detail):
            raw_db = str(detail.get("16< D-B / Avg.4", "")).strip().replace("−", "-")
            outer_match = re.search(r"\(([^()]*)\)\s*\)?\s*$", raw_db)
            numeric_match = (
                re.search(r"([+\-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*$", outer_match.group(1).strip())
                if outer_match else None
            )
            try:
                return float(numeric_match.group(1).replace(",", "")) if numeric_match else None
            except (TypeError, ValueError):
                return None

        target_candidates = []
        for detail in qualified_detail_rows:
            db_value = parse_target_db(detail)
            if db_value is not None:
                target_candidates.append((db_value, detail["Stock"]))

        target_candidates.sort(key=lambda item: (item[0], item[1]))
        lowest_db_targets = target_candidates[:4]

    # Keep the target list limited to the first four preferred stocks.
    target_quotes = {}
    target_table_rows = []
    if lowest_db_targets:
        first_symbols = [symbol for _, symbol in lowest_db_targets[:4]]
        with st.spinner("Fetching live prices for the four target stocks..."):
            target_quotes = get_autogreen_live_prices(tuple(first_symbols))

    # Target selection is based on all four stocks from the base-qualified AutoGreen list.
    # Colour-qualified signals are preferred for their existing card palette, but
    # must not exclude a target stock from the BUY competition.
    base_by_symbol = {item["Symbol"]: item for item in base_rows}
    signal_by_symbol = {item["Symbol"]: item for item in ranked_candidates}
    target_detail_by_symbol = {
        normalize_stock_symbol(detail.get("Stock")): detail
        for detail in qualified_detail_rows
        if normalize_stock_symbol(detail.get("Stock"))
    }
    target_records = []
    for position, (_, symbol) in enumerate(lowest_db_targets, start=1):
        quote = target_quotes.get(symbol, {})
        target_detail = target_detail_by_symbol.get(symbol, {})
        # The value in parentheses (C) from 16< D-B / Avg.4 must be below -2.00.
        db_c_value = _autogreen_db_parenthetical_number(
            target_detail.get("16< D-B / Avg.4")
        )
        rank = sum_o2l_ranks.get(symbol)
        open_price = quote.get("open")
        day_high = quote.get("high")
        day_low = quote.get("low")
        live_price = quote.get("price")
        o2h_pct = ((day_high - open_price) / open_price) * 100 if open_price and day_high is not None else None
        o2l_pct = ((day_low - open_price) / open_price) * 100 if open_price and day_low is not None else None
        first_history_change = base_by_symbol.get(symbol, {}).get("%Chg.1")
        try:
            first_history_change = float(
                str(first_history_change).replace(",", "").replace("%", "").strip()
            )
        except (TypeError, ValueError):
            first_history_change = None
        # Positive first %Chg history gets a tighter +0.75% O2H target;
        # all other stocks retain the standard +1.00% target.
        target_o2h_pct = 0.75 if first_history_change is not None and first_history_change > 0 else 1.0
        target_status = (
            "Target Completed"
            if o2h_pct is not None and o2h_pct >= target_o2h_pct
            else "Signal Awaited"
        )
        # Use the same BUY-card target rule: +0.35% from live entry,
        # capped at this stock's Open-based O2H target (+0.75% or +1.00%).
        entry_based_target = live_price * 1.0035 if live_price is not None else None
        open_based_max_target = (
            open_price * (1 + target_o2h_pct / 100)
            if open_price is not None and open_price > 0
            else entry_based_target
        )
        target_price = (
            min(entry_based_target, open_based_max_target)
            if entry_based_target is not None
            else None
        )
        target_table_rows.append({
            "Role": f"TARGET #{position}",
            "Target Status": target_status,
            "Symbol": symbol,
            "Open": round(open_price, 2) if open_price is not None else "Unavailable",
            "High": round(day_high, 2) if day_high is not None else "Unavailable",
            "Low": round(day_low, 2) if day_low is not None else "Unavailable",
            "Live Price": round(live_price, 2) if live_price is not None else "Unavailable",
            "O2H": f"{o2h_pct:+.2f}%" if o2h_pct is not None else "Unavailable",
            "O2L": f"{o2l_pct:+.2f}%" if o2l_pct is not None else "Unavailable",
            "% Chg": f'{quote["change_pct"]:+.2f}%' if quote.get("change_pct") is not None else "Unavailable",
            "Rank": rank,
            "Target Price": f"₹{target_price:,.2f}" if target_price is not None else "Unavailable",
        })

        # Every one of the four D-B target stocks must reach BUY evaluation.
        # Do not drop a target merely because it has no colour-qualified signal row.
        signal = dict(
            signal_by_symbol.get(symbol)
            or base_by_symbol.get(symbol)
            or {"Symbol": symbol}
        )
        signal.setdefault("Card Colour", "Copper-Orange")
        price = quote.get("price")
        high = quote.get("high")
        change_pct = quote.get("change_pct")
        if price is None or high is None or high <= 0 or change_pct is None:
            continue
        gap_pct = ((high - price) / high) * 100
        target_records.append({
            **signal,
            "Live Price": price,
            "Live % Chg": change_pct,
            "Day Open": quote.get("open"),
            "Day High": high,
            "Day Low": quote.get("low"),
            "High Gap %": gap_pct,
            "O2H Target %": target_o2h_pct,
            "D-B C Value": db_c_value,
            "Sum O2L.10 Rank": rank,
            "_Target Position": position,
        })

    # BUY CONFIRMATION is evaluated independently for every one of the four target stocks.
    # O2L must be below -1%, O2H must remain below that stock's assigned target,
    # and live price must be above Open. Positive first %Chg history uses +0.75%;
    # all other stocks use +1.00%.
    confirmation_candidates = [
        item for item in target_records
        if item.get("Day Open") is not None
        and item.get("Day High") is not None
        and item.get("Day Low") is not None
        and item["Day Open"] > 0
        and ((item["Day Low"] - item["Day Open"]) / item["Day Open"]) * 100 < -1.0
        and ((item["Day High"] - item["Day Open"]) / item["Day Open"]) * 100
            < item.get("O2H Target %", 1.0)
        and item["Live Price"] > item["Day Open"]
        and item.get("D-B C Value") is not None
        and item["D-B C Value"] < -2.00
    ]
    confirmation_candidates.sort(key=lambda item: (
        -item["Live % Chg"],
        item["Sum O2L.10 Rank"] if item["Sum O2L.10 Rank"] is not None else float("inf"),
        item["Symbol"]
    ))
    for confirmation_row in confirmation_candidates:
        confirmation_row["_Role"] = "CONFIRMATION"

    # If a target has a visible BUY CONFIRMATION card, reflect that in its target status.
    confirmation_symbols = {item["Symbol"] for item in confirmation_candidates}
    for target_row in target_table_rows:
        if (
            target_row["Symbol"] in confirmation_symbols
            and target_row["Target Status"] != "Target Completed"
        ):
            target_row["Target Status"] = "Signal Generated"

    # Once the assigned O2H target is reached, replace the numeric target price
    # with the completion label in the four-stock Target Stocks table.
    for target_row in target_table_rows:
        if target_row["Target Status"] == "Target Completed":
            target_row["Target Price"] = "Target Completed"

    # Display every target stock that satisfies the new BUY CONFIRMATION conditions.
    selected_rows = confirmation_candidates

    # Keep the existing High - 0.20% metric populated from the four target stocks.
    high_gap_candidates = [
        item for item in target_records
        if item["High Gap %"] >= 0.20
    ]


    # The metrics panel always inherits the first (topmost) signal card palette.
    # With no active signal, it follows the Rose-Cherry NO SIGNAL card.
    metric_palettes = {
        "Green": ("#062d20", "#087447", "#063d2b", "#E6C76A", "#CFFFE4", "#8FFFF0"),
        "Blue": ("#071b3d", "#075b91", "#092d57", "#78D9FF", "#D9F4FF", "#BDEBFF"),
        "Purple": ("#29113f", "#713a91", "#35134f", "#E0B5FF", "#F2DFFF", "#EAD7FF"),
        "Copper-Orange": ("#3D1D0B", "#A64B16", "#54250C", "#F2A15A", "#FFF0E2", "#FFD0A6"),
    }
    if selected_rows:
        metric_colour_name = selected_rows[0].get("Card Colour", "Copper-Orange")
        metric_c1, metric_c2, metric_c3, metric_border, metric_accent, metric_shimmer = metric_palettes.get(
            metric_colour_name, metric_palettes["Copper-Orange"]
        )
        metric_outer = metric_border
        metric_glow = metric_c2 + "66"
    else:
        metric_c1, metric_c2, metric_c3 = "#3B1025", "#7E2342", "#35101F"
        metric_border, metric_accent, metric_shimmer = "#A83E59", "#F0B5C7", "#EAD7DD"
        metric_outer, metric_glow = "#A83E59", "rgba(220,92,126,.30)"

    # Light pearl dashboard; the topmost signal card supplies the accent colour.
    metric_colour_name = selected_rows[0].get("Card Colour", "Copper-Orange") if selected_rows else "Rose-Cherry"
    light_accents = {
        "Green": ("#287A59", "#1F674B", "#E5F1E9", "#DCEAE1"),
        "Blue": ("#2877A8", "#205F88", "#E4EEF6", "#D9E7F1"),
        "Purple": ("#8050A2", "#684083", "#EEE6F4", "#E4D9EE"),
        "Copper-Orange": ("#A6531D", "#874014", "#F7E9DF", "#F1D9C8"),
        "Rose-Cherry": ("#B04B68", "#913B55", "#F3E5EA", "#EBD8DF"),
    }
    metric_ink, metric_accent_text, metric_tint, metric_canvas = light_accents.get(
        metric_colour_name, light_accents["Rose-Cherry"]
    )
    st.session_state["_vardaan_active_theme"] = {
        "deep": metric_c1, "primary": metric_c2, "accent": metric_c3,
        "ink": metric_ink, "accent_text": metric_accent_text,
        "tint": metric_tint, "canvas": metric_canvas,
        "border": metric_ink, "soft_text": metric_accent,
    }
    st.markdown(
        f"""
        <style>
        .stApp {{
            --brand-flower-color:{metric_ink};
            background:radial-gradient(ellipse at 8% 0%,{metric_canvas} 0%,transparent 42%),linear-gradient(135deg,#E6E9ED 0%,#DDE2E7 52%,#E9ECEF 100%) !important;
            color:#263342 !important;
        }}
        [data-testid="stHeader"] {{ background:rgba(231,234,238,.96) !important; }}
        /* Apply the topmost AutoGreen signal-card palette across the entire workspace. */
        .stApp h1 {{ color:{metric_ink} !important; }}
        .vardaan-welcome {{
            border-color:{metric_ink}66 !important;
            background:radial-gradient(circle at 88% 12%,rgba(255,255,255,.30),transparent 27%),
                       linear-gradient(115deg,{metric_c1} 0%,{metric_c2} 48%,{metric_c3} 100%) !important;
            box-shadow:0 14px 34px {metric_ink}22,inset 0 1px 0 rgba(255,255,255,.22) !important;
        }}
        .vardaan-kicker {{ color:{metric_accent} !important; }}
        .vardaan-heading {{ color:#FFFFFF !important; }}
        .vardaan-subheading {{ color:{metric_shimmer} !important; }}
        .vardaan-nav-label {{ color:{metric_ink} !important; }}
        [data-testid="stMainBlockContainer"] [data-testid="stRadio"] > div[role="radiogroup"] {{
            border-color:{metric_ink}55 !important;
            background:linear-gradient(135deg,#FFFFFF 0%,{metric_tint} 100%) !important;
            box-shadow:0 5px 18px {metric_ink}14 !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stRadio"] [role="radiogroup"] label p {{
            color:{metric_accent_text} !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {{
            border-color:{metric_ink} !important;
            background:linear-gradient(135deg,{metric_c1} 0%,{metric_c2} 100%) !important;
            box-shadow:0 5px 13px {metric_ink}30 !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) p {{
            color:#FFFFFF !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stMetric"] {{
            border-color:{metric_ink}55 !important;
            background:linear-gradient(145deg,#FFFFFF 0%,{metric_tint} 100%) !important;
            box-shadow:0 6px 18px {metric_ink}14 !important;
        }}
        [data-testid="stMainBlockContainer"] .stButton > button,
        [data-testid="stMainBlockContainer"] .stDownloadButton > button {{
            border-color:{metric_ink}88 !important;
            color:{metric_accent_text} !important;
            background:linear-gradient(135deg,#FFFFFF 0%,{metric_tint} 100%) !important;
        }}
        [data-testid="stMainBlockContainer"] .stButton > button:hover,
        [data-testid="stMainBlockContainer"] .stDownloadButton > button:hover {{
            border-color:{metric_ink} !important;
            background:linear-gradient(110deg,{metric_tint} 0%,{metric_canvas} 100%) !important;
        }}
        /* MORE DASHBOARD follows the active signal-card colour */
        [data-testid="stExpander"] {{
            background:linear-gradient(145deg,#FFFFFF 0%,{metric_tint} 58%,{metric_canvas} 100%) !important;
            border:1.5px solid {metric_ink}88 !important;
            border-left:5px solid {metric_ink} !important;
            border-radius:14px !important;
            box-shadow:0 7px 22px rgba(35,51,68,.12),0 0 0 1px {metric_ink}18 !important;
            overflow:hidden !important;
        }}
        [data-testid="stExpander"] details {{
            background:transparent !important;
        }}
        [data-testid="stExpander"] summary {{
            color:{metric_ink} !important;
            background:linear-gradient(90deg,{metric_tint} 0%,{metric_canvas} 72%,#FFFFFF 100%) !important;
            font-weight:900 !important;
            letter-spacing:.45px !important;
        }}
        [data-testid="stExpander"] summary:hover {{
            color:{metric_accent_text} !important;
            background:linear-gradient(90deg,{metric_canvas} 0%,{metric_tint} 100%) !important;
        }}
        [data-testid="stExpander"] summary svg {{
            color:{metric_ink} !important;
            fill:{metric_ink} !important;
        }}
        [data-testid="stExpander"] [data-testid="stExpanderDetails"] {{
            border-top:1px solid {metric_ink}55 !important;
            background:linear-gradient(180deg,{metric_canvas} 0%,#FFFFFF 100%) !important;
        }}
        /* Sidebar follows the topmost AutoGreen signal-card palette. */
        [data-testid="stSidebar"] {{
            background:linear-gradient(180deg,{metric_tint} 0%,{metric_canvas} 48%,#FFFFFF 100%) !important;
            border-right:1.5px solid {metric_ink}88 !important;
            box-shadow:inset -8px 0 24px {metric_ink}12 !important;
        }}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {{ color:{metric_accent_text} !important; }}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] div[style*="border-bottom"] {{
            border-color:{metric_ink}55 !important;
        }}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] div[style*="border:1px solid"] {{
            border-color:{metric_ink}66 !important;
            background:linear-gradient(135deg,#FFFFFF 0%,{metric_tint} 100%) !important;
        }}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] div[style*="font-size:1.35rem"] {{
            color:{metric_ink} !important;
        }}
        [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label {{
            border:1px solid {metric_ink}55 !important;
            background:linear-gradient(135deg,#FFFFFF 0%,{metric_canvas} 100%) !important;
            box-shadow:0 2px 8px {metric_ink}12 !important;
        }}
        [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:hover {{
            border-color:{metric_ink} !important;
            background:linear-gradient(110deg,{metric_tint} 0%,#FFFFFF 100%) !important;
        }}
        [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {{
            border:1.5px solid {metric_ink} !important;
            background:linear-gradient(110deg,{metric_tint} 0%,{metric_canvas} 100%) !important;
            box-shadow:inset 4px 0 0 {metric_ink},0 3px 10px {metric_ink}20 !important;
        }}
        [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label p {{
            color:{metric_accent_text} !important;
        }}
        [data-testid="stSidebar"] .stButton > button {{
            border-color:{metric_ink}77 !important;
            color:{metric_accent_text} !important;
            background:linear-gradient(135deg,#FFFFFF 0%,{metric_tint} 100%) !important;
        }}
        [data-testid="stSidebar"] .stButton > button:hover {{
            border-color:{metric_ink} !important;
            background:linear-gradient(110deg,{metric_tint} 0%,{metric_canvas} 100%) !important;
        }}
        h1,h2,h3,[data-testid="stSubheader"] {{ color:#263342 !important; }}
        h2,h3 {{
            border-bottom:1px solid {metric_ink}55 !important;
            border-left:4px solid {metric_ink} !important;
            padding:5px 0 8px 12px !important;
            background:linear-gradient(90deg,{metric_tint} 0%,transparent 78%) !important;
            border-radius:0 0 0 5px !important;
        }}
        @keyframes dashboardDiagonalShimmer {{
            0% {{ transform:translate3d(-140%,0,0) skewX(-18deg); opacity:0; }}
            12% {{ opacity:.38; }}
            55% {{ opacity:.22; }}
            100% {{ transform:translate3d(240%,0,0) skewX(-18deg); opacity:0; }}
        }}
        @keyframes dashboardFloatGlow {{
            0%,100% {{ background-position:0% 50%; }}
            50% {{ background-position:100% 50%; }}
        }}
        .signal-shimmer-surface::after,
        [data-testid="stMetric"]::after,
        [data-testid="stDataFrame"]::after,
        [data-testid="stTable"]::after {{
            content:"";
            position:absolute;
            inset:-35% auto -35% -45%;
            width:34%;
            pointer-events:none;
            z-index:5;
            background:linear-gradient(105deg,transparent 0%,rgba(255,255,255,0) 25%,
                rgba(255,255,255,.72) 48%,rgba(255,255,255,.18) 58%,transparent 82%);
            filter:blur(1.5px);
            animation:dashboardDiagonalShimmer 6.5s ease-in-out infinite;
        }}
        .signal-shimmer-surface,
        [data-testid="stMetric"],
        [data-testid="stDataFrame"],
        [data-testid="stTable"] {{
            position:relative !important;
            overflow:hidden !important;
            isolation:isolate;
        }}
        [data-testid="stMetric"]::after {{ animation-delay:-2s; }}
        [data-testid="stDataFrame"]::after {{ animation-delay:-3.5s; }}
        [data-testid="stTable"]::after {{ animation-delay:-1s; }}
                [data-testid="stMetric"] {{
            background:linear-gradient(145deg,#FFFFFF 0%,{metric_tint} 68%,{metric_canvas} 100%) !important;
            border:1px solid {metric_ink}66 !important;
            border-top:4px solid {metric_ink} !important;
            border-radius:14px !important;
            padding:12px 14px !important;
            color:#263342 !important;
            box-shadow:0 7px 20px rgba(35,51,68,.10),0 0 0 1px {metric_ink}12 !important;
        }}
        [data-testid="stMetric"] label,[data-testid="stMetric"] [data-testid="stMetricLabel"] {{ color:#657487 !important; }}
        [data-testid="stMetric"] [data-testid="stMetricValue"] {{ color:#263342 !important; }}
        [data-testid="stDataFrame"],[data-testid="stTable"] {{
            border:1px solid {metric_ink}55 !important;
            border-radius:11px !important;
            overflow:hidden !important;
            box-shadow:0 7px 22px rgba(35,51,68,.10),0 0 0 1px {metric_ink}12 !important;
            background:#FFFFFF !important;
        }}
        .stButton > button,.stDownloadButton > button,
        [data-testid="stFormSubmitButton"] > button {{
            border:1px solid {metric_ink}88 !important;
            color:{metric_ink} !important;
            background:linear-gradient(145deg,#FFFFFF 0%,{metric_tint} 75%,{metric_canvas} 100%) !important;
        }}
        .stButton > button:hover,.stDownloadButton > button:hover,
        [data-testid="stFormSubmitButton"] > button:hover {{
            border-color:{metric_ink} !important;
            box-shadow:0 0 12px {metric_ink}33 !important;
        }}
        [data-testid="stTextInput"] input,[data-testid="stNumberInput"] input,
        [data-testid="stSelectbox"] > div,[data-testid="stFileUploader"] section,
        [data-testid="stExpander"] {{
            border-color:#D5DDE6 !important;
            background-color:#FFFFFF !important;
            color:#263342 !important;
        }}
        [data-testid="stExpander"] {{ border-radius:11px !important; }}
        hr {{ border-color:#DCE2E9 !important; }}
        [data-testid="stAlert"] {{ border-color:{metric_ink}66 !important; }}
        </style>
        """,
        unsafe_allow_html=True
    )



    st.markdown(
        """
        <style>
        @keyframes dependentSignalShimmer {
            0% { background-position:0% 50%; filter:brightness(1); }
            50% { background-position:100% 50%; filter:brightness(1.12); }
            100% { background-position:0% 50%; filter:brightness(1); }
        }
        @keyframes noSignalGreyShimmer {
            0% { background-position:200% 50%; }
            100% { background-position:-100% 50%; }
        }
        @keyframes noSignalFloatingGlow {
            0% { transform:translate3d(-35%,-5%,0) rotate(18deg); opacity:0; }
            18% { opacity:.62; }
            52% { transform:translate3d(115%,3%,0) rotate(18deg); opacity:.42; }
            82% { opacity:.18; }
            100% { transform:translate3d(190%,-4%,0) rotate(18deg); opacity:0; }
        }
        @keyframes dependentSignalFloat {
            0%,100% { transform:translateY(0); }
            50% { transform:translateY(-2px); }
        }
        @keyframes signalCardSweep {
            0% { transform:translate3d(-145%,-90%,0) skewX(-18deg); opacity:0; }
            16% { opacity:.48; }
            54% { opacity:.24; }
            100% { transform:translate3d(330%,90%,0) skewX(-18deg); opacity:0; }
        }
        .index-signal-card {
            position:relative;
            overflow:hidden;
            isolation:isolate;
        }
        .index-signal-card::after {
            content:"";
            position:absolute;
            top:-35%;
            bottom:-35%;
            left:-48%;
            width:34%;
            z-index:0;
            pointer-events:none;
            background:linear-gradient(105deg,transparent 0%,rgba(255,255,255,0) 25%,
                rgba(255,255,255,.42) 48%,rgba(255,255,255,.16) 58%,transparent 82%);
            filter:blur(2px);
            animation:signalCardSweep 6.2s ease-in-out infinite;
        }
        @media (prefers-reduced-motion:reduce) {
            .index-signal-card::after { animation:none !important; display:none !important; }
        }
        </style>
        """,
        unsafe_allow_html=True
    )

    st.markdown(
    f"""
    <div style="position:relative;overflow:hidden;width:100%;box-sizing:border-box;margin:12px 0 20px;padding:17px 12px;
                border:1px solid {metric_ink}88;border-top:3px solid {metric_ink};border-radius:15px;
                background:linear-gradient(120deg,#FFFFFF 0%,{metric_tint} 48%,#FFFFFF 100%);
                box-shadow:inset 0 1px 0 #FFFFFF,0 8px 22px rgba(35,51,68,.09),0 0 13px {metric_ink}18;">
      <div style="position:absolute;left:-72%;top:-55%;width:72%;height:210%;pointer-events:none;
                  background:linear-gradient(110deg,transparent 28%,{metric_shimmer}22 42%,#FFFFFF88 50%,{metric_shimmer}55 56%,transparent 70%);
                  filter:blur(7px);animation:noSignalFloatingGlow 6s ease-in-out infinite;"></div>
      <div style="position:relative;z-index:1;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));align-items:center;">
        <div style="text-align:center;padding:4px 7px;border-right:1px solid {metric_border}66;">
          <div style="font-size:clamp(12px,1.9vw,14px);font-weight:850;letter-spacing:.35px;color:{metric_ink};line-height:1.35;">AutoGreen qualified</div>
          <div style="font-size:clamp(23px,3.2vw,30px);font-weight:950;color:#263342;margin-top:5px;line-height:1.1;">{len(base_rows)}</div>
        </div>
        <div style="text-align:center;padding:4px 7px;border-right:1px solid {metric_border}66;">
          <div style="font-size:clamp(12px,1.9vw,14px);font-weight:850;letter-spacing:.35px;color:{metric_ink};line-height:1.35;">Colour-qualified stocks</div>
          <div style="font-size:clamp(23px,3.2vw,30px);font-weight:950;color:#263342;margin-top:5px;line-height:1.1;">{len(ranked_candidates)}</div>
        </div>
        <div style="text-align:center;padding:4px 7px;border-right:1px solid {metric_border}66;">
          <div style="font-size:clamp(12px,1.9vw,14px);font-weight:850;letter-spacing:.35px;color:{metric_ink};line-height:1.35;">High − 0.20% qualified</div>
          <div style="font-size:clamp(23px,3.2vw,30px);font-weight:950;color:#263342;margin-top:5px;line-height:1.1;">{len(high_gap_candidates)}</div>
        </div>
        <div style="text-align:center;padding:4px 7px;">
          <div style="font-size:clamp(12px,1.9vw,14px);font-weight:850;letter-spacing:.35px;color:{metric_ink};line-height:1.35;">High − 0.10% qualified</div>
          <div style="font-size:clamp(23px,3.2vw,30px);font-weight:950;color:#263342;margin-top:5px;line-height:1.1;">{high_010_qualified_count:02d}/{len(base_rows):02d}</div>
        </div>
      </div>
    </div>
    """,
    unsafe_allow_html=True
)

    if not selected_rows:
        no_signal_card = """
        <div style="max-width:620px;margin:18px auto 24px;padding:1.5px;border-radius:20px;
                    background:#A83E59;
                    box-shadow:0 0 0 1px rgba(255,255,255,.07),0 14px 34px rgba(0,0,0,.42),
                    0 0 22px rgba(220,92,126,.30);">
          <div style="position:relative;overflow:hidden;text-align:center;padding:30px 24px 28px;
                      border-radius:18px;background:radial-gradient(ellipse at 50% 0%,
                      rgba(255,225,235,.34),transparent 54%),linear-gradient(145deg,#3B1025 0%,#7E2342 48%,#35101F 100%);
                      color:#FFF4F6;animation:dependentSignalFloat 5s ease-in-out infinite;">
            <div aria-hidden="true" style="position:absolute;top:-55%;left:-72%;width:72%;height:210%;
                        pointer-events:none;z-index:0;filter:blur(7px);
                        background:linear-gradient(105deg,transparent 0%,rgba(170,176,184,.12) 25%,
                        rgba(232,237,244,.42) 48%,rgba(255,255,255,.25) 58%,transparent 82%);
                        animation:noSignalFloatingGlow 6s ease-in-out infinite;"></div>
            <div style="position:relative;z-index:1;font-size:11px;font-weight:900;letter-spacing:3px;color:#F0B8C8;
                        text-shadow:0 0 12px rgba(255,210,225,.34);">6THSENSE · VARDAAN</div>
            <div style="position:relative;z-index:1;font-size:clamp(30px,5vw,42px);line-height:1.1;font-weight:950;
                        letter-spacing:2.2px;margin:13px 0 10px;color:#FFF0F4;
                        text-shadow:0 2px 18px rgba(255,190,210,.34);">NO SIGNAL</div>
            <div style="position:relative;z-index:1;width:74px;height:1px;margin:0 auto 15px;
                        background:linear-gradient(90deg,transparent,#F2B5C7,transparent);"></div>
            <div style="position:relative;z-index:1;font-size:12px;font-weight:900;letter-spacing:1.65px;color:#F0B5C7;">
              WAIT FOR A QUALIFIED SETUP
            </div>
            <div style="position:relative;z-index:1;font-size:13px;line-height:1.65;font-weight:550;color:#E5C0CB;
                        margin-top:10px;">
              No stock currently meets the BUY CONFIRMATION conditions.
            </div>
          </div>
        </div>
        """
        st.markdown(no_signal_card, unsafe_allow_html=True)
    else:
        for index, item in enumerate(selected_rows):
            is_confirmation = item.get("_Role") == "CONFIRMATION"
            symbol = item["Symbol"]
            is_next_session_stock = bool(item.get("_Next Session Stock"))
            entry = item.get("Live Price")
            # Card target is +0.35% from Entry, capped at the stock-specific
            # maximum calculated from the session Open (+0.75% or +1.00%).
            entry_based_target = entry * 1.0035 if entry is not None else None
            day_open = item.get("Day Open")
            o2h_cap_pct = float(item.get("O2H Target %", 1.0))
            open_based_max_target = (
                day_open * (1 + o2h_cap_pct / 100)
                if day_open is not None and day_open > 0
                else entry_based_target
            )
            target = min(entry_based_target, open_based_max_target) if entry is not None else None
            rank_value = item.get("Sum O2L.10 Rank")
            rank_text = f"{rank_value:g}" if isinstance(rank_value, (int, float)) else "—"
            rank_label = "Stock of the Day- Next Session" if is_next_session_stock else f"RANK {rank_text}"
            entry_display = "Open Price"
            target_display = "Open +0.50%"
            role_text = "BUY CONFIRMATION" if is_confirmation else "BUY SIGNAL"
            palette = {
                "Green": ("#062d20", "#087447", "#063d2b", "#E6C76A", "#CFFFE4", "#8FFFF0"),
                "Blue": ("#071b3d", "#075b91", "#092d57", "#78D9FF", "#D9F4FF", "#BDEBFF"),
                "Purple": ("#29113f", "#713a91", "#35134f", "#E0B5FF", "#F2DFFF", "#EAD7FF"),
                "Copper-Orange": ("#3D1D0B", "#A64B16", "#54250C", "#F2A15A", "#FFF0E2", "#FFD0A6"),
            }
            c1, c2, c3, border_colour, accent_colour, shimmer_colour = palette.get(
                item.get("Card Colour"), palette["Copper-Orange"]
            )
            card_html = f"""
            <div class="index-signal-card" style="
                position:relative;overflow:hidden;
                background:
                    linear-gradient(125deg,{c1} 0%,{c2} 46%,{c3} 100%) padding-box,
                    linear-gradient(110deg,{border_colour} 0%,{shimmer_colour} 24%,#FFFFFF 34%,
                                    {shimmer_colour} 44%,{border_colour} 62%,{shimmer_colour} 82%,
                                    {border_colour} 100%) border-box;
                background-size:200% 200%,300% 300%;
                background-origin:padding-box,border-box;
                background-clip:padding-box,border-box;
                animation:dependentSignalShimmer 4.2s linear infinite,
                          dependentSignalFloat 2.8s ease-in-out infinite;
                border:2px solid transparent;
                border-radius:21px;
                padding:23px 23px 22px;
                margin:7px 0 17px;
                color:#fff;
                box-shadow:0 0 0 1px rgba(255,255,255,.13) inset,
                           0 10px 28px rgba(0,0,0,.24),
                           0 8px 25px {c2}88,
                           0 0 23px {c2}70;
            ">
              <div style="position:absolute;right:-30px;top:-62px;width:190px;height:190px;border-radius:50%;
                          background:radial-gradient(circle,rgba(255,255,255,.22),transparent 69%);pointer-events:none;"></div>
              <div style="position:relative;z-index:1;text-align:center;font-size:11px;font-weight:900;letter-spacing:3px;color:{accent_colour};margin:0 0 15px;text-shadow:0 0 12px {c2}88;">6THSENSE · VARDAAN</div>
            <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;position:relative;z-index:1;">
                <div style="font-size:1.78rem;line-height:1.15;font-weight:950;letter-spacing:.7px;color:#fff;
                            text-shadow:0 2px 12px rgba(0,0,0,.24);">
                  {symbol}
                </div>
              </div>
              <div style="font-size:.72rem;font-weight:900;letter-spacing:1.25px;color:{accent_colour};
                          margin-top:9px;position:relative;z-index:1;text-shadow:0 1px 8px rgba(0,0,0,.25);">
                {rank_label}
              </div>
              <div style="height:0;border-top:3px solid #FFFFFF !important;
                          box-shadow:0 0 7px #FFFFFF,0 0 15px {accent_colour},0 0 22px {shimmer_colour};
                          margin:19px 0 17px;position:relative;z-index:2;opacity:1;"></div>
              <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));
                          align-items:center;gap:18px;position:relative;z-index:1;">
                <div style="min-width:0;">
                  <div style="font-size:.70rem;font-weight:850;letter-spacing:1.15px;opacity:.84;">ENTRY PRICE</div>
                  <div style="font-size:1.48rem;line-height:1.25;font-weight:950;color:#fff;margin-top:7px;
                              white-space:nowrap;text-shadow:0 2px 10px rgba(0,0,0,.22);">
                    {entry_display}
                  </div>
                </div>
                <div style="min-width:0;text-align:left;">
                  <div style="display:inline-block;font-size:.66rem;font-weight:950;letter-spacing:1px;
                              padding:6px 9px;margin:0 0 9px;border:1px solid {border_colour};
                              border-radius:999px;color:{accent_colour};background:rgba(0,0,0,.20);
                              box-shadow:0 0 13px {c2}66;">{role_text}</div>
                  <div style="font-size:.70rem;font-weight:850;letter-spacing:1.15px;opacity:.84;">TARGET PRICE</div>
                  <div style="font-size:1.48rem;line-height:1.25;font-weight:950;color:{accent_colour};margin-top:7px;
                              white-space:nowrap;text-shadow:0 0 12px {c2}88;">
                    {target_display}
                  </div>
                </div>
              </div>
              <div style="position:absolute;left:-38px;bottom:-92px;width:190px;height:190px;border-radius:50%;
                          background:radial-gradient(circle,rgba(255,255,255,.12),transparent 70%);pointer-events:none;"></div>
            </div>
            """
            st.markdown(card_html, unsafe_allow_html=True)

    if target_table_rows:
        render_accent_table(target_table_rows, metric_ink, metric_accent_text, metric_tint, min_width=680, force_pistachio=True, sidebar_background=True)
    else:
        st.info("No four qualified target stocks with a readable numeric value are available yet.")


    with st.expander("MORE DASHBOARD", expanded=False):

        if base_rows:
            if qualified_detail_error:
                st.warning(f"Qualified-stock details could not be loaded: {qualified_detail_error}")
            elif qualified_detail_rows:
                render_qualified_stock_table(qualified_detail_rows, metric_ink, metric_accent_text, metric_tint)
            else:
                st.caption("No qualified-stock details are available.")
        else:
            st.caption("No stocks passed both volume-expansion conditions.")


def get_qualified_stock_detail_rows(base_rows, master_bytes):
    """Build the lean qualified-stock view from AutoGreen and Master workbook columns."""
    if not base_rows:
        return [], None

    def clean_header(value):
        return " ".join(str(value or "").strip().casefold().split())

    def display_value(value, parentheses=False, decimals=None):
        if value is None or str(value).strip() == "":
            return "—"
        try:
            number = float(str(value).replace(",", "").replace("%", "").strip())
            rendered = f"{number:.{decimals}f}" if decimals is not None else f"{number:g}"
        except (TypeError, ValueError):
            rendered = str(value).strip()
        return f"({rendered})" if parentheses else rendered

    symbols = {item["Symbol"]: item for item in base_rows}

    def signed_change_history(item):
        history_values = []
        for key in ("%Chg.1", "%Chg.2", "%Chg.3", "%Chg.4"):
            value = item.get(key)
            if value is None:
                history_values.append("—")
                continue
            try:
                history_values.append(f"{float(value):+.2f}")
            except (TypeError, ValueError):
                history_values.append("—")
        return ", ".join(history_values)

    details = {
        symbol: {
            "Stock": symbol,
            "% Chg History": signed_change_history(item),
        }
        for symbol, item in symbols.items()
    }

    # Read the two dated O2H columns immediately following Vol.Expand 2
    # from the AutoGreen sheet, retaining the workbook's actual date headings.
    auto_wb = None
    master_wb = None
    try:
        auto_wb = load_workbook(
            io.BytesIO(master_bytes),
            data_only=True,
            read_only=True
        )
        auto_sheet = next(
            (ws for ws in auto_wb.worksheets if ws.title.strip().casefold() == "autogreen"),
            None
        )
        if auto_sheet is not None:
            header_row_number = None
            symbol_col = 0
            vol2_col = None
            o2h_columns = []
            for row_number, row in enumerate(
                auto_sheet.iter_rows(min_row=1, max_row=min(auto_sheet.max_row or 1, 30), values_only=True),
                start=1
            ):
                found = {clean_header(value): index for index, value in enumerate(row) if value is not None}
                if clean_header("Vol.Expand 2") in found:
                    header_row_number = row_number
                    vol2_col = found[clean_header("Vol.Expand 2")]
                    symbol_col = next(
                        (found[clean_header(label)] for label in ("Symbol", "NSE Symbol", "Ticker")
                         if clean_header(label) in found),
                        0
                    )
                    o2h_columns = [
                        (index, str(row[index]).strip() if row[index] is not None else f"O2H {index - vol2_col}")
                        for index in (vol2_col + 1, vol2_col + 2)
                        if index < len(row)
                    ]
                    break

            if header_row_number is not None:
                for row in auto_sheet.iter_rows(min_row=header_row_number + 1, values_only=True):
                    if not row or symbol_col >= len(row):
                        continue
                    symbol = normalize_stock_symbol(row[symbol_col])
                    if symbol not in details:
                        continue
                    for position, (column_index, heading) in enumerate(o2h_columns, start=1):
                        value = row[column_index] if column_index < len(row) else None
                        details[symbol][f"O2H {position} · {heading}"] = display_value(value, decimals=2)

        # Read the two requested D-B / C-B values from the Master workbook.
        master_wb = load_workbook(
            io.BytesIO(master_bytes),
            data_only=True,
            read_only=True
        )
        selected_sheet = None
        header_row_number = None
        header_columns = {}
        required_headers = ("16< D-B / Avg.4", "16> C-B / Avg.4")
        for sheet in sorted(
            master_wb.worksheets,
            key=lambda ws: (ws.title.casefold() != "summary", ws.title.casefold())
        ):
            for row_number, row in enumerate(
                sheet.iter_rows(min_row=1, max_row=min(sheet.max_row or 1, 30), values_only=True),
                start=1
            ):
                found = {clean_header(value): index for index, value in enumerate(row) if value is not None}
                if all(clean_header(name) in found for name in required_headers):
                    selected_sheet = sheet
                    header_row_number = row_number
                    header_columns = {name: found[clean_header(name)] for name in required_headers}
                    break
            if selected_sheet is not None:
                break

        if selected_sheet is not None:
            for row in selected_sheet.iter_rows(min_row=header_row_number + 1, values_only=True):
                if not row:
                    continue
                symbol = normalize_stock_symbol(row[0] if len(row) else None)
                if symbol not in details:
                    continue
                for heading in required_headers:
                    index = header_columns[heading]
                    value = row[index] if index < len(row) else None
                    details[symbol][heading] = display_value(value, parentheses=True)

        output = []
        for symbol in symbols:
            record = details[symbol]
            output.append({
                "Stock": symbol,
                "% Chg History": record.get("% Chg History", "—"),
                "16< D-B / Avg.4": record.get("16< D-B / Avg.4", "—"),
                "16> C-B / Avg.4": record.get("16> C-B / Avg.4", "—"),
                **{
                    key: value for key, value in record.items()
                    if key.startswith("O2H ")
                }
            })
        # Sort qualified stocks by the numeric D-B value inside parentheses:
        # lowest value first; missing/non-numeric values remain at the bottom.
        def db_sort_value(record):
            # Values may look like "(xxxxxxxx(y))". Sort by the final
            # numeric value in the innermost trailing parentheses only.
            raw = str(record.get("16< D-B / Avg.4", "")).strip().replace("−", "-")
            match = re.search(r"\(([^()]*)\)\s*\)?\s*$", raw)
            if not match:
                return (1, 0.0)
            numeric_match = re.search(
                r"([+\-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*$",
                match.group(1).strip()
            )
            if not numeric_match:
                return (1, 0.0)
            try:
                return (0, float(numeric_match.group(1).replace(",", "")))
            except (TypeError, ValueError):
                return (1, 0.0)

        output.sort(key=db_sort_value)
        return output, None
    except Exception as error:
        return [], str(error)
    finally:
        if auto_wb is not None:
            auto_wb.close()
        if master_wb is not None:
            master_wb.close()

def get_top_stocks_master_values(top_stocks, master_bytes, rank_source_column):
    """
    Find the requested columns in the Master workbook (prefer the summary
    sheet, but search every sheet and the first 30 rows for the header row).
    Stock symbols are matched against column A.
    """
    # Keep the requested panel-specific display order.
    # H2L: O2L, O2H, O2L Rank, D-B, C-B.
    # L2H: O2H, O2L, O2H Rank, C-B, D-B (existing order).
    if rank_source_column == "Sum O2L.10":
        output_columns = [
            "Sum O2L.10",
            "Sum O2H.10",
            "16< D-B / Avg.4",
            "16> C-B / Avg.4",
        ]
    else:
        output_columns = [
            "Sum O2H.10",
            "Sum O2L.10",
            "16> C-B / Avg.4",
            "16< D-B / Avg.4",
        ]
    if not master_bytes:
        return [], "Master Excel is not available in Supabase."

    workbook = None
    try:
        workbook = load_workbook(
            io.BytesIO(master_bytes),
            data_only=True,
            read_only=True
        )

        def clean_header(value):
            return " ".join(str(value or "").strip().casefold().split())

        wanted_headers = {clean_header(name): name for name in output_columns}
        sheet_candidates = sorted(
            workbook.worksheets,
            key=lambda sheet: (sheet.title.casefold() != "summary", sheet.title.casefold())
        )

        selected_sheet = None
        header_row_number = None
        header_columns = None

        # Locate the actual header row instead of assuming row 1 or a fixed sheet.
        for sheet in sheet_candidates:
            for row_number, row in enumerate(
                sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, 30), values_only=True),
                start=1
            ):
                found = {
                    clean_header(value): column_number
                    for column_number, value in enumerate(row, start=1)
                    if value is not None
                }
                if all(name in found for name in wanted_headers):
                    selected_sheet = sheet
                    header_row_number = row_number
                    header_columns = {
                        original: found[normalized]
                        for normalized, original in wanted_headers.items()
                    }
                    break
            if selected_sheet is not None:
                break

        if selected_sheet is None:
            available = ", ".join(sheet.title for sheet in workbook.worksheets)
            return [], (
                "Could not find all four requested headers in the first 30 rows "
                f"of any Master sheet. Sheets checked: {available}"
            )

        master_rows = {}
        for row in selected_sheet.iter_rows(
            min_row=header_row_number + 1,
            values_only=True
        ):
            if not row:
                continue
            symbol = normalize_stock_symbol(row[0] if len(row) else None)
            if symbol:
                master_rows[symbol] = row

        # Rank every stock using the requested panel-specific direction:
        # H2L uses Sum O2L.10 with the LOWEST value ranked 1.
        # L2H uses Sum O2H.10 with the HIGHEST value ranked 1.
        # Ties share the same competition rank.
        rank_source_index = header_columns[rank_source_column] - 1

        def numeric_value(value):
            if value is None:
                return None
            try:
                cleaned = str(value).replace(",", "").replace("%", "").strip()
                return float(cleaned)
            except (TypeError, ValueError):
                return None

        ranked_values = []
        for master_symbol, master_row in master_rows.items():
            raw_rank_value = (
                master_row[rank_source_index]
                if rank_source_index < len(master_row) else None
            )
            numeric_rank_value = numeric_value(raw_rank_value)
            if numeric_rank_value is not None:
                ranked_values.append((numeric_rank_value, master_symbol))

        ranked_values.sort(
            key=lambda item: item[0],
            reverse=(rank_source_column != "Sum O2L.10")
        )
        master_ranks = {}
        previous_value = None
        current_rank = 0
        for position, (rank_value, master_symbol) in enumerate(ranked_values, start=1):
            if previous_value is None or rank_value != previous_value:
                current_rank = position
                previous_value = rank_value
            master_ranks[master_symbol] = current_rank

        results = []
        matched_count = 0
        for _, stock in top_stocks.iterrows():
            display_symbol = stock.get("NSE Symbol")
            symbol = normalize_stock_symbol(display_symbol)
            master_row = master_rows.get(symbol)
            result = {
                "NSE Symbol": display_symbol,
                "% Chg": stock.get("% Chg")
            }

            if master_row is None:
                for column_name in output_columns[:2]:
                    result[column_name] = "Not found"
                result[f"{rank_source_column} Rank"] = ""
                for column_name in output_columns[2:]:
                    result[column_name] = "Not found"
            else:
                matched_count += 1
                for column_name in output_columns[:2]:
                    column_index = header_columns[column_name] - 1
                    raw_value = (
                        master_row[column_index]
                        if column_index < len(master_row) else None
                    )
                    # Display Sum O2L.10 and Sum O2H.10 consistently
                    # with exactly two decimal places when the value is numeric.
                    try:
                        numeric_display_value = float(
                            str(raw_value).replace(",", "").replace("%", "").strip()
                        ) if raw_value is not None else None
                        result[column_name] = (
                            f"{numeric_display_value:.2f}"
                            if numeric_display_value is not None
                            else raw_value
                        )
                    except (TypeError, ValueError):
                        result[column_name] = raw_value

                # Display the rank calculated from this panel's source column.
                result[f"{rank_source_column} Rank"] = master_ranks.get(symbol, "")

                # Show only text/numbers enclosed in parentheses in the last two columns.
                for column_name in output_columns[2:]:
                    column_index = header_columns[column_name] - 1
                    raw_value = (
                        master_row[column_index]
                        if column_index < len(master_row) else None
                    )
                    matches = re.findall(r"\(([^()]*)\)", str(raw_value or ""))
                    result[column_name] = ", ".join(
                        value.strip() for value in matches if value.strip()
                    ) if matches else ""

            results.append(result)

        if matched_count == 0:
            return results, (
                "None of the four selected stock symbols matched column A in "
                f"Master sheet '{selected_sheet.title}'. Check that Master column A "
                "contains NSE symbols (for example, SBIN)."
            )

        return results, None
    except Exception as error:
        return [], f"Could not read Master Excel: {error}"
    finally:
        if workbook is not None:
            workbook.close()


def clear_index_session_data():
    """
    Remove uploaded Index data and signal candidates from this browser session.
    Streamlit session_state is isolated per connected user session.
    """
    for key in (
        "index_file_bytes",
        "index_file_name",
        "index_file_owner_id",
        "trade_candidates_H2L",
        "trade_candidates_L2H",
        "trade_candidates_index2_H2L",
        "trade_candidates_index2_L2H",
    ):
        st.session_state.pop(key, None)




def clear_inactive_plan_request_session():
    """Keep a plan-request confirmation private to the inactive account flow."""
    for key in (
        "inactive_account_request",
        "inactive_plan_request_sent",
        "inactive_plan_choice",
    ):
        st.session_state.pop(key, None)


def logout():
    try:
        sb.auth.sign_out()
    except Exception:
        pass

    clear_index_session_data()
    clear_inactive_plan_request_session()
    st.session_state.user = None
    st.session_state.profile = None
    st.session_state.is_admin = False
    st.session_state.recovery = False
    st.session_state.session_login_started_at = None
    st.session_state.pop("session_expired_notice", None)
    st.rerun()


def expire_login_session():
    """Sign out the current user after the one-hour login limit."""
    try:
        sb.auth.sign_out()
    except Exception:
        pass

    clear_index_session_data()
    clear_inactive_plan_request_session()
    st.session_state.user = None
    st.session_state.profile = None
    st.session_state.is_admin = False
    st.session_state.recovery = False
    st.session_state.session_login_started_at = None
    st.session_state.session_expired_notice = True


# ============================================================
# PASSWORD RECOVERY
# ============================================================

if "code" in st.query_params:

    try:
        sb.auth.exchange_code_for_session(
            {
                "auth_code":
                st.query_params["code"]
            }
        )

        st.session_state.recovery = True
        st.query_params.clear()
        st.rerun()

    except Exception as e:
        st.error(f"Recovery error: {e}")
        st.stop()


if st.session_state.recovery:

    st.title("Reset Password")

    p1 = st.text_input(
        "New Password",
        type="password"
    )

    p2 = st.text_input(
        "Confirm Password",
        type="password"
    )

    if st.button(
        "Update Password",
        use_container_width=True
    ):

        if len(p1) < 6:
            st.error(
                "Password must be at least 6 characters."
            )

        elif p1 != p2:
            st.error(
                "Passwords do not match."
            )

        else:

            try:
                sb.auth.update_user(
                    {"password": p1}
                )

                st.success(
                    "Password updated successfully."
                )

                st.session_state.user = None
                st.session_state.profile = None
                st.session_state.recovery = False

                st.rerun()

            except Exception as e:
                st.error(str(e))

    st.stop()


# ============================================================
# INACTIVE ACCOUNT PLAN REQUEST
# ============================================================

PLAN_REQUEST_WEBHOOK = "https://script.google.com/macros/s/AKfycbyQQuarJ89YwLFKu00yJRQIujMZEcPYujIeWLazGN9ej1rG1HWjreddIJ-NXUoxCDU8bg/exec"


@st.dialog("Your Trial Session Has Ended", width="medium")
def show_inactive_plan_dialog():
    pending = st.session_state.get("inactive_account_request") or {}
    if not pending:
        return

    st.markdown(
        """
        <style>
        [data-testid="stDialog"] [role="dialog"] {
            border: 1px solid #D8E8E2;
            border-radius: 24px;
            background: linear-gradient(145deg, #FFFFFF 0%, #F7FCF9 100%);
            box-shadow: 0 24px 70px rgba(15, 60, 45, .18);
        }
        [data-testid="stDialog"] [data-testid="stDialogHeader"] {
            border-bottom: 1px solid #E6F0EB;
            padding-bottom: .75rem;
        }
        [data-testid="stDialog"] [data-testid="stRadio"] > label {
            color: #23483C;
            font-weight: 800;
            font-size: .9rem;
            margin-bottom: .65rem;
        }
        [data-testid="stDialog"] [data-testid="stRadio"] [role="radiogroup"] {
            gap: 10px;
        }
        [data-testid="stDialog"] [data-testid="stRadio"] [role="radiogroup"] > label {
            align-items: center;
            border: 1px solid #DCEAE3;
            border-radius: 15px;
            background: #FFFFFF;
            padding: 13px 15px;
            min-height: 56px;
            box-shadow: 0 3px 10px rgba(20, 70, 50, .045);
            transition: border-color .18s ease, background .18s ease, box-shadow .18s ease;
        }
        [data-testid="stDialog"] [data-testid="stRadio"] [role="radiogroup"] > label:hover {
            border-color: #55A987;
            background: #F4FBF7;
        }
        [data-testid="stDialog"] [data-testid="stRadio"] [role="radiogroup"] > label:has(input:checked) {
            border: 1.6px solid #16845B;
            background: linear-gradient(105deg, #EAF8F0 0%, #F8FDF9 100%);
            box-shadow: inset 4px 0 0 #16845B, 0 5px 15px rgba(22, 132, 91, .10);
        }
        [data-testid="stDialog"] [data-testid="stRadio"] [role="radiogroup"] > label p {
            color: #173F31 !important;
            font-weight: 750;
            line-height: 1.35;
            margin: 0;
        }
        [data-testid="stDialog"] [data-testid="stButton"] button {
            min-height: 48px;
            border: 0;
            border-radius: 13px;
            color: #FFFFFF;
            font-weight: 850;
            letter-spacing: .01em;
            background: linear-gradient(100deg, #075B42 0%, #13865C 55%, #28A879 100%);
            box-shadow: 0 8px 18px rgba(19, 134, 92, .22);
        }
        [data-testid="stDialog"] [data-testid="stButton"] button:hover {
            border: 0;
            background: linear-gradient(100deg, #064B38 0%, #0F754F 55%, #219568 100%);
            box-shadow: 0 10px 22px rgba(19, 134, 92, .28);
        }
        </style>
        <div style="text-align:center;padding:8px 8px 18px;">
          <div style="display:inline-flex;align-items:center;justify-content:center;width:58px;height:58px;
                      border-radius:18px;background:linear-gradient(145deg,#E2F7EB,#F3FBF6);
                      border:1px solid #CBE9D8;font-size:28px;margin-bottom:12px;">⏳</div>
          <div style="font-size:11px;font-weight:900;letter-spacing:2.2px;color:#16845B;margin-bottom:7px;">
            6THSENSE · VARDAAN
          </div>
          <div style="font-size:24px;line-height:1.2;font-weight:900;letter-spacing:-.6px;color:#173F31;margin-bottom:9px;">
            Your Trial Session Has Ended
          </div>
          <div style="max-width:420px;margin:0 auto;font-size:13px;line-height:1.65;color:#61766B;">
            Choose an access plan below to request an extension. We’ll email your request to the administrator for review.
          </div>
        </div>
        <div style="height:1px;background:linear-gradient(90deg,transparent,#DCEAE3,transparent);margin:0 0 15px;"></div>
        """,
        unsafe_allow_html=True,
    )

    plans = {
        "₹250  ·  15 days  ·  Trial extension": "15_days",
        "₹500  ·  1 month": "1_month",
        "₹1,200  ·  3 months": "3_months",
    }

    if st.session_state.get("inactive_plan_request_sent"):
        st.markdown(
            """
            <div style="text-align:center;padding:18px 8px 12px;">
              <div style="font-size:34px;margin-bottom:8px;">✉️</div>
              <div style="font-size:18px;font-weight:850;color:#176B4C;">Request sent successfully</div>
              <div style="font-size:13px;line-height:1.6;color:#64766D;margin-top:7px;">
                Your plan request has been emailed to the administrator. Your account will remain inactive until approval.
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Close", use_container_width=True):
            st.session_state.pop("inactive_account_request", None)
            st.session_state.pop("inactive_plan_request_sent", None)
            st.rerun()
        return

    selected_label = st.radio(
        "SELECT YOUR ACCESS PLAN",
        list(plans.keys()),
        key="inactive_plan_choice",
    )

    st.markdown(
        """
        <div style="display:flex;align-items:center;gap:8px;padding:10px 12px;margin:8px 0 14px;
                    border-radius:12px;background:#F1F8F4;border:1px solid #DFEEE5;
                    color:#526B5E;font-size:12px;line-height:1.5;">
          <span style="font-size:16px;">🔒</span>
          <span>Your account stays inactive until the administrator reviews and approves your request.</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button("Submit Extension Request  →", type="primary", use_container_width=True):
        request_token = str(st.secrets.get("PLAN_REQUEST_TOKEN", "") or "").strip()
        if not request_token:
            st.error(
                "Plan request email is not configured yet. "
                "Please contact the administrator."
            )
            return

        payload = {
            "action": "plan_request",
            "token": request_token,
            "plan": plans[selected_label],
            "account_email": str(pending.get("email", "")).strip(),
            "account_id": str(pending.get("user_id", "")).strip(),
        }

        try:
            with st.spinner("Sending your request..."):
                response = requests.post(
                    PLAN_REQUEST_WEBHOOK,
                    json=payload,
                    timeout=25,
                )
                response.raise_for_status()
                result = response.json()

            if result.get("success"):
                st.session_state["inactive_plan_request_sent"] = True
                st.rerun()
            else:
                st.error(
                    result.get("message", "Could not send the request. Please try again.")
                )
        except Exception:
            st.error(
                "We could not send your request right now. Please try again later "
                "or contact the administrator."
            )


# ============================================================
# LOGIN
# ============================================================

# Enforce an absolute one-hour login period for every account, including admins.
login_started_at = st.session_state.get("session_login_started_at")
if (
    st.session_state.user is not None
    and login_started_at is not None
    and time.time() - login_started_at >= 60 * 60
):
    expire_login_session()

if st.session_state.user is None:

    # Login palette changes automatically according to Indian Standard Time.
    login_clock = datetime.now(ZoneInfo("Asia/Kolkata"))
    login_minute = login_clock.hour * 60 + login_clock.minute

    # One fixed Pistachio palette across the complete application.
    login_theme = {
        "name": "Pistachio",
        "page_a": "#FBFDF7", "page_b": "#F4F8EF",
        "deep": "#365B3B", "primary": "#658B4E",
        "accent": "#8FAF72", "highlight": "#B7D7A8",
        "heading": "#365B3B", "heading_end": "#658B4E",
        "card": "#FFFFFF", "border": "#C8DDB5",
        "focus": "#658B4E", "shadow": "101, 139, 78",
    }

    st.markdown(
        f"""
        <style>
        [data-testid="stAppViewContainer"] {{
            background:
                radial-gradient(ellipse at 8% 8%, {login_theme["accent"]}30, transparent 36%),
                radial-gradient(ellipse at 92% 18%, {login_theme["highlight"]}35, transparent 34%),
                linear-gradient(145deg, {login_theme["page_a"]} 0%, #FFFFFF 48%, {login_theme["page_b"]} 100%);
        }}
        .stApp {{
            --brand-flower-color: {login_theme["primary"]};
        }}
        [data-testid="stMainBlockContainer"] {{
            max-width: 680px;
            padding-top: 4.5rem;
        }}
        [data-testid="stMainBlockContainer"] h1 {{
            position: relative;
            text-align: center;
            font-weight: 900;
            letter-spacing: -0.045em;
            background: linear-gradient(100deg, {login_theme["deep"]} 0%, {login_theme["primary"]} 38%, {login_theme["accent"]} 70%, {login_theme["highlight"]} 100%);
            -webkit-background-clip: text;
            background-clip: text;
            color: transparent;
        }}
        [data-testid="stMainBlockContainer"] h2 {{
            color: {login_theme["heading"]};
            text-align: center;
            font-weight: 800;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stForm"] {{
            background: linear-gradient(145deg, rgba(255,255,255,.99), {login_theme["card"]} 58%, {login_theme["page_b"]} 100%);
            border: 1px solid {login_theme["border"]};
            border-radius: 20px;
            padding: 1.35rem 1.35rem 1.1rem;
            box-shadow: 0 14px 38px rgba({login_theme["shadow"]},.12), 0 2px 8px {login_theme["highlight"]}20;
        }}
        [data-testid="stMainBlockContainer"] input {{
            border-radius: 11px;
            border-color: {login_theme["border"]};
            background: #ffffff;
        }}
        [data-testid="stMainBlockContainer"] input:focus {{
            border-color: {login_theme["focus"]};
            box-shadow: 0 0 0 1px {login_theme["focus"]};
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stFormSubmitButton"] button,
        [data-testid="stMainBlockContainer"] [data-testid="stButton"] button {{
            color: #ffffff;
            font-weight: 800;
            border: 0;
            border-radius: 12px;
            background: linear-gradient(105deg, {login_theme["deep"]} 0%, {login_theme["primary"]} 42%, {login_theme["accent"]} 76%, {login_theme["highlight"]} 100%);
            box-shadow: 0 5px 14px rgba({login_theme["shadow"]},.22);
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stFormSubmitButton"] button:hover,
        [data-testid="stMainBlockContainer"] [data-testid="stButton"] button:hover {{
            filter: brightness(1.06);
            box-shadow: 0 7px 18px rgba({login_theme["shadow"]},.29);
        }}
        
        @keyframes dependentSignalShimmer {{
            0% {{ background-position:0% 50%; filter:brightness(1); }}
            50% {{ background-position:100% 50%; filter:brightness(1.12); }}
            100% {{ background-position:0% 50%; filter:brightness(1); }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.title(
        "6thSense-Vardaan"
    )

    st.subheader("Login")

    if st.session_state.pop("session_expired_notice", False):
        st.info("Your 1-hour login session has expired. Please log in again.")

    with st.form("login_form"):

        email = st.text_input(
            "Email / User ID"
        )

        password = st.text_input(
            "Password",
            type="password"
        )

        login_button = st.form_submit_button(
            "Login",
            use_container_width=True
        )

    if login_button:

        try:

            result = sb.auth.sign_in_with_password(
                {
                    "email": email.strip(),
                    "password": password
                }
            )

            user = result.user
            prof = get_profile(user.id)

            if not prof:
                st.error(
                    "Profile not found."
                )

            elif not prof["is_active"]:
                st.session_state["inactive_account_request"] = {
                    "email": str(getattr(user, "email", "") or email).strip(),
                    "user_id": str(user.id),
                }
                st.session_state.pop("inactive_plan_request_sent", None)
                try:
                    sb.auth.sign_out()
                except Exception:
                    pass
                st.rerun()

            else:

                # Never carry a previous account's plan-request confirmation
                # into a newly authenticated admin or user session.
                clear_inactive_plan_request_session()
                st.session_state.user = user
                st.session_state.profile = prof
                st.session_state.is_admin = (
                    prof["role"] == "admin"
                )
                # Start each fresh login on AutoGreen, with both navigation
                # controls visibly selecting the same dashboard.
                st.session_state["main_dashboard_default_index_v2"] = "Index Toppers"
                st.session_state["sidebar_dashboard_nav_v1"] = "Index Toppers"
                st.session_state["bottom_dashboard_nav_v1"] = "Index Toppers"
                st.session_state.session_login_started_at = time.time()
                st.session_state.pop("session_expired_notice", None)

                st.rerun()

        except Exception:
            st.error(
                "Invalid email or password."
            )

    if st.session_state.get("inactive_account_request"):
        show_inactive_plan_dialog()

    # --------------------------------------------------------
    # FORGOT PASSWORD
    # --------------------------------------------------------

    st.divider()

    st.subheader(
        "Forgot Password"
    )

    reset_email = st.text_input(
        "Email for password reset"
    )

    if st.button(
        "Send Reset Link",
        use_container_width=True
    ):

        try:

            host = st.context.headers.get(
                "host",
                ""
            )

            redirect_url = (
                "https://" + host
            )

            sb.auth.reset_password_for_email(
                reset_email.strip(),
                {
                    "redirect_to":
                    redirect_url
                }
            )

            st.success(
                "Password reset link sent."
            )

        except Exception as e:
            st.error(str(e))

    st.stop()


# ============================================================
# LOGGED-IN USER
# ============================================================

user = st.session_state.user
profile = st.session_state.profile
is_admin = st.session_state.is_admin

# Start the one-hour clock for sessions that were already active during deployment.
if st.session_state.session_login_started_at is None:
    st.session_state.session_login_started_at = time.time()

# Check the one-hour limit automatically every 30 seconds while the app is open.
@st.fragment(run_every="30s")
def session_timeout_monitor():
    started_at = st.session_state.get("session_login_started_at")
    if (
        st.session_state.get("user") is not None
        and started_at is not None
        and time.time() - started_at >= 60 * 60
    ):
        expire_login_session()
        st.rerun()


session_timeout_monitor()

# ============================================================
# BLUE & SILVER DASHBOARD THEME
# Green H2L and orange L2H priority panels keep their own colors.
# ============================================================

st.markdown("""
<style>
/* Cool silver canvas and restrained blue accents for the general UI. */
.stApp {
    background: linear-gradient(135deg, #f7f9fc 0%, #edf2f8 52%, #f8fafc 100%);
}
[data-testid="stHeader"] {
    background: rgba(247, 249, 252, 0.88);
}
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #eaf0f7 0%, #f5f7fa 100%);
    border-right: 1px solid #d5deea;
}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
[data-testid="stSidebar"] label {
    color: #263b55;
}
h1, h2, h3 {
    color: #183b63;
    letter-spacing: -0.025em;
}
h2, h3 {
    border-bottom: 1px solid #d7e0eb;
    padding-bottom: 0.35rem;
}
[data-testid="stMetric"] {
    background: linear-gradient(145deg, #ffffff 0%, #eef3f8 100%);
    border: 1px solid #d7e0eb;
    border-radius: 12px;
    padding: 0.75rem 0.9rem;
    box-shadow: 0 3px 12px rgba(34, 65, 100, 0.045);
}
[data-testid="stDataFrame"],
[data-testid="stTable"] {
    border: 1px solid #d6dfeb;
    border-radius: 10px;
    overflow: hidden;
}
.stButton > button,
.stDownloadButton > button,
[data-testid="stFormSubmitButton"] > button {
    border: 1px solid #9db5d1;
    border-radius: 9px;
    color: #173e68;
    background: linear-gradient(180deg, #ffffff 0%, #e8eef6 100%);
    font-weight: 600;
}
.stButton > button:hover,
.stDownloadButton > button:hover,
[data-testid="stFormSubmitButton"] > button:hover {
    border-color: #4779ad;
    color: #12365c;
    background: #dce8f5;
}
[data-testid="stTextInput"] input,
[data-testid="stNumberInput"] input,
[data-testid="stSelectbox"] > div,
[data-testid="stFileUploader"] section {
    border-color: #cbd7e5;
}
hr {
    border-color: #d4deea;
}
[data-testid="stExpander"] {
    border: 1px solid #d5dfeb;
    border-radius: 10px;
    background: rgba(255,255,255,0.58);
}
[data-testid="stAlert"] {
    border-radius: 10px;
}

/* Professional sidebar navigation */
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #e8eef6 0%, #f7f9fc 100%);
}
/* Compact sidebar width while preserving its existing theme and navigation. */
@media (min-width: 768px) {
    [data-testid="stSidebar"] {
        width: 260px !important;
        min-width: 260px !important;
        max-width: 260px !important;
        flex: 0 0 260px !important;
    }
}
@media (max-width: 767px) {
    [data-testid="stSidebar"] {
        width: min(78vw, 230px) !important;
        min-width: min(78vw, 230px) !important;
        max-width: min(78vw, 230px) !important;
    }
}
[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h2 {
    color: #173e68;
    border: 0;
    padding: 0;
    margin-bottom: 0.15rem;
}
[data-testid="stSidebar"] [data-testid="stRadio"] > label {
    color: #60758e;
    font-size: 0.72rem;
    font-weight: 800;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    margin: 0.75rem 0 0.55rem;
}
[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] {
    gap: 0.45rem;
}
[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label {
    display: flex;
    align-items: center;
    min-height: 3rem;
    padding: 0.55rem 0.8rem;
    margin: 0;
    border: 1px solid #d7e1ed;
    border-radius: 12px;
    background: rgba(255,255,255,0.78);
    box-shadow: 0 2px 7px rgba(30, 61, 95, 0.035);
    transition: all 150ms ease;
}
[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:hover {
    border-color: #8eabc9;
    background: #ffffff;
    transform: translateX(2px);
}
[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {
    border: 1px solid #376b9e;
    background: linear-gradient(110deg, #dce9f7 0%, #f5f8fc 100%);
    box-shadow: inset 3px 0 0 #285d91, 0 3px 10px rgba(30, 61, 95, 0.07);
}
[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label p {
    color: #294663;
    font-weight: 650;
    font-size: 0.94rem;
}
[data-testid="stSidebar"] .stButton > button {
    min-height: 2.75rem;
    border-radius: 11px;
    border: 1px solid #c6d3e2;
    font-weight: 700;
    letter-spacing: 0.01em;
}
[data-testid="stSidebar"] .stButton > button:hover {
    border-color: #4779ad;
    box-shadow: 0 4px 12px rgba(35, 77, 120, 0.10);
}
</style>
""", unsafe_allow_html=True)




# ============================================================
# SIDEBAR
# ============================================================

with st.sidebar:

    header_brand_col, header_signal_col = st.columns([1.0, 1.25], gap="small")
    with header_brand_col:
        st.markdown(
            """
            <div style="padding:0.10rem 0 0.15rem;margin:0;line-height:1;">
              <div style="color:#71849a;font-size:0.68rem;font-weight:800;letter-spacing:0.18em;line-height:0.98;margin:0;">6THSENSE</div>
              <div style="color:#173e68;font-size:1.35rem;font-weight:850;letter-spacing:-0.04em;line-height:0.98;margin:0;">VARDAAN</div>
              <div style="color:#71849a;font-size:0.76rem;line-height:1;margin:0;">Your market workspace</div>
            </div>
            """.replace("VARDAAN", "VARDAAN"),
            unsafe_allow_html=True
        )
    # Only automatic white-font signals enable Stock of the Day navigation.
    try:
        _stock_day_nav_bytes = get_cached_header_master_bytes()
        stock_day_nav_buy_symbols, stock_day_nav_sell_symbols = get_stock_day_font_signal_symbols(_stock_day_nav_bytes)
    except Exception:
        _stock_day_nav_bytes = None
        stock_day_nav_buy_symbols, stock_day_nav_sell_symbols = [], []
    try:
        _stock_day_nav_manual_entries = load_stock_day_manual_entries()
    except Exception:
        _stock_day_nav_manual_entries = []
    stock_day_nav_manual_visible = any(
        normalize_stock_symbol(item.get("symbol"))
        and str(item.get("side", "")).upper() in ("BUY", "SELL")
        for item in _stock_day_nav_manual_entries
    )
    stock_day_nav_visible = bool(
        stock_day_nav_buy_symbols or stock_day_nav_sell_symbols
        or stock_day_nav_manual_visible
    )

    with header_signal_col:
        if stock_day_nav_visible:
            try:
                # The builder uses only automatic white-font signals.
                header_signal_cards = build_compact_header_signal_cards(_stock_day_nav_bytes)
                render_compact_header_signal_deck(header_signal_cards)
            except Exception:
                pass
    render_signal_history_sidebar()
    st.markdown(
        f"""
        <div style="
            padding:0.75rem 0.8rem;
            border:1px solid #d7e1ed;
            border-radius:12px;
            background:rgba(255,255,255,0.78);
            margin-bottom:0.65rem;
        ">
            <div style="font-size:0.68rem;color:#71849a;font-weight:800;
                        letter-spacing:0.09em;text-transform:uppercase;">
                Signed in as
            </div>
            <div style="font-size:0.86rem;color:#294663;font-weight:650;
                        overflow-wrap:anywhere;margin-top:0.18rem;">
                {html.escape(str(user.email or ""))}
            </div>
            <div style="font-size:0.75rem;color:#60758e;margin-top:0.35rem;">
                {'Administrator' if is_admin else 'User'}
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    # Default every signed-in account to Index Toppers once per browser session.
    dashboard_default_initialized_key = f"_dashboard_default_initialized_v3_{user.id}"
    if not st.session_state.get(dashboard_default_initialized_key):
        st.session_state["main_dashboard_default_index_v2"] = "Index Toppers"
        st.session_state["sidebar_dashboard_nav_v1"] = "Index Toppers"
        st.session_state["bottom_dashboard_nav_v1"] = "Index Toppers"
        st.session_state[dashboard_default_initialized_key] = True

    # Recover safely if a selector key is missing without changing an existing choice.
    if "sidebar_dashboard_nav_v1" not in st.session_state:
        st.session_state["sidebar_dashboard_nav_v1"] = st.session_state.get(
            "main_dashboard_default_index_v2", "Index Toppers"
        )

    if "bottom_dashboard_nav_v1" not in st.session_state:
        st.session_state["bottom_dashboard_nav_v1"] = st.session_state.get(
            "main_dashboard_default_index_v2", "Index Toppers"
        )

    # Match Signal: Stock of the Day is a navigation option only when
    # at least one green/red-font stock or valid manual signal is available.
    dashboard_options = ["Index Toppers", "TR.Star", "20D HL Signal"]
    if stock_day_nav_visible:
        dashboard_options.append("Stock of the Day")
    dashboard_options.append("Master Excel")
    allowed_dashboards = set(dashboard_options)
    for nav_key in ("main_dashboard_default_index_v2", "sidebar_dashboard_nav_v1", "bottom_dashboard_nav_v1"):
        if st.session_state.get(nav_key) not in allowed_dashboards:
            st.session_state[nav_key] = "Index Toppers"

    def sync_sidebar_dashboard_to_main():
        selected_dashboard = st.session_state["sidebar_dashboard_nav_v1"]
        st.session_state["main_dashboard_default_index_v2"] = selected_dashboard
        st.session_state["bottom_dashboard_nav_v1"] = selected_dashboard

    def sync_bottom_dashboard_to_main():
        selected_dashboard = st.session_state["bottom_dashboard_nav_v1"]
        st.session_state["main_dashboard_default_index_v2"] = selected_dashboard
        st.session_state["sidebar_dashboard_nav_v1"] = selected_dashboard

    st.radio(
        "Sidebar dashboard navigation",
        dashboard_options,
        format_func=lambda item: {
            "Index Toppers": "🏆  Index Toppers",
            "TR.Star": "⭐  TR.Star",
            "20D HL Signal": "📈  20D HL Signal",
            "Stock of the Day": "📅  Stock of the Day",
            "Master Excel": "📊  Master Excel",
        }[item],
        key="sidebar_dashboard_nav_v1",
        on_change=sync_sidebar_dashboard_to_main,
        label_visibility="collapsed",
    )

    st.divider()
    if st.button(
        "↪  Log out",
        use_container_width=True,
        type="secondary",
        key="sidebar_logout_button"
    ):
        logout()

page = st.session_state.get("main_dashboard_default_index_v2", "Index Toppers")

if page == "Index Toppers":
    render_index_toppers_dashboard()


elif page == "TR.Star":
    render_trstar_dashboard()

elif page == "20D HL Signal":
    render_20d_hl_signal_dashboard()

elif page == "Stock of the Day":
    render_stock_of_the_day_dashboard()


elif page == "Master Excel":

# MASTER FILE
    # ============================================================

    st.markdown("""
    <style>
    .masterx-hero {
        position:relative; overflow:hidden; padding:25px 26px; margin:4px 0 18px;
        border-radius:20px; color:#173B50;
        background:linear-gradient(105deg,#EAF7FF 0%,#DDF2FC 52%,#EFF9FF 100%);
        box-shadow:0 10px 26px rgba(56,130,165,.10);
        border:1px solid #B9DDED;
    }
    .masterx-hero:after {
        content:""; position:absolute; width:190px; height:190px; right:-45px; top:-95px;
        border:24px solid rgba(22,143,192,.10); border-radius:50%;
    }
    .masterx-kicker {font-size:10px;letter-spacing:2.1px;font-weight:850;color:#168FC0;text-transform:uppercase;}
    .masterx-title {font-size:clamp(25px,3vw,34px);font-weight:900;line-height:1.12;margin:7px 0 6px;color:#123B5D;}
    .masterx-subtitle {font-size:13px;line-height:1.5;color:#557084;max-width:680px;}
    .masterx-status {
        display:flex;align-items:center;gap:12px;padding:14px 16px;margin:0 0 18px;
        border-radius:15px;background:linear-gradient(105deg,#EAF7FF,#DDF2FC 52%,#EFF9FF);
        border:1px solid #B9DDED;color:#173B50;
    }
    .masterx-status-dot {width:11px;height:11px;flex:0 0 11px;border-radius:50%;background:#38BDF8;box-shadow:0 0 0 5px rgba(56,189,248,.16);}
    .masterx-status-dot.offline {background:#38BDF8;box-shadow:0 0 0 5px rgba(56,189,248,.16);}
    .masterx-status-title {font-size:14px;font-weight:850;line-height:1.3;}
    .masterx-status-note {font-size:11px;color:#557084;margin-top:3px;}
    .masterx-section {
        display:flex;align-items:center;gap:11px;padding:12px 15px;margin:18px 0 12px;
        border-radius:13px;background:linear-gradient(100deg,#E7F6FF,#DCEFFD 48%,#F0FAFF);
        border:1px solid #C6E2F1;color:#173B50;font-weight:850;font-size:14px;
    }
    .masterx-section-icon {
        display:flex;align-items:center;justify-content:center;width:30px;height:30px;
        border-radius:10px;background:linear-gradient(135deg,#FFFFFF,#DDF2FC,#B9E8F5);
        color:#155E91;font-size:15px;
    }
    div[data-testid="stDownloadButton"] button {
        border:1px solid #B9DDED!important;color:#155E91!important;font-weight:800!important;
        background:linear-gradient(100deg,#FFFFFF,#EAF7FF 55%,#DDF2FC)!important;
        box-shadow:0 4px 12px rgba(56,130,165,.10)!important;border-radius:12px!important;
    }
    div[data-testid="stDownloadButton"] button:hover {background:#DDF2FC!important;border-color:#168FC0!important;}

    /* Master Excel page: keep the complete sidebar in the fixed ice-blue theme. */
    .stApp { --signal-nav-border:#B9DDED; --signal-nav-accent:#168FC0; --signal-nav-soft:#DDF2FC; --signal-nav-canvas:#EAF7FF; --signal-nav-text:#173B50; }
    [data-testid="stSidebar"] {
        background:linear-gradient(180deg,#DDF2FC 0%,#EAF7FF 42%,#F7FCFF 100%) !important;
        border-right:1.5px solid #9CCFE5 !important;
        box-shadow:inset -8px 0 24px rgba(23,101,139,.08) !important;
    }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] div,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"],
    [data-testid="stSidebar"] [data-testid="stText"],
    [data-testid="stSidebar"] [data-testid="stAlert"] {
        color:#173B50 !important;
    }
    [data-testid="stSidebar"] div[style*="font-size:1.35rem"] {
        color:#155E91 !important;
    }
    [data-testid="stSidebar"] div[style*="border-bottom"] {
        border-color:#A9D7EA !important;
    }
    [data-testid="stSidebar"] div[style*="border:1px solid"] {
        border-color:#B9DDED !important;
        background:linear-gradient(135deg,#FFFFFF 0%,#EAF7FF 100%) !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label {
        border:1px solid #B9DDED !important;
        border-radius:11px !important;
        background:linear-gradient(135deg,#FFFFFF 0%,#EAF7FF 100%) !important;
        box-shadow:0 2px 8px rgba(23,101,139,.08) !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:hover {
        border-color:#38BDF8 !important;
        background:linear-gradient(110deg,#DDF2FC 0%,#FFFFFF 100%) !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {
        border:1.5px solid #168FC0 !important;
        background:linear-gradient(110deg,#DDF2FC 0%,#FFFFFF 100%) !important;
        box-shadow:inset 4px 0 0 #168FC0,0 3px 10px rgba(23,101,139,.12) !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label p {
        color:#173B50 !important;
        font-weight:750 !important;
    }
    [data-testid="stSidebar"] .stButton > button,
    [data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button {
        border:1px solid #A9D7EA !important;
        border-radius:10px !important;
        color:#155E91 !important;
        background:linear-gradient(135deg,#FFFFFF 0%,#DDF2FC 100%) !important;
        box-shadow:0 3px 10px rgba(23,101,139,.08) !important;
    }
    [data-testid="stSidebar"] .stButton > button:hover,
    [data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button:hover {
        border-color:#168FC0 !important;
        background:linear-gradient(110deg,#DDF2FC 0%,#FFFFFF 100%) !important;
        color:#123B5D !important;
    }
    [data-testid="stSidebar"] input,
    [data-testid="stSidebar"] textarea {
        border-color:#A9D7EA !important;
        background:#FFFFFF !important;
        color:#173B50 !important;
    }
    [data-testid="stSidebar"] input:focus,
    [data-testid="stSidebar"] textarea:focus {
        border-color:#168FC0 !important;
        box-shadow:0 0 0 2px rgba(56,189,248,.18) !important;
    }
    
    /* Keep every Master Excel control within the same ice-blue and white palette. */
    [data-testid="stMainBlockContainer"] .stButton > button,
    [data-testid="stMainBlockContainer"] [data-testid="stFormSubmitButton"] button {
        border:1px solid #B9DDED !important;
        border-radius:11px !important;
        color:#155E91 !important;
        background:linear-gradient(135deg,#FFFFFF 0%,#EAF7FF 58%,#DDF2FC 100%) !important;
        box-shadow:0 3px 10px rgba(56,130,165,.09) !important;
        font-weight:800 !important;
    }
    [data-testid="stMainBlockContainer"] .stButton > button:hover,
    [data-testid="stMainBlockContainer"] [data-testid="stFormSubmitButton"] button:hover {
        border-color:#168FC0 !important;
        background:linear-gradient(110deg,#DDF2FC 0%,#FFFFFF 100%) !important;
        color:#123B5D !important;
    }
    [data-testid="stFileUploader"] section {
        background:#FFFFFF !important;
        border:1px dashed #A9D7EA !important;
        border-radius:12px !important;
        color:#173B50 !important;
    }
    [data-testid="stFileUploader"] section *,
    [data-testid="stFileUploader"] button {
        color:#155E91 !important;
    }
    [data-testid="stFileUploader"] button {
        border:1px solid #A9D7EA !important;
        background:linear-gradient(135deg,#FFFFFF 0%,#DDF2FC 100%) !important;
    }
    [data-testid="stMainBlockContainer"] input,
    [data-testid="stMainBlockContainer"] textarea,
    [data-testid="stMainBlockContainer"] [data-baseweb="select"] > div {
        border-color:#B9DDED !important;
        background-color:#FFFFFF !important;
        color:#173B50 !important;
    }
    </style>
    """, unsafe_allow_html=True)


    master = get_master()

    st.markdown("""
    <div class="masterx-hero">
      <div class="masterx-kicker">6THSENSE • DATA CONTROL CENTRE</div>
      <div class="masterx-title">Master Excel</div>
      <div class="masterx-subtitle">Your central workbook, organised in one place. View, download and manage the master data securely.</div>
    </div>
    """, unsafe_allow_html=True)

    if master:

        st.markdown("""
        <div class="masterx-status">
          <span class="masterx-status-dot"></span>
          <div><div class="masterx-status-title">Master workbook is available</div>
          <div class="masterx-status-note">The latest stored Excel file is ready to download.</div></div>
        </div>
        """, unsafe_allow_html=True)

        st.download_button(
            "Download Master Excel",
            data=master,
            file_name=MASTER_FILE,
            mime=EXCEL_MIME,
            use_container_width=True
        )

    else:

        st.markdown("""
        <div class="masterx-status">
          <span class="masterx-status-dot offline"></span>
          <div><div class="masterx-status-title">Master workbook not uploaded</div>
          <div class="masterx-status-note">An administrator can upload the .xlsx workbook below.</div></div>
        </div>
        """, unsafe_allow_html=True)


    # ============================================================
    # ADMIN PANEL
    # ============================================================

    if is_admin:
        st.markdown("""
        <div class="masterx-section"><span class="masterx-section-icon">⚙</span> ADMIN CONTROL PANEL</div>
        """, unsafe_allow_html=True)
        st.caption("Admin tools are grouped by task. Open only the section you need.")

        with st.expander("Upload / Replace Master Excel", expanded=True):
            # ========================================================
            # UPLOAD / REPLACE
            # ========================================================
    
            st.markdown("""
            <div class="masterx-section"><span class="masterx-section-icon">⇧</span> UPLOAD / REPLACE MASTER FILE</div>
            """, unsafe_allow_html=True)
    
            uploaded = st.file_uploader(
                "Select .xlsx file",
                type=["xlsx"]
            )
    
            if uploaded:
    
                if st.button(
                    "Save Master File",
                    use_container_width=True
                ):
    
                    try:
    
                        # Save ORIGINAL bytes directly.
                        # No pandas rewriting.
                        save_master(
                            uploaded.getvalue()
                        )
    
                        st.success(
                            "Master file uploaded successfully."
                        )
    
                        st.rerun()
    
                    except Exception as e:
                        st.error(
                            f"Upload error: {e}"
                        )

        with st.expander("20D HL Historical Data", expanded=False):
            st.caption("Optional historical source for 20D High/Low calculations. If no file is stored, the existing Yahoo data source remains active.")
            existing_20d_file = get_20d_hl_file()
            if existing_20d_file:
                st.success("20D HL file is uploaded and active. It is available to the dashboards only; no user download is provided.")
            else:
                st.info("No 20D HL file uploaded. Existing Yahoo-based calculations are active.")
            uploaded_20d_file = st.file_uploader(
                "Upload / replace 20D HL Excel file",
                type=["xlsx"],
                key="admin_upload_20d_hl_file",
            )
            if uploaded_20d_file and st.button(
                "Save 20D HL File",
                use_container_width=True,
                key="save_admin_20d_hl_file",
            ):
                try:
                    candidate_bytes = uploaded_20d_file.getvalue()
                    candidate_ranges = _parse_uploaded_20d_hl_ranges(candidate_bytes)
                    if not candidate_ranges:
                        raise ValueError("The workbook must contain daily sheets with Symbol, High and Low columns.")
                    save_20d_hl_file(candidate_bytes)
                    st.success(f"20D HL file uploaded successfully. {len(candidate_ranges)} stock symbols were recognised.")
                    st.rerun()
                except Exception as upload_20d_error:
                    st.error(f"20D HL upload failed: {upload_20d_error}")

        with st.expander("Modify Workbook — Cell Values & Font Colours", expanded=False):
            # ========================================================
            # MODIFY
            # ========================================================
    
            if master:
    
                st.divider()
    
                st.markdown("""
                <div class="masterx-section"><span class="masterx-section-icon">✎</span> MODIFY MASTER EXCEL</div>
                """, unsafe_allow_html=True)
    
                try:
    
                    wb = load_workbook(
                        io.BytesIO(master),
                        data_only=False
                    )
    
                    sheet = st.selectbox(
                        "Select Sheet",
                        wb.sheetnames
                    )
    
                    ws = wb[sheet]
    
                    cell = st.text_input(
                        "Cell Address",
                        value="A1"
                    ).strip().upper()
    
                    try:
    
                        old_value = ws[cell].value
    
                        st.write(
                            f"Current value: "
                            f"`{old_value}`"
                        )
    
                        new_value = st.text_input(
                            "New Value",
                            value=(
                                ""
                                if old_value is None
                                else str(old_value)
                            )
                        )
    
                        if st.button(
                            "Save Cell Change",
                            use_container_width=True
                        ):
    
                            # ONLY change cell value.
                            # Existing Excel formatting remains.
                            ws[cell].value = new_value
    
                            output = io.BytesIO()
    
                            wb.save(output)
    
                            save_master(
                                output.getvalue()
                            )
    
                            st.success(
                                "Cell updated successfully."
                            )
    
                            st.rerun()
    
                    except Exception:
                        st.error(
                            "Invalid cell address."
                        )
    
                    # Change font colour only for matching values in the selected sheet and column.
                    st.divider()
                    st.markdown("**Change Matching Cell Font Colour**")
                    st.caption(
                        f"Only cells matching the entered value in the selected sheet ({sheet}) "
                        "and column will change. All matching cells are updated; other sheets "
                        "and cells remain unchanged."
                    )
                    match_col1, match_col2 = st.columns(2)
                    with match_col1:
                        match_column_letter = st.text_input(
                            "Column Letter",
                            value="A",
                            key="master_match_font_column_letter",
                        ).strip().upper()
                        match_cell_value = st.text_area(
                            "Cell Value(s) to Find",
                            value="",
                            key="master_match_font_cell_value",
                            placeholder="Paste one stock per line, or separate symbols with commas/spaces. Example:\n360ONE\nNESTLEIND\nSUZLON",
                            height=130,
                        ).strip()
                    with match_col2:
                        # Only White and Black remain available in Master Excel.
                        # Reset any older saved Green/Red selection before rendering.
                        if st.session_state.get("master_match_font_colour_name") not in ("White", "Black"):
                            st.session_state["master_match_font_colour_name"] = "White"
                        match_font_colour_name = st.selectbox(
                            "Font Colour",
                            ["White", "Black"],
                            key="master_match_font_colour_name",
                        )
    
                    match_font_colour_hex = {
                        "White": "FFFFFFFF",
                        "Black": "FF000000",
                    }[match_font_colour_name]
    
                    if st.button(
                        "Apply Font Colour to Matching Cells",
                        use_container_width=True,
                        key="apply_master_matching_cell_font_colour",
                    ):
                        if not re.fullmatch(r"[A-Z]{1,3}", match_column_letter):
                            st.error("Enter a valid Excel column letter, such as A or U.")
                        elif not match_cell_value:
                            st.error("Enter one or more cell values, such as VEDL or 360ONE.")
                        else:
                            try:
                                from openpyxl.utils.cell import column_index_from_string
                                match_column_index = column_index_from_string(match_column_letter)
                                match_values = list(dict.fromkeys(
                                    value.strip().casefold()
                                    for value in re.split(r"[\s,;]+", match_cell_value)
                                    if value.strip()
                                ))
                                if match_column_index > ws.max_column:
                                    st.warning(
                                        f"Column {match_column_letter} has no matching cells "
                                        f"in the selected sheet ({sheet})."
                                    )
                                else:
                                    wanted_values = set(match_values)
                                    changed_cells = []
                                    found_values = set()
                                    for row_number in range(1, ws.max_row + 1):
                                        target_cell = ws.cell(
                                            row=row_number,
                                            column=match_column_index,
                                        )
                                        cell_value = target_cell.value
                                        if cell_value is None:
                                            continue
                                        normalized_value = str(cell_value).strip().casefold()
                                        if normalized_value in wanted_values:
                                            updated_font = copy.copy(target_cell.font)
                                            updated_font.color = match_font_colour_hex
                                            target_cell.font = updated_font
                                            changed_cells.append(target_cell.coordinate)
                                            found_values.add(normalized_value)
    
                                    if not changed_cells:
                                        st.warning(
                                            f"No exact match was found for any of the "
                                            f"{len(match_values)} entered value(s) in column "
                                            f"{match_column_letter} of sheet '{sheet}'. "
                                            "No changes were saved."
                                        )
                                    else:
                                        output = io.BytesIO()
                                        wb.save(output)
                                        save_master(output.getvalue())
                                        missing_values = sorted(wanted_values - found_values)
                                        st.success(
                                            f"{match_font_colour_name} font colour applied to "
                                            f"{len(changed_cells)} matching cell(s) for "
                                            f"{len(found_values)} stock value(s) in "
                                            f"'{sheet}' column {match_column_letter}."
                                        )
                                        if missing_values:
                                            st.info(
                                                "Not found in the selected column: "
                                                + ", ".join(value.upper() for value in missing_values)
                                            )
                                        st.rerun()
                            except Exception as colour_error:
                                st.error(
                                    f"Could not update matching cell font colour: {colour_error}"
                                )
    
                except Exception as e:
                    st.error(
                        f"Excel error: {e}"
                    )

        with st.expander("Manual Stock of the Day Signals", expanded=False):
            st.caption("Add any stock independently of Master Excel Column A. Saved entries appear on the Stock of the Day dashboard and sidebar.")
            with st.form("master_excel_manual_stock_day_form", clear_on_submit=True):
                manual_symbol = st.text_input("Stock Name / NSE Symbol").strip().upper()
                manual_side = st.selectbox("Signal", ["BUY", "SELL"])
                manual_entry = st.number_input("Entry Price", min_value=0.0, step=0.05, format="%.2f")
                manual_target = st.number_input("Target Price", min_value=0.0, step=0.05, format="%.2f")
                manual_submit = st.form_submit_button("Save Manual Stock Signal", use_container_width=True)
            if manual_submit:
                try:
                    if not manual_symbol or manual_entry <= 0 or manual_target <= 0:
                        st.error("Enter stock name, Entry Price and Target Price above zero.")
                    else:
                        upsert_stock_day_manual_record(manual_symbol, manual_side, manual_entry, manual_target)
                        st.success(f"{manual_symbol} {manual_side} signal saved permanently.")
                        st.rerun()
                except Exception as manual_error:
                    st.error(f"Could not save manual signal: {manual_error}")
    
            saved_manual_entries = load_stock_day_manual_entries()
            if saved_manual_entries:
                st.markdown("**Saved Manual Signals**")
                for manual_item in saved_manual_entries:
                    m_symbol = normalize_stock_symbol(manual_item.get("symbol"))
                    m_side = str(manual_item.get("side", "BUY")).upper()
                    m_status = "TARGET ACHIEVED" if manual_item.get("achieved") else "ACTIVE"
                    st.write(f"{m_symbol} · {m_side} · {m_status}")
                    with st.form(f"restart_manual_stock_{m_symbol}_{m_side}", clear_on_submit=False):
                        restart_entry = st.number_input(
                            f"{m_symbol} {m_side} New Entry Price",
                            min_value=0.0, value=float(manual_item.get("entry") or 0.0),
                            step=0.05, format="%.2f",
                        )
                        restart_target = st.number_input(
                            f"{m_symbol} {m_side} New Target Price",
                            min_value=0.0, value=float(manual_item.get("target") or 0.0),
                            step=0.05, format="%.2f",
                        )
                        restart_submit = st.form_submit_button("Start New Signal", use_container_width=True)
                    if restart_submit:
                        if restart_entry <= 0 or restart_target <= 0:
                            st.error("Enter new Entry Price and Target Price above zero.")
                        else:
                            try:
                                upsert_stock_day_manual_record(
                                    m_symbol, m_side, restart_entry, restart_target,
                                    reset_achieved=True,
                                )
                                st.success(f"{m_symbol} {m_side} restarted as a new signal.")
                                st.rerun()
                            except Exception as restart_error:
                                st.error(f"Could not restart {m_symbol}: {restart_error}")
                    if st.button(f"Remove {m_symbol} {m_side}", key=f"remove_manual_stock_{m_symbol}_{m_side}"):
                        try:
                            remaining = [item for item in saved_manual_entries
                                         if stock_day_manual_key(item.get("symbol"), item.get("side")) != stock_day_manual_key(m_symbol, m_side)]
                            save_stock_day_manual_entries(remaining)
                            st.rerun()
                        except Exception as remove_error:
                            st.error(f"Could not remove {m_symbol}: {remove_error}")

        with st.expander("Delete Master Excel", expanded=False):
            # ========================================================
            # DELETE MASTER
            # ========================================================
    
            st.divider()
    
            st.markdown("""
            <div class="masterx-section"><span class="masterx-section-icon">⌫</span> DELETE MASTER FILE</div>
            """, unsafe_allow_html=True)
    
            if master:
    
                if st.button(
                    "Delete Master Excel",
                    use_container_width=True
                ):
    
                    try:
    
                        delete_master()
    
                        st.success(
                            "Master file deleted."
                        )
    
                        st.rerun()
    
                    except Exception as e:
                        st.error(
                            f"Delete error: {e}"
                        )
    
            else:
    
                st.info(
                    "There is no Master file to delete."
                )
    
            # ========================================================
            # ========================================================

        # USER MANAGEMENT — ICE BLUE ADMIN CENTRE
        # ========================================================

        st.markdown("""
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
            display:flex;align-items:center;gap:11px;padding:12px 15px;margin:10px 0 12px;
            border-radius:13px;background:linear-gradient(100deg,#E7F6FF,#DCEFFD 48%,#F0FAFF);
            border:1px solid #C6E2F1;color:#173B50;font-weight:850;font-size:14px;
        }
        .userx-stat {
            border:1px solid #C6E2F1 !important;border-radius:14px !important;
            background:linear-gradient(135deg,#FFFFFF 0%,#EAF7FF 100%) !important;
            box-shadow:0 5px 15px rgba(23,101,139,.07) !important;
        }
        div[data-testid="stTabs"] [role="tablist"] {
            gap:8px !important;border-bottom:1px solid #B9DDED !important;
        }
        div[data-testid="stTabs"] button[role="tab"] {
            color:#155E91 !important;font-weight:800 !important;
            border-radius:10px 10px 0 0 !important;
        }
        div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
            background:linear-gradient(110deg,#DDF2FC 0%,#FFFFFF 100%) !important;
            border:1px solid #B9DDED !important;border-bottom:2px solid #168FC0 !important;
        }
        div[data-testid="stExpander"] {
            border:1px solid #C6E2F1 !important;border-radius:13px !important;
            background:linear-gradient(135deg,#FFFFFF 0%,#F4FBFF 100%) !important;
            box-shadow:0 4px 13px rgba(23,101,139,.06) !important;
        }
        div[data-testid="stExpander"] summary {
            color:#173B50 !important;font-weight:800 !important;
        }
        div[data-testid="stExpander"] [data-testid="stExpanderDetails"] {
            background:#F7FCFF !important;border-top:1px solid #C6E2F1 !important;
        }
        div[data-testid="stForm"] {
            border:1px solid #C6E2F1 !important;border-radius:14px !important;
            padding:14px !important;background:#F7FCFF !important;
        }
        div[data-testid="stTextInput"] input,
        div[data-testid="stSelectbox"] > div,
        div[data-testid="stCheckbox"] label,
        div[data-testid="stFileUploader"] section {
            border-color:#A9D7EA !important;
            color:#173B50 !important;
        }
        div[data-testid="stTextInput"] input,
        div[data-testid="stSelectbox"] > div {
            background:#FFFFFF !important;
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
            color:#123B5D !important;
        }
        </style>
        """, unsafe_allow_html=True)

        st.markdown("""
        <div class="userx-hero">
          <div class="userx-kicker">6THSENSE • ADMINISTRATION</div>
          <div class="userx-title">User Management</div>
          <div class="userx-note">Manage accounts, access roles and account status from one place. These controls are available only to administrators.</div>
        </div>
        """, unsafe_allow_html=True)

        try:
            users = admin.table("profiles").select("*").order("email").execute().data or []
            total_users = len(users)
            active_users = sum(1 for item in users if bool(item.get("is_active", True)))
            admin_users = sum(1 for item in users if str(item.get("role", "user")).lower() == "admin")

            metric_cols = st.columns(3)
            metric_values = [
                ("TOTAL USERS", total_users),
                ("ACTIVE USERS", active_users),
                ("ADMIN ACCOUNTS", admin_users),
            ]
            for metric_col, (metric_label, metric_value) in zip(metric_cols, metric_values):
                with metric_col:
                    st.markdown(
                        '<div class="userx-stat"><div class="userx-stat-label">'
                        + str(metric_label)
                        + '</div><div class="userx-stat-value">'
                        + str(metric_value)
                        + '</div></div>',
                        unsafe_allow_html=True,
                    )

            st.write("")
            manage_tab, add_tab = st.tabs(["Manage Users", "＋ Add User"])

            with manage_tab:
                st.markdown('<div class="userx-section">ACCOUNT DIRECTORY</div>', unsafe_allow_html=True)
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
                for item in users:
                    item_email = str(item.get("email", "") or "")
                    item_role = str(item.get("role", "user") or "user").lower()
                    item_active = bool(item.get("is_active", True))
                    if search_email and search_email not in item_email.lower():
                        continue
                    if status_filter == "Active" and not item_active:
                        continue
                    if status_filter == "Disabled" and item_active:
                        continue
                    if status_filter == "Admins" and item_role != "admin":
                        continue
                    if status_filter == "Users" and item_role != "user":
                        continue
                    visible_users.append(item)

                st.caption(f"Showing {len(visible_users)} of {total_users} accounts")

                if not visible_users:
                    st.info("No accounts match this search or filter.")
                else:
                    for item in visible_users:
                        uid = item["id"]
                        email = str(item.get("email", "") or "Email unavailable")
                        current_role = str(item.get("role", "user") or "user").lower()
                        current_active = bool(item.get("is_active", True))
                        status_label = "Active" if current_active else "Disabled"
                        role_label = "Admin" if current_role == "admin" else "User"
                        is_current_admin = str(uid) == str(user.id)

                        with st.expander(
                            f"{'🩵' if current_active else '⚪'}  {email}  ·  {role_label}  ·  {status_label}",
                            expanded=False,
                        ):
                            detail_cols = st.columns([1.25, 1])
                            detail_cols[0].markdown("**Email address**")
                            detail_cols[0].write(email)
                            detail_cols[1].markdown("**Current access**")
                            detail_cols[1].write(f"{role_label} · {status_label}")

                            if is_current_admin:
                                st.info("This is your signed-in administrator account. Your own role and access cannot be changed here.")

                            current_login_email = str(email or "").strip().lower()
                            credential_success_key = f"vardaan_credentials_success_{uid}"
                            if st.session_state.get(credential_success_key):
                                st.success(st.session_state.pop(credential_success_key))
                            access_success_key = f"vardaan_access_success_{uid}"
                            if st.session_state.get(access_success_key):
                                st.success(st.session_state.pop(access_success_key))

                            with st.form(f"vardaan_credentials_form_{uid}", clear_on_submit=True):
                                st.markdown("**Change login username and password**")
                                st.info(f"Selected account — current login username: {current_login_email or 'Unavailable'}")
                                st.caption(
                                    "To change only the password, leave the username field empty. "
                                    "To change the username too, enter the new email / User ID."
                                )
                                replacement_email = st.text_input(
                                    "New username (leave empty to keep current username)",
                                    value="",
                                    key=f"vardaan_new_login_email_{uid}",
                                ).strip().lower()
                                replacement_password = st.text_input(
                                    "New password (leave blank to keep current password)",
                                    type="password",
                                    key=f"vardaan_new_login_password_{uid}",
                                )
                                credentials_submitted = st.form_submit_button(
                                    "Update username / password",
                                    use_container_width=True,
                                )

                            if credentials_submitted:
                                if replacement_email and not re.fullmatch(
                                    r"[^\s@]+@[^\s@]+\.[^\s@]+",
                                    replacement_email,
                                ):
                                    st.error("Enter a valid new username email address, or leave it empty to keep the current username.")
                                elif replacement_password and len(replacement_password) < 6:
                                    st.error("New password must be at least 6 characters.")
                                elif not replacement_email and not replacement_password:
                                    st.info("Enter a new password or a new username.")
                                else:
                                    try:
                                        auth_updates = {}
                                        if replacement_email:
                                            auth_updates["email"] = replacement_email
                                            auth_updates["email_confirm"] = True
                                        if replacement_password:
                                            auth_updates["password"] = replacement_password

                                        admin.auth.admin.update_user_by_id(uid, auth_updates)

                                        if replacement_email:
                                            admin.table("profiles").update({
                                                "email": replacement_email,
                                            }).eq("id", uid).execute()

                                        st.session_state[credential_success_key] = (
                                            ("Login username updated" if replacement_email else "")
                                            + (" and " if replacement_email and replacement_password else "")
                                            + ("password changed successfully." if replacement_password else "updated successfully.")
                                        )
                                        st.rerun()
                                    except Exception as credential_error:
                                        st.error(f"Could not update login details: {credential_error}")

                            edit_cols = st.columns(2)
                            selected_role = edit_cols[0].selectbox(
                                "User role",
                                ["user", "admin"],
                                index=0 if current_role == "user" else 1,
                                key=f"vardaan_edit_role_{uid}",
                                disabled=is_current_admin,
                                format_func=lambda value: "User" if value == "user" else "Admin",
                            )
                            selected_active = edit_cols[1].checkbox(
                                "Account active",
                                value=current_active,
                                key=f"vardaan_edit_active_{uid}",
                                disabled=is_current_admin,
                            )

                            action_cols = st.columns([1, 1])
                            if action_cols[0].button(
                                "Save changes",
                                key=f"vardaan_save_user_{uid}",
                                use_container_width=True,
                                disabled=is_current_admin or (
                                    selected_role == current_role and selected_active == current_active
                                ),
                            ):
                                admin.table("profiles").update({
                                    "role": selected_role,
                                    "is_active": selected_active,
                                }).eq("id", uid).execute()
                                st.session_state[access_success_key] = f"Changes saved successfully for {email}."
                                st.rerun()

                            if is_current_admin:
                                st.caption("Your own account is protected from deletion.")
                            else:
                                confirm_delete = st.checkbox(
                                    "I confirm that I want to permanently delete this account",
                                    key=f"vardaan_confirm_delete_{uid}",
                                )
                                if action_cols[1].button(
                                    "Delete user",
                                    key=f"vardaan_delete_user_{uid}",
                                    use_container_width=True,
                                    disabled=not confirm_delete,
                                ):
                                    admin.table("profiles").delete().eq("id", uid).execute()
                                    try:
                                        admin.auth.admin.delete_user(uid)
                                    except Exception as delete_auth_error:
                                        st.warning(
                                            "The profile was deleted, but the authentication account may need "
                                            f"administrator cleanup: {delete_auth_error}"
                                        )
                                    else:
                                        st.success(f"Deleted {email}.")
                                    st.rerun()

            with add_tab:
                st.markdown('<div class="userx-section">CREATE A NEW ACCOUNT</div>', unsafe_allow_html=True)
                st.caption("Create the login and assign its access level. New accounts are active immediately.")
                with st.form("vardaan_add_user_form", clear_on_submit=True):
                    new_email = st.text_input("User email", placeholder="name@example.com")
                    new_password = st.text_input("Temporary password", type="password")
                    new_role = st.selectbox(
                        "Access role",
                        ["user", "admin"],
                        format_func=lambda value: "User" if value == "user" else "Admin",
                    )
                    create_user_submitted = st.form_submit_button(
                        "Create user account",
                        use_container_width=True,
                    )

                if create_user_submitted:
                    clean_email = new_email.strip().lower()
                    if not clean_email or "@" not in clean_email:
                        st.error("Enter a valid email address.")
                    elif len(new_password) < 6:
                        st.error("Password must be at least 6 characters.")
                    else:
                        try:
                            created = admin.auth.admin.create_user({
                                "email": clean_email,
                                "password": new_password,
                                "email_confirm": True,
                            })
                            created_uid = created.user.id
                            admin.table("profiles").insert({
                                "id": created_uid,
                                "email": clean_email,
                                "role": new_role,
                                "is_active": True,
                            }).execute()
                            st.success(f"Account created successfully for {clean_email}.")
                            st.rerun()
                        except Exception as create_error:
                            st.error(f"Could not create the account: {create_error}")

        except Exception as e:
            st.error(f"User management error: {e}")


    # ============================================================
    # NORMAL USER
    # ============================================================

    else:

        st.info(
            "USER ACCESS â€” Read-only"
        )



else:
    # Never show Master Excel for an unknown/stale navigation value.
    st.session_state["main_dashboard_default_index_v2"] = "Index Toppers"
    render_index_toppers_dashboard()


# Matching dashboard shortcuts: same dimensions and states as sidebar navigation.
_bottom_nav_page = st.session_state.get("main_dashboard_default_index_v2", "Index Toppers")
_master_excel_ice_blue_theme = {
    "deep": "#123B5D",
    "primary": "#17658B",
    "accent": "#168FC0",
    "ink": "#173B50",
    "accent_text": "#155E91",
    "tint": "#DDF2FC",
    "canvas": "#EAF7FF",
    "border": "#B9DDED",
    "soft_text": "#557084",
}
_index_toppers_sidebar_theme = {
    # Exact Chocolate Brown palette used by Index Toppers sidebar navigation.
    "deep": "#3B2118",
    "primary": "#8A5638",
    "accent": "#A97858",
    "ink": "#3B2118",
    "accent_text": "#3B2118",
    "tint": "#EAD9CC",
    "canvas": "#F7F0EA",
    "border": "#D6B49A",
    "soft_text": "#4A2B20",
    "left_accent": "#8A5638",
}
_bottom_nav_theme = (
    _master_excel_ice_blue_theme
    if _bottom_nav_page == "Master Excel"
    else ({**_index_toppers_sidebar_theme, "deep":"#365B3B", "primary":"#658B4E", "accent":"#8FAF72", "ink":"#365B3B", "accent_text":"#365B3B", "tint":"#DDEBCF", "canvas":"#F4F8EF", "border":"#C8DDB5", "soft_text":"#4F7045", "left_accent":"#658B4E"} if st.session_state.get("_index_toppers_pistachio_mode") else _index_toppers_sidebar_theme)
    if _bottom_nav_page == "Index Toppers"
    else st.session_state.get("_vardaan_active_theme") or _master_excel_ice_blue_theme
)
_bottom_nav_left_accent = _bottom_nav_theme.get("left_accent", _bottom_nav_theme["accent"])
st.markdown(
    f"""
    <style>
    .vardaan-bottom-nav-label {{
        color:#5B4035 !important;
        font-size:.72rem;font-weight:800;letter-spacing:.12em;
        text-transform:uppercase;margin:.75rem 0 .55rem 2px;
    }}
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav {{ width:100%; }}
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] > div[role="radiogroup"] {{
        display:flex !important;flex-direction:row !important;
        align-items:stretch !important;gap:.45rem !important;width:100% !important;
        padding:0 !important;border:0 !important;border-radius:0 !important;
        background:transparent !important;box-shadow:none !important;
    }}
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label {{
        flex:1 1 0 !important;min-width:0 !important;
        display:flex !important;align-items:center !important;justify-content:center !important;
        min-height:3rem !important;padding:.55rem .8rem !important;margin:0 !important;
        border:1px solid #E9C3AE !important;
        border-radius:11px !important;
        background:linear-gradient(110deg,#FFF8F3 0%,#FBE2D5 100%) !important;
        box-shadow:0 2px 8px rgba(190,120,85,.14) !important;
        transition:all 150ms ease !important;
    }}
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label:hover {{
        border-color:#D99572 !important;
        background:linear-gradient(110deg,#FBE2D5 0%,#F4C7AB 100%) !important;
        transform:translateX(2px) !important;
    }}
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {{
        border:1.5px solid #D99572 !important;
        background:linear-gradient(110deg,{_bottom_nav_theme["tint"]} 0%,#FFFFFF 100%) !important;
        box-shadow:inset 4px 0 0 #D99572,0 3px 10px rgba(190,120,85,.20) !important;
    }}
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label p {{
        color:#5B4035 !important;
        font-weight:750 !important;font-size:.94rem !important;
        text-align:center !important;margin:0 !important;
    }}
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label,
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label * {{
        color:{_bottom_nav_theme["accent_text"]} !important;
    }}

    /* Keep shortcut text on the dashboard theme colour, including Streamlit's selected state. */
    .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label,
    .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label *,
    .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked),
    .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) * {{
        color:{_bottom_nav_theme["accent_text"]} !important;
        -webkit-text-fill-color:{_bottom_nav_theme["accent_text"]} !important;
        opacity:1 !important;
    }}

    @media(max-width:640px) {{
        [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] {{ gap:.35rem !important; }}
        [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label {{
            min-height:3rem !important;padding:.5rem .3rem !important;
        }}
        [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label p {{ font-size:.78rem !important; }}
    }}
    </style>
    """,
    unsafe_allow_html=True,
)



with st.container(key="vardaan-bottom-nav"):
    st.markdown(
        '<div class="vardaan-bottom-nav-label">DASHBOARDS</div>',
        unsafe_allow_html=True,
    )
    st.radio(
        "Dashboard shortcuts",
        dashboard_options,
        format_func=lambda item: {
            "Index Toppers": "🏆  Index Toppers",
            "TR.Star": "⭐  TR.Star",
            "20D HL Signal": "📈  20D HL Signal",
            "Stock of the Day": "📅  Stock of the Day",
            "Master Excel": "📊  Master Excel",
        }[item],
        key="bottom_dashboard_nav_v1",
        on_change=sync_bottom_dashboard_to_main,
        horizontal=True,
        label_visibility="collapsed",
    )


# One application-wide Pistachio theme for every dashboard and shared control.
st.markdown(
    """
    <style>
    :root {
        --pistachio-0:#FBFDF7;
        --pistachio-1:#F4F8EF;
        --pistachio-2:#DDEBCF;
        --pistachio-3:#B7D7A8;
        --pistachio-4:#8FAF72;
        --pistachio-5:#658B4E;
        --pistachio-ink:#365B3B;
        --pistachio-border:#C8DDB5;
    }
    .stApp {
        --brand-flower-color:#658B4E !important;
        --signal-nav-border:#C8DDB5 !important;
        --signal-nav-accent:#658B4E !important;
        --signal-nav-soft:#DDEBCF !important;
        --signal-nav-canvas:#F4F8EF !important;
        --signal-nav-text:#365B3B !important;
        background:linear-gradient(135deg,#FBFDF7 0%,#F4F8EF 55%,#E7F0D9 100%) !important;
        color:#365B3B !important;
    }
    [data-testid="stHeader"], [data-testid="stToolbar"] {
        background:rgba(251,253,247,.96) !important;
    }
    [data-testid="stSidebar"], [data-testid="stSidebar"] > div:first-child {
        background:linear-gradient(180deg,#FBFDF7 0%,#F4F8EF 58%,#E7F0D9 100%) !important;
        border-right:1px solid #C8DDB5 !important;
        color:#365B3B !important;
    }
    [data-testid="stSidebar"] * {
        color:#365B3B !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label,
    [data-testid="stSidebar"] .stButton > button,
    [data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button {
        background:linear-gradient(135deg,#FFFFFF 0%,#DDEBCF 100%) !important;
        border:1px solid #C8DDB5 !important;
        border-radius:10px !important;
        color:#365B3B !important;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked),
    [data-testid="stSidebar"] .stButton > button:hover,
    [data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button:hover {
        background:linear-gradient(110deg,#DDEBCF 0%,#B7D7A8 100%) !important;
        border-color:#658B4E !important;
    }
    .stApp button, .stApp [data-testid="stDownloadButton"] button,
    .stApp [data-testid="stFormSubmitButton"] button {
        background:linear-gradient(135deg,#FFFFFF 0%,#DDEBCF 100%) !important;
        border:1px solid #8FAF72 !important;
        color:#365B3B !important;
    }
    .stApp button:hover, .stApp [data-testid="stDownloadButton"] button:hover,
    .stApp [data-testid="stFormSubmitButton"] button:hover {
        background:linear-gradient(110deg,#DDEBCF 0%,#B7D7A8 100%) !important;
        border-color:#658B4E !important;
        color:#365B3B !important;
    }
    .stApp input, .stApp textarea, .stApp [data-baseweb="select"] > div {
        background:#FFFFFF !important;
        border-color:#C8DDB5 !important;
        color:#365B3B !important;
    }
    .stApp [data-testid="stRadio"] [role="radiogroup"] label,
    .stApp [data-testid="stCheckbox"] label,
    .stApp [data-testid="stWidgetLabel"],
    .stApp [data-testid="stMarkdownContainer"],
    .stApp [data-testid="stCaptionContainer"] {
        color:#365B3B !important;
    }
    .stApp [data-testid="stTabs"] [role="tab"] {
        color:#365B3B !important;
        border-color:#C8DDB5 !important;
    }
    .stApp [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
        background:#DDEBCF !important;
        color:#365B3B !important;
        border-bottom:3px solid #658B4E !important;
    }
    .stApp [data-testid="stExpander"],
    .stApp [data-testid="stMetric"],
    .stApp [data-testid="stDataFrame"],
    .stApp [data-testid="stTable"] {
        background:linear-gradient(145deg,#FFFFFF 0%,#F4F8EF 68%,#DDEBCF 100%) !important;
        border:1px solid #C8DDB5 !important;
        border-radius:12px !important;
        color:#365B3B !important;
    }
    .stApp [data-testid="stDataFrame"] [role="columnheader"],
    .stApp [data-testid="stDataFrame"] [role="gridcell"][aria-colindex] {
        color:#365B3B !important;
        border-color:#C8DDB5 !important;
    }
    .stApp [data-testid="stDataFrame"] [role="columnheader"] {
        background:#B7D7A8 !important;
        font-weight:800 !important;
    }
    .stApp [data-testid="stDataFrame"] [role="gridcell"] {
        background:#F4F8EF !important;
    }
    .stApp table {
        border-collapse:separate !important;
        border-spacing:0 !important;
        background:#FFFFFF !important;
        border:1px solid #C8DDB5 !important;
    }
    .stApp table thead th, .stApp table th {
        background:#B7D7A8 !important;
        color:#365B3B !important;
        border-color:#8FAF72 !important;
        font-weight:800 !important;
    }
    .stApp table tbody td {
        background:#F4F8EF !important;
        color:#365B3B !important;
        border-color:#C8DDB5 !important;
    }
    .stApp table tbody tr:nth-child(even) td {
        background:#FFFFFF !important;
    }
    /* Recolour dashboard cards and HTML table panels that previously had page-specific palettes. */
    .stApp [data-testid="stMarkdownContainer"] div[style*="border-radius"][style*="background"],
    .stApp [data-testid="stMarkdownContainer"] section[style*="border-radius"][style*="background"] {
        background:linear-gradient(135deg,#FFFFFF 0%,#F4F8EF 55%,#DDEBCF 100%) !important;
        border-color:#8FAF72 !important;
        color:#365B3B !important;
    }
    .stApp [data-testid="stMarkdownContainer"] div[style*="border-radius"][style*="background"] *,
    .stApp [data-testid="stMarkdownContainer"] section[style*="border-radius"][style*="background"] * {
        color:#365B3B !important;
    }
    .vardaan-bottom-nav-label, .vardaan-bottom-nav-label, .signal-bottom-nav-label {
        color:#365B3B !important;
    }
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label {
        background:linear-gradient(110deg,#FFFFFF 0%,#DDEBCF 100%) !important;
        border:1px solid #C8DDB5 !important;
        color:#365B3B !important;
    }
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {
        background:linear-gradient(110deg,#DDEBCF 0%,#B7D7A8 100%) !important;
        border:1.5px solid #658B4E !important;
        box-shadow:inset 4px 0 0 #658B4E,0 3px 10px rgba(54,91,59,.14) !important;
    }
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label,
    [data-testid="stMainBlockContainer"] .st-key-vardaan-bottom-nav [data-testid="stRadio"] [role="radiogroup"] label * {
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
    }
    .stApp h1,.stApp h2,.stApp h3,.stApp h4 {
        color:#365B3B !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)



# Final override: signal cards and every custom HTML card use Pistachio only.
st.markdown(
    """
    <style>
    .stApp .index-signal-card,
    .stApp [data-testid="stMarkdownContainer"] div[style*="background"],
    .stApp [data-testid="stMarkdownContainer"] section[style*="background"],
    .stApp [data-testid="stMarkdownContainer"] article[style*="background"],
    .stApp .masterx-hero, .stApp .masterx-status, .stApp .masterx-section,
    .stApp .userx-hero, .stApp .userx-stat-card {
        background:linear-gradient(135deg,#FBFDF7 0%,#F4F8EF 48%,#DDEBCF 100%) !important;
        background-color:#F4F8EF !important;
        background-image:linear-gradient(135deg,#FBFDF7 0%,#F4F8EF 48%,#DDEBCF 100%) !important;
        border-color:#8FAF72 !important;
        color:#365B3B !important;
        box-shadow:0 7px 20px rgba(54,91,59,.10) !important;
    }
    .stApp .index-signal-card *,
    .stApp [data-testid="stMarkdownContainer"] div[style*="background"] *,
    .stApp [data-testid="stMarkdownContainer"] section[style*="background"] *,
    .stApp [data-testid="stMarkdownContainer"] article[style*="background"] *,
    .stApp .masterx-hero *, .stApp .masterx-status *,
    .stApp .masterx-section *, .stApp .userx-hero *,
    .stApp .userx-stat-card * {
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
        text-shadow:none !important;
    }
    .stApp .index-signal-card::before,
    .stApp .index-signal-card::after {
        background:linear-gradient(135deg,#DDEBCF,#B7D7A8) !important;
        border-color:#8FAF72 !important;
        box-shadow:none !important;
    }
    .stApp .masterx-status-dot,
    .stApp .masterx-status-dot.offline {
        background:#8FAF72 !important;
        box-shadow:0 0 0 5px rgba(143,175,114,.16) !important;
    }
    .stApp [data-testid="stMarkdownContainer"] div[style*="background"] hr,
    .stApp [data-testid="stMarkdownContainer"] div[style*="background"] [style*="border"] {
        border-color:#8FAF72 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# Final application-wide button standard: identical Pistachio styling in every dashboard.
st.markdown(
    """
    <style>
    .stApp button,
    .stApp [data-testid="stButton"] > button,
    .stApp [data-testid="stDownloadButton"] > button,
    .stApp [data-testid="stFormSubmitButton"] > button,
    .stApp [data-testid="stFileUploader"] button,
    .stApp [data-testid="stPopover"] button,
    .stApp [data-testid="stLinkButton"] a {
        background:linear-gradient(135deg,#FBFDF7 0%,#DDEBCF 55%,#B7D7A8 100%) !important;
        background-color:#DDEBCF !important;
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
        border:1.5px solid #8FAF72 !important;
        border-radius:10px !important;
        box-shadow:0 3px 9px rgba(54,91,59,.12) !important;
        font-weight:700 !important;
        transition:background .18s ease,border-color .18s ease,box-shadow .18s ease,transform .18s ease !important;
    }
    .stApp button:hover,
    .stApp [data-testid="stButton"] > button:hover,
    .stApp [data-testid="stDownloadButton"] > button:hover,
    .stApp [data-testid="stFormSubmitButton"] > button:hover,
    .stApp [data-testid="stFileUploader"] button:hover,
    .stApp [data-testid="stPopover"] button:hover,
    .stApp [data-testid="stLinkButton"] a:hover {
        background:linear-gradient(135deg,#DDEBCF 0%,#B7D7A8 100%) !important;
        background-color:#B7D7A8 !important;
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
        border-color:#658B4E !important;
        box-shadow:0 5px 13px rgba(54,91,59,.18) !important;
    }
    .stApp button:focus,
    .stApp button:focus-visible,
    .stApp [data-testid="stLinkButton"] a:focus-visible {
        outline:2px solid #658B4E !important;
        outline-offset:2px !important;
        box-shadow:0 0 0 3px rgba(183,215,168,.38) !important;
    }
    .stApp button:active,
    .stApp [data-testid="stLinkButton"] a:active {
        background:#B7D7A8 !important;
        transform:translateY(1px) !important;
    }
    .stApp button:disabled,
    .stApp button[disabled],
    .stApp [data-testid="stLinkButton"] a[aria-disabled="true"] {
        background:#F4F8EF !important;
        color:#8FAF72 !important;
        border-color:#C8DDB5 !important;
        box-shadow:none !important;
        opacity:.72 !important;
    }
    .stApp button *,
    .stApp [data-testid="stLinkButton"] a * {
        color:inherit !important;
        -webkit-text-fill-color:inherit !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# Final application-wide Pistachio styling for dropdowns, menus and their text.
st.markdown(
    """
    <style>
    /* Selectbox and multiselect closed control */
    .stApp [data-testid="stSelectbox"] [data-baseweb="select"] > div,
    .stApp [data-testid="stMultiSelect"] [data-baseweb="select"] > div,
    .stApp [data-testid="stSelectbox"] [role="combobox"],
    .stApp [data-testid="stMultiSelect"] [role="combobox"],
    .stApp [data-baseweb="select"] > div {
        background:#F4F8EF !important;
        background-color:#F4F8EF !important;
        border:1.5px solid #8FAF72 !important;
        color:#365B3B !important;
        box-shadow:none !important;
    }
    .stApp [data-baseweb="select"] *,
    .stApp [data-testid="stSelectbox"] *,
    .stApp [data-testid="stMultiSelect"] * {
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
    }
    .stApp [data-baseweb="select"] input {
        background:transparent !important;
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
        caret-color:#365B3B !important;
    }
    .stApp [data-baseweb="select"] svg {
        fill:#658B4E !important;
        color:#658B4E !important;
    }
    /* Dropdown popover panel and list */
    [data-baseweb="popover"],
    [data-baseweb="popover"] > div,
    [data-baseweb="menu"],
    [role="listbox"],
    ul[role="listbox"] {
        background:#F4F8EF !important;
        background-color:#F4F8EF !important;
        border:1px solid #C8DDB5 !important;
        color:#365B3B !important;
        box-shadow:0 8px 22px rgba(54,91,59,.16) !important;
    }
    [data-baseweb="popover"] *,
    [data-baseweb="menu"] *,
    [role="listbox"] * {
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
    }
    [role="option"],
    [data-baseweb="menu"] li,
    [data-baseweb="menu"] [role="menuitem"] {
        background:#F4F8EF !important;
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
    }
    [role="option"]:hover,
    [role="option"][aria-selected="true"],
    [data-baseweb="menu"] li:hover,
    [data-baseweb="menu"] [role="menuitem"]:hover {
        background:#DDEBCF !important;
        background-color:#DDEBCF !important;
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
    }
    [role="option"][aria-selected="true"] {
        box-shadow:inset 3px 0 0 #658B4E !important;
    }
    /* Multiselect selected-value chips */
    .stApp [data-testid="stMultiSelect"] [data-baseweb="tag"] {
        background:#DDEBCF !important;
        border:1px solid #8FAF72 !important;
        color:#365B3B !important;
    }
    .stApp [data-testid="stMultiSelect"] [data-baseweb="tag"] *,
    .stApp [data-testid="stMultiSelect"] [data-baseweb="tag"] svg {
        color:#365B3B !important;
        fill:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
    }
    /* Text inputs, text areas and number inputs */
    .stApp input:not([type="checkbox"]):not([type="radio"]),
    .stApp textarea,
    .stApp [data-baseweb="input"] > div,
    .stApp [data-baseweb="textarea"] > div,
    .stApp [data-testid="stNumberInput"] [data-baseweb="input"] > div {
        background:#F4F8EF !important;
        background-color:#F4F8EF !important;
        border-color:#8FAF72 !important;
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
        caret-color:#365B3B !important;
    }
    .stApp input::placeholder,
    .stApp textarea::placeholder {
        color:#658B4E !important;
        -webkit-text-fill-color:#658B4E !important;
        opacity:.85 !important;
    }
    /* Native select menus where the browser exposes these styles */
    .stApp select,
    .stApp option {
        background:#F4F8EF !important;
        color:#365B3B !important;
    }
    .stApp select:focus,
    .stApp [data-baseweb="select"] > div:focus-within {
        border-color:#658B4E !important;
        box-shadow:0 0 0 2px rgba(183,215,168,.35) !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# MORE DASHBOARD expander: force the same Pistachio background, borders and text.
st.markdown(
    """
    <style>
    .stApp [data-testid="stExpander"],
    .stApp [data-testid="stExpander"] > details,
    .stApp [data-testid="stExpander"] details {
        background:linear-gradient(135deg,#FBFDF7 0%,#F4F8EF 58%,#DDEBCF 100%) !important;
        background-color:#F4F8EF !important;
        border:1.5px solid #8FAF72 !important;
        border-left:5px solid #8FAF72 !important;
        border-radius:14px !important;
        color:#365B3B !important;
        box-shadow:0 5px 16px rgba(54,91,59,.10) !important;
    }
    .stApp [data-testid="stExpander"] summary,
    .stApp [data-testid="stExpander"] summary:hover,
    .stApp [data-testid="stExpander"] summary:focus {
        background:linear-gradient(110deg,#DDEBCF 0%,#F4F8EF 100%) !important;
        color:#365B3B !important;
        border-radius:11px !important;
    }
    .stApp [data-testid="stExpander"] summary *,
    .stApp [data-testid="stExpander"] summary svg,
    .stApp [data-testid="stExpander"] label,
    .stApp [data-testid="stExpander"] p,
    .stApp [data-testid="stExpander"] span,
    .stApp [data-testid="stExpander"] div {
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
    }
    .stApp [data-testid="stExpander"] [data-testid="stExpanderDetails"],
    .stApp [data-testid="stExpander"] [data-testid="stVerticalBlock"],
    .stApp [data-testid="stExpander"] [data-testid="stHorizontalBlock"] {
        background:transparent !important;
        color:#365B3B !important;
    }
    .stApp [data-testid="stExpander"] button {
        background:linear-gradient(135deg,#FBFDF7 0%,#DDEBCF 55%,#B7D7A8 100%) !important;
        color:#365B3B !important;
        border-color:#8FAF72 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# Shared sidebar copied from the Stock of the Day navigation style.
# This final rule set keeps the same sidebar appearance on every dashboard.
st.markdown(
    """
    <style>
    /* Sidebar shell and background */
    .stApp [data-testid="stSidebar"],
    .stApp [data-testid="stSidebar"] > div:first-child {
        background:linear-gradient(180deg,#FBFDF7 0%,#F4F8EF 54%,#E7F0D9 100%) !important;
        border-right:1.5px solid #C8DDB5 !important;
        box-shadow:inset -7px 0 20px rgba(54,91,59,.07) !important;
    }
    .stApp [data-testid="stSidebar"] [data-testid="stSidebarContent"] {
        background:transparent !important;
    }
    /* Brand header, account panel and sidebar copy */
    .stApp [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
    .stApp [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] *,
    .stApp [data-testid="stSidebar"] [data-testid="stWidgetLabel"],
    .stApp [data-testid="stSidebar"] [data-testid="stCaptionContainer"],
    .stApp [data-testid="stSidebar"] label,
    .stApp [data-testid="stSidebar"] p,
    .stApp [data-testid="stSidebar"] span {
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
    }
    .stApp [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h1,
    .stApp [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h2,
    .stApp [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h3 {
        color:#365B3B !important;
        border:0 !important;
        letter-spacing:-.02em !important;
    }
    .stApp [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] div[style*="border-bottom"],
    .stApp [data-testid="stSidebar"] hr {
        border-color:#C8DDB5 !important;
        background-color:#C8DDB5 !important;
    }
    .stApp [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] div[style*="border:1px solid"],
    .stApp [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] div[style*="border: 1px solid"] {
        background:linear-gradient(135deg,#FFFFFF 0%,#F4F8EF 100%) !important;
        border-color:#C8DDB5 !important;
        border-radius:12px !important;
        color:#365B3B !important;
    }
    /* Navigation heading and radio-menu rows */
    .stApp [data-testid="stSidebar"] [data-testid="stRadio"] > label {
        color:#658B4E !important;
        font-size:.72rem !important;
        font-weight:800 !important;
        letter-spacing:.10em !important;
        text-transform:uppercase !important;
    }
    .stApp [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] {
        gap:.45rem !important;
    }
    .stApp [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label {
        display:flex !important;
        align-items:center !important;
        min-height:2.85rem !important;
        padding:.55rem .8rem !important;
        margin:0 !important;
        border:1px solid #C8DDB5 !important;
        border-radius:12px !important;
        background:linear-gradient(135deg,#FFFFFF 0%,#F4F8EF 100%) !important;
        box-shadow:0 2px 7px rgba(54,91,59,.06) !important;
        transition:all 150ms ease !important;
    }
    .stApp [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:hover {
        border-color:#8FAF72 !important;
        background:linear-gradient(110deg,#F4F8EF 0%,#DDEBCF 100%) !important;
        transform:translateX(2px) !important;
    }
    .stApp [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label:has(input:checked) {
        border:1.5px solid #658B4E !important;
        background:linear-gradient(110deg,#DDEBCF 0%,#F4F8EF 100%) !important;
        box-shadow:inset 4px 0 0 #658B4E,0 3px 10px rgba(54,91,59,.12) !important;
    }
    .stApp [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label p,
    .stApp [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] label span {
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
        font-size:.94rem !important;
        font-weight:700 !important;
    }
    /* Sidebar buttons use the exact common Pistachio button treatment */
    .stApp [data-testid="stSidebar"] .stButton > button,
    .stApp [data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button,
    .stApp [data-testid="stSidebar"] [data-testid="stDownloadButton"] button {
        min-height:2.7rem !important;
        border:1.5px solid #8FAF72 !important;
        border-radius:10px !important;
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
        background:linear-gradient(135deg,#FBFDF7 0%,#DDEBCF 55%,#B7D7A8 100%) !important;
        box-shadow:0 3px 9px rgba(54,91,59,.10) !important;
        font-weight:750 !important;
    }
    .stApp [data-testid="stSidebar"] .stButton > button:hover,
    .stApp [data-testid="stSidebar"] [data-testid="stFormSubmitButton"] button:hover,
    .stApp [data-testid="stSidebar"] [data-testid="stDownloadButton"] button:hover {
        border-color:#658B4E !important;
        background:linear-gradient(110deg,#DDEBCF 0%,#B7D7A8 100%) !important;
        color:#365B3B !important;
    }
    /* Sidebar dropdowns, inputs and text */
    .stApp [data-testid="stSidebar"] input:not([type="radio"]):not([type="checkbox"]),
    .stApp [data-testid="stSidebar"] textarea,
    .stApp [data-testid="stSidebar"] [data-baseweb="select"] > div {
        background:#F4F8EF !important;
        border:1px solid #8FAF72 !important;
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
    }
    .stApp [data-testid="stSidebar"] input::placeholder,
    .stApp [data-testid="stSidebar"] textarea::placeholder {
        color:#658B4E !important;
        -webkit-text-fill-color:#658B4E !important;
    }
    .stApp [data-testid="stSidebar"] [data-baseweb="select"] * {
        color:#365B3B !important;
        -webkit-text-fill-color:#365B3B !important;
    }
    /* Keep all sidebar divider and icon details within Pistachio palette */
    .stApp [data-testid="stSidebar"] svg {
        color:#658B4E !important;
        fill:currentColor !important;
    }
    /* Moving white shimmer travels around each stock's thin alphabet-coloured card border. */
    @property --trstar-border-angle {
        syntax: "<angle>";
        inherits: false;
        initial-value: 0deg;
    }
    @keyframes trstarBorderShimmer {
        to { --trstar-border-angle: 360deg; }
    }
    .stApp [data-testid="stMarkdownContainer"] .index-topper-card[style*="--trstar-base"] {
        position:relative !important;
        border:1px solid var(--trstar-base) !important;
        border-color:var(--trstar-base) !important;
        outline:0 !important;
        box-shadow:0 8px 22px rgba(0,0,0,.10) !important;
        animation:none !important;
    }
    .stApp [data-testid="stMarkdownContainer"] .index-topper-card[style*="--trstar-base"]::after {
        content:"";
        position:absolute;
        inset:-1px;
        padding:1px;
        border-radius:inherit;
        pointer-events:none;
        background:conic-gradient(from var(--trstar-border-angle), var(--trstar-base) 0deg 292deg, #FFFFFF 322deg, var(--trstar-base) 350deg 360deg);
        -webkit-mask:linear-gradient(#fff 0 0) content-box,linear-gradient(#fff 0 0);
        -webkit-mask-composite:xor;
        mask:linear-gradient(#fff 0 0) content-box,linear-gradient(#fff 0 0);
        mask-composite:exclude;
        animation:trstarBorderShimmer 3.8s linear infinite;
    }
    @media (prefers-reduced-motion: reduce) {
        .stApp [data-testid="stMarkdownContainer"] .index-topper-card[style*="--trstar-base"]::after {
            animation:none !important;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# Final scoped override: Bottom 5 Losers dropdowns stay pink after global expander styling.
st.markdown(
    """
    <style>
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"],
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] > details,
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] details {
        background:linear-gradient(135deg,#FFF7FA 0%,#FCE4EC 55%,#F8D5E2 100%) !important;
        background-color:#FCE4EC !important;
        border:1.5px solid #E8A9BE !important;
        border-left:5px solid #D982A5 !important;
        border-radius:14px !important;
        color:#873653 !important;
        box-shadow:0 5px 16px rgba(173,75,113,.12) !important;
    }
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] summary,
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] summary:hover,
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] summary:focus {
        background:linear-gradient(110deg,#F8D5E2 0%,#FCE4EC 100%) !important;
        color:#873653 !important;
        border-radius:11px !important;
    }
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] summary *,
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] summary svg,
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] label,
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] p,
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] span,
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] div {
        color:#873653 !important;
        -webkit-text-fill-color:#873653 !important;
    }
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] [data-testid="stExpanderDetails"],
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] [data-testid="stVerticalBlock"],
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] [data-testid="stHorizontalBlock"] {
        background:#FFF7FA !important;
        color:#873653 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# Final scoped override: Bottom 5 Losers dropdown headings use a soft-pink glossy gradient.
st.markdown(
    """
    <style>
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] summary,
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] summary:hover,
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] summary:focus {
        background:linear-gradient(180deg,#F8D5E2 0%,#FCE4EC 48%,#FFF7FA 100%) !important;
        background-color:#F8D5E2 !important;
        border:1px solid #E8A9BE !important;
        border-radius:11px !important;
        box-shadow:inset 0 1px 0 rgba(255,255,255,.9),0 2px 6px rgba(173,75,113,.10) !important;
        color:#873653 !important;
        font-weight:900 !important;
    }
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] summary *,
    .stApp .st-key-bottom-losers-pink [data-testid="stExpander"] summary svg {
        color:#873653 !important;
        fill:#873653 !important;
        -webkit-text-fill-color:#873653 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Final override: remove only the flower displayed above page headings.
# Keep the toolbar Refresh flower and all signal-card flowers unchanged.
st.markdown(
    """
    <style>
    .stApp [data-testid="stMainBlockContainer"]     </style>
    """,
    unsafe_allow_html=True,
)
