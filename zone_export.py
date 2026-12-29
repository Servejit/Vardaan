from datetime import datetime
from zoneinfo import ZoneInfo
from io import BytesIO
import base64
import pandas as pd
import streamlit as st
import yfinance as yf
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

IST = ZoneInfo("Asia/Kolkata")

@st.cache_data(ttl=900, show_spinner=False)
def fetch_export_extreme_table(symbols, mode):
    symbols = list(symbols)
    tickers = [f"{s}.NS" for s in symbols]
    daily = yf.download(tickers=tickers, period="4mo", interval="1d", group_by="ticker",
                        auto_adjust=False, actions=False, threads=True, progress=False)
    if daily is None or daily.empty:
        return pd.DataFrame(), []
    today = datetime.now(IST).date()
    daily = daily[[pd.Timestamp(v).date() < today for v in daily.index]]
    if daily.empty:
        return pd.DataFrame(), []
    dates = list(daily.index[-20:])
    labels = [pd.Timestamp(v).strftime("%d %b") for v in dates]
    out = pd.DataFrame(index=symbols, columns=labels + ["Previous Close"], dtype="float64")
    field = "Low" if mode == "low" else "High"
    for symbol in symbols:
        ticker = f"{symbol}.NS"
        try:
            if isinstance(daily.columns, pd.MultiIndex):
                if ticker in daily.columns.get_level_values(0):
                    stock = daily[ticker]
                elif ticker in daily.columns.get_level_values(-1):
                    stock = daily.xs(ticker, axis=1, level=-1)
                else:
                    continue
            else:
                stock = daily
            if field not in stock.columns:
                continue
            series = pd.to_numeric(stock[field], errors="coerce").dropna()
            series.index = pd.to_datetime(series.index)
            out.loc[symbol, labels] = series.reindex(pd.to_datetime(dates)).to_numpy()
            closes = pd.to_numeric(stock["Close"], errors="coerce").dropna()
            if not closes.empty:
                out.loc[symbol, "Previous Close"] = float(closes.iloc[-1])
        except Exception:
            pass
    today_prices = pd.DataFrame(index=symbols, columns=["Live Price", "Open", "High", "Low"], dtype="float64")
    try:
        intra = yf.download(tickers=tickers, period="1d", interval="5m", group_by="ticker",
                            auto_adjust=False, actions=False, threads=True, progress=False)
        if intra is not None and not intra.empty:
            idx = pd.to_datetime(intra.index)
            day = idx.tz_convert(IST).date if idx.tz is not None else idx.date
            intra = intra.loc[[v == today for v in day]]
            for symbol in symbols:
                ticker = f"{symbol}.NS"
                try:
                    if isinstance(intra.columns, pd.MultiIndex):
                        if ticker in intra.columns.get_level_values(0):
                            bars = intra[ticker].copy()
                        elif ticker in intra.columns.get_level_values(-1):
                            bars = intra.xs(ticker, axis=1, level=-1).copy()
                        else:
                            continue
                    else:
                        if len(symbols) != 1:
                            continue
                        bars = intra.copy()
                    for c in ["Open", "High", "Low", "Close"]:
                        if c in bars:
                            bars[c] = pd.to_numeric(bars[c], errors="coerce")
                    bars = bars.dropna(subset=["Close"])
                    if not bars.empty:
                        today_prices.loc[symbol] = [
                            bars["Close"].iloc[-1],
                            bars["Open"].dropna().iloc[0] if bars["Open"].notna().any() else None,
                            bars["High"].max(), bars["Low"].min()
                        ]
                except Exception:
                    pass
    except Exception:
        pass
    out = out.rename_axis("Symbol").reset_index()
    today_prices = today_prices.rename_axis("Symbol").reset_index()
    out = out.merge(today_prices, on="Symbol", how="left")
    prefix = "Green" if mode == "low" else "Red"
    rows = []
    for _, row in out.iterrows():
        vals = pd.to_numeric(row[labels], errors="coerce").dropna().tolist()
        vals = sorted(vals, reverse=(mode == "high"))[:5]
        rows.append(vals + [None] * (5-len(vals)))
    ranked = pd.DataFrame(rows, columns=[f"{prefix}.{i}" for i in range(1, 6)])
    return pd.concat([out[["Symbol","Live Price","Open","High","Low"]], ranked,
                      out[labels], out[["Previous Close"]]], axis=1), labels

def _make_frame(base, symbols, zone, selected, combined):
    df = base[base.Symbol.isin(symbols)].copy()
    if df.empty:
        return df
    live = pd.to_numeric(df["Live Price"], errors="coerce")
    prev = pd.to_numeric(df["Previous Close"], errors="coerce")
    hi = pd.to_numeric(df["High"], errors="coerce")
    lo = pd.to_numeric(df["Low"], errors="coerce")
    df["% Chg"] = (live-prev)/prev.where(prev != 0)*100
    df["H2L%"] = (live-hi)/hi.where(hi != 0)*100
    df["L2H%"] = (live-lo)/lo.where(lo != 0)*100
    ref = pd.to_numeric(df[selected], errors="coerce")
    dist = (live-ref)/ref.where(ref != 0)*100
    df["Near Distance"] = dist.map(lambda v: "" if pd.isna(v) else
        (f"{v:.2f}% above" if v > 0 else (f"{abs(v):.2f}% below" if v < 0 else "0.00%")))
    if zone == "GREEN":
        ranks = df["% Chg"].rank(method="min", ascending=False)
        df["Top Positions"] = [f"T{int(r)} ({v:.2f}%)" if pd.notna(v) and pd.notna(r) and r <= 5 else "-"
                               for v,r in zip(df["% Chg"], ranks)]
        avg = df[["% Chg","L2H%","H2L%"]].mean()
        ix = (df["% Chg"] < avg["% Chg"]) & (df["L2H%"] > avg["L2H%"]) & (df["H2L%"] > avg["H2L%"])
        allq = (df["% Chg"] < combined["% Chg"]) & (df["L2H%"] > combined["L2H%"]) & (df["H2L%"] > combined["H2L%"])
        df["__colour"] = ""
        df.loc[ix,"__colour"] = "index-green"
        df.loc[allq,"__colour"] = "combined-blue"
        lead = ["Symbol","L2H%","H2L%","% Chg","Top Positions","Near Distance"]
    else:
        ranks = df["% Chg"].rank(method="min", ascending=True)
        df["Bottom Positions"] = [f"B{int(r)} ({v:.2f}%)" if pd.notna(v) and pd.notna(r) and r <= 5 else "-"
                                  for v,r in zip(df["% Chg"], ranks)]
        avg = df[["% Chg","H2L%","L2H%"]].mean()
        ix = (df["% Chg"] > avg["% Chg"]) & (df["H2L%"] < avg["H2L%"]) & (df["L2H%"] < avg["L2H%"])
        allq = (df["% Chg"] > combined["% Chg"]) & (df["H2L%"] < combined["H2L%"]) & (df["L2H%"] < combined["L2H%"])
        df["__colour"] = ""
        df.loc[ix,"__colour"] = "index-red"
        df.loc[allq,"__colour"] = "combined-orange"
        lead = ["Symbol","H2L%","L2H%","% Chg","Bottom Positions","Near Distance"]
    df = df.drop(columns=["Previous Close"], errors="ignore")
    return df[lead + [c for c in df.columns if c not in lead]]

def create_zone_workbook(low, low_dates, high, high_dates, stocks, order,
                         green_distance="Green.1", red_distance="Red.1"):
    symbols = list(dict.fromkeys(s for n in order for s in stocks[n]))
    def calc(base):
        x = base[base.Symbol.isin(symbols)]
        live = pd.to_numeric(x["Live Price"], errors="coerce")
        prev = pd.to_numeric(x["Previous Close"], errors="coerce")
        hi = pd.to_numeric(x["High"], errors="coerce")
        lo = pd.to_numeric(x["Low"], errors="coerce")
        return pd.DataFrame({"% Chg":(live-prev)/prev.where(prev!=0)*100,
                             "H2L%":(live-hi)/hi.where(hi!=0)*100,
                             "L2H%":(live-lo)/lo.where(lo!=0)*100}).mean()
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for zone, base, dates, selected, combined in [
            ("GREEN",low,low_dates,green_distance,calc(low)),
            ("RED",high,high_dates,red_distance,calc(high))]:
            for name in order:
                frame = _make_frame(base, stocks[name], zone, selected, combined)
                if frame.empty:
                    continue
                flags = frame["__colour"].tolist()
                visible = frame.drop(columns=["__colour"])
                sheet = f"{zone} {name.replace('NIFTY ','')}"[:31]
                visible.to_excel(writer, sheet_name=sheet, index=False)
                ws = writer.sheets[sheet]
                ws.freeze_panes = "B2"
                ws.auto_filter.ref = ws.dimensions
                for cell in ws[1]:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor=("263746" if zone=="GREEN" else "7F1D2D"))
                    cell.alignment = Alignment(horizontal="center")
                for row, flag in enumerate(flags, 2):
                    colour = {"index-green":"16803C","combined-blue":"2563EB",
                              "index-red":"DC2626","combined-orange":"F97316"}.get(flag)
                    if colour:
                        ws.cell(row,1).font = Font(bold=True, color=colour)
                for col, title in enumerate(visible.columns, 1):
                    if (zone=="GREEN" and str(title).startswith("Green.")) or (zone=="RED" and str(title).startswith("Red.")):
                        for row in range(2,ws.max_row+1):
                            ws.cell(row,col).font = Font(bold=True, color=("16803C" if zone=="GREEN" else "DC2626"))
                    letter = get_column_letter(col)
                    width = max(len(str(title))+3, max((len(str(ws.cell(r,col).value or "")) for r in range(2,min(ws.max_row,80)+1)), default=8)+2)
                    ws.column_dimensions[letter].width = min(width,24)
    output.seek(0)
    return output.getvalue()

def install_zone_long_press(workbook_bytes, heading):
    payload = base64.b64encode(workbook_bytes).decode("ascii")
    html = f"""
    <script>
    (() => {{
      const heading = "{heading}";
      const payload = "{payload}";
      const attach = () => {{
        let doc; try {{ doc = window.parent.document; }} catch(e) {{ return; }}
        const link = Array.from(doc.querySelectorAll('[data-testid="stPageLink"] a'))
          .find(a => (a.innerText || "").toUpperCase().includes(heading));
        if (!link || link.dataset.zoneLongPress === "1") return;
        link.dataset.zoneLongPress = "1";
        let timer = null, longDone = false, sx = 0, sy = 0;
        link.addEventListener("pointerdown", e => {{
          if (e.pointerType === "mouse" && e.button !== 0) return;
          longDone = false; sx=e.clientX; sy=e.clientY;
          timer = setTimeout(() => {{
            longDone = true;
            const raw = atob(payload), bytes = new Uint8Array(raw.length);
            for (let i=0;i<raw.length;i++) bytes[i]=raw.charCodeAt(i);
            const blob = new Blob([bytes], {{type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}});
            const url = URL.createObjectURL(blob), a = doc.createElement("a");
            a.href=url; a.download="GREEN_RED_ZONE_ALL_6_TABLES.xlsx";
            doc.body.appendChild(a); a.click(); a.remove();
            setTimeout(()=>URL.revokeObjectURL(url),30000);
          }}, 700);
        }}, true);
        const cancel = e => {{
          if (timer !== null) {{ clearTimeout(timer); timer=null; }}
          if (e && (Math.abs(e.clientX-sx)>12 || Math.abs(e.clientY-sy)>12)) longDone=false;
        }};
        link.addEventListener("pointerup",cancel,true);
        link.addEventListener("pointercancel",cancel,true);
        link.addEventListener("pointerleave",cancel,true);
        link.addEventListener("contextmenu",e => {{ if (longDone) {{ e.preventDefault(); e.stopPropagation(); }} }},true);
        link.addEventListener("click",e => {{
          if (longDone) {{ e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation(); longDone=false; }}
        }},true);
        link.title="Tap to switch dashboard · Long press to download all six tables";
      }};
      attach();
      try {{ new MutationObserver(attach).observe(window.parent.document.body,{{childList:true,subtree:true}}); }} catch(e) {{}}
      setTimeout(attach,500); setTimeout(attach,1500);
    }})();
    </script>
    """
    st.components.v1.html(html, height=1, scrolling=False)
