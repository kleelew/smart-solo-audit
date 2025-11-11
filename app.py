import io
import pandas as pd
import numpy as np
from dateutil import parser
import streamlit as st
import re
from statistics import median
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.lib import colors
import streamlit as st
import streamlit.components.v1 as components
from datetime import timedelta, date
import requests
from reportlab.lib.utils import ImageReader

# ---------- Helpers for downloads ----------
def to_csv_bytes(df):
    if df is None or getattr(df, "empty", False):
        return b""
    return df.to_csv(index=False).encode("utf-8")

def df_to_table_data(df, max_rows=20):
    if df is None or getattr(df, "empty", False):
        return [["(no rows)"]]
    df = df.copy().reset_index(drop=True)
    if len(df) > max_rows:
        df = df.head(max_rows)
    # Convert to list-of-lists with header row
    return [list(df.columns)] + df.astype(str).values.tolist()

def build_pdf_bytes(trans_df, recurring_df, price_inc_df, dupes_df,
                    brand_name="Project: Improve Me · Smart Solo Money",
                    logo_url="https://projectimproveme.com/wp-content/uploads/2025/08/Smart-Solo-Money-1-e1755393380895.png"):
    """
    Builds a branded, multi-section PDF with wrapped cells, alternating rows,
    and friendly 'no issues' messages.
    """
    # ---------- styling helpers ----------
    BRAND = colors.HexColor("#0f4c5c")      # deep teal
    ACCENT_BG = colors.HexColor("#f3fbf9")  # soft mint band
    BORDER = colors.HexColor("#e2efe9")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=LETTER,
        leftMargin=0.6*inch, rightMargin=0.6*inch,
        topMargin=1.5*inch, bottomMargin=0.8*inch,
        title="Subscription & Expense Audit — Summary Report"
    )
    styles = getSampleStyleSheet()
    styles["Normal"].fontSize = 9
    styles["Normal"].leading = 12
    styles["BodyText"].fontSize = 9
    styles["Title"].fontSize = 16

    # Header / footer
    def _fetch_logo(url):
        try:
            r = requests.get(url, timeout=5)
            r.raise_for_status()
            return ImageReader(io.BytesIO(r.content))
        except Exception:
            return None

    _logo = _fetch_logo(logo_url) if logo_url else None

    def on_page(canvas, _doc):
        # Header band
        canvas.saveState()
        canvas.setFillColor(ACCENT_BG)
        canvas.rect(_doc.leftMargin-10, _doc.height + _doc.topMargin - 18, 
                    _doc.width + 20, 22, stroke=0, fill=1)
        # Brand text
        canvas.setFillColor(BRAND)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(_doc.leftMargin, _doc.height + _doc.topMargin - 4, 
                          "Subscription & Expense Audit — Summary Report")
        # Optional logo (right side)
        if _logo:
            lw, lh = 90, 24
            x = _doc.leftMargin + _doc.width - lw
            y = _doc.height + _doc.topMargin - 20
            canvas.drawImage(_logo, x, y, lw, lh, preserveAspectRatio=True, mask="auto")

        # Footer
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.grey)
        canvas.drawString(_doc.leftMargin, 16, brand_name)
        canvas.drawRightString(_doc.leftMargin + _doc.width, 16, f"Page {_doc.page}")
        canvas.restoreState()

    # ---------- table helpers ----------
    def _para(text, style=styles["Normal"]):
        # Safe Paragraph for table cells (wrap long strings)
        return Paragraph(str(text).replace("&", "&amp;"), style)

    def _dataframe_to_table(df, col_widths=None, wrap_cols=None):
        if df is None or getattr(df, "empty", False):
            return None

        wrap_cols = wrap_cols or []
        data = [[_para(f"<b>{h}</b>") for h in df.columns]]

        for _, row in df.iterrows():
            r = []
            for c in df.columns:
                val = row[c]
                if c in wrap_cols:
                    r.append(_para(val))
                else:
                    r.append(str(val))
            data.append(r)

        tbl = Table(data, colWidths=col_widths, repeatRows=1)
        tbl.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), ACCENT_BG),
            ("TEXTCOLOR", (0,0), (-1,0), BRAND),
            ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
            ("FONTSIZE", (0,0), (-1,0), 9),
            ("GRID", (0,0), (-1,-1), 0.25, colors.black),
            ("ALIGN", (0,0), (-1,-1), "LEFT"),
            ("VALIGN", (0,0), (-1,-1), "TOP"),
            ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.whitesmoke, colors.white]),
        ]))
        return tbl

    # ---------- story build ----------
    story = []

    # Cover block / quick metrics band
    story.append(Spacer(1, 6))
    story.append(Paragraph("Smart Solo Money — Subscription & Expense Audit", styles["Title"]))
    #story.append(Paragraph("Private. Simple. Built for real life.", styles["Normal"]))
    story.append(Spacer(1, 6))

    # Metrics from transactions
    try:
        if trans_df is not None and not trans_df.empty:
            earliest = str(trans_df["date"].dropna().min()) if "date" in trans_df else "—"
            latest   = str(trans_df["date"].dropna().max()) if "date" in trans_df else "—"
            debits   = int((trans_df["amount"] < 0).sum()) if "amount" in trans_df else 0
            rows     = len(trans_df)
        else:
            earliest = latest = "—"
            debits = rows = 0
    except Exception:
        earliest = latest = "—"; debits = rows = 0

    metrics = [
        ["Rows scanned", f"{rows:,}"],
        ["Date range", f"{earliest} → {latest}"],
        ["Payments (money out)", f"{debits:,}"],
    ]
    m = Table(metrics, colWidths=[2.2*inch, 4.1*inch])
    m.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,-1), colors.whitesmoke),
        ("LINEBELOW", (0,0), (-1,-1), 0.25, BORDER),
        ("LEFTPADDING", (0,0), (-1,-1), 6),
        ("RIGHTPADDING", (0,0), (-1,-1), 6),
        ("FONTSIZE", (0,0), (-1,-1), 9),
    ]))
    story.append(m)
    story.append(Spacer(1, 10))

    # --- Sections ----
    def add_section(title, df, empty_message, widths, wrap_cols=None):
        story.append(Paragraph(title, styles["Heading2"]))
        if df is None or df.empty:
            story.append(Paragraph(f"• {empty_message}", styles["Normal"]))
            story.append(Spacer(1, 10))
            return
        # Ensure strings for display + minor formatting
        df_disp = df.copy()
        if "amount" in df_disp.columns:
            df_disp["amount"] = pd.to_numeric(df_disp["amount"], errors="coerce").round(2)
        if "last_amount" in df_disp.columns:
            df_disp["last_amount"] = pd.to_numeric(df_disp["last_amount"], errors="coerce").round(2)
        if "typical_amount" in df_disp.columns:
            df_disp["typical_amount"] = pd.to_numeric(df_disp["typical_amount"], errors="coerce").round(2)

        tbl = _dataframe_to_table(df_disp, col_widths=widths, wrap_cols=wrap_cols)
        if tbl:
            story.append(tbl)
        story.append(Spacer(1, 12))

    # Recurring
    add_section(
        "Regular payments or subscriptions",
        recurring_df,
        "No repeating monthly or annual payments were found in your selected time window.",
        widths=[1.6*inch, 1.0*inch, 0.8*inch, 1.0*inch, 1.0*inch, 2.0*inch],
        wrap_cols=["merchant", "last_3_dates"]
    )

    # Price increases
    add_section(
        "Possible price increases",
        price_inc_df,
        "No clear price increases were found in your selected time window.",
        widths=[2.0*inch, 1.0*inch, 1.0*inch, 1.0*inch, 1.3*inch],
        wrap_cols=["merchant"]
    )

    # Duplicates
    add_section(
        "Possible repeated charges",
        dupes_df.rename(columns={"examples": "charge_descriptions"}) if dupes_df is not None else dupes_df,
        "No repeated or duplicate charges were found in your selected time window.",
        widths=[1.5*inch, 1.5*inch, 0.8*inch, 0.6*inch, 1.1*inch, 2.1*inch],
        wrap_cols=["merchant", "charge_descriptions", "date_window", "notes"]
    )

    # Quick Wins
    story.append(Paragraph("Quick Wins", styles["Heading2"]))
    bullets = []
    if recurring_df is not None and not recurring_df.empty:
        bullets.append("Review regular payments and cancel any you no longer use.")
    if price_inc_df is not None and not price_inc_df.empty:
        bullets.append("Contact merchants with price increases to request a downgrade or discount.")
    if dupes_df is not None and not dupes_df.empty:
        bullets.append("Dispute repeated/duplicate charges with your bank and monitor for refunds.")
    if not bullets:
        bullets = ["No immediate issues detected."]
    for b in bullets:
        story.append(Paragraph(f"• {b}", styles["Normal"]))

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    pdf_bytes = buf.getvalue()
    buf.close()
    return pdf_bytes



# Example table style
table_style = [
    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f4c5c")),
    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
    ("FONTSIZE", (0, 0), (-1, 0), 10),
    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
]
# ---------- Merchant cleaning ----------
NOISE_WORDS = {"inc", "llc", "co", "company", "corp", "ltd", "subscription", "member", "membership", "services", "service", "online"}
def clean_merchant(text: str) -> str:
    t = str(text).lower()
    t = t.replace(".com", " ")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    parts = [p for p in t.split() if p not in NOISE_WORDS and not p.isdigit()]
    return " ".join(parts)[:40] or "unknown"

# ---------- Streamlit App ----------

st.set_page_config(
    page_title="Subscription & Expense Audit Tool from Smart Solo Money™",
    layout="centered"
)

st.markdown("""
<style>
.block-container { max-width: 980px; padding-top: 1rem; }

/* Brand title */
h1 {
    font-size: 34px !important;
    font-weight: 700 !important;
    color: #0f4c5c !important;
    margin-bottom: 0.25em !important;
}

/* Section headers */
h2 {
    font-size: 24px !important;
    font-weight: 600 !important;
    color: #008080 !important;
}
h3 {
    font-size: 22px !important;
    font-weight: 600 !important;
    color: #173f4f !important;
}

/* Paragraph text */
p, li {
    font-size: 18px !important;
    line-height: 1.6em !important;
    color: #222 !important;
}

/* Captions */
small, .stCaption {
    font-size: 13px !important;
    color: #4a4a4a !important;
}

/* Softer table header */
.dataframe th {
    background-color: #e6f2ef !important;
    color: #0f4c5c !important;
}

/* Hero band */
.hero {
  background:#f3fbf9;
  border:1px solid #e2efe9;
  border-radius:16px;
  padding:18px 22px;
  margin:4px 0 16px 0;
}
.hero-grid {
  display:flex;
  align-items:center;
  gap:20px;
}
.hero-text { flex: 1; }
.subtitle {
  margin:.1rem 0 .5rem 0;
  font-weight:600;
  color:#0f4c5c;
}
.path { margin:.2rem 0 .6rem 0; }
.path-link { color:#0f4c5c; text-decoration:none; border-bottom:1px dotted #0f4c5c; }
.path-link:hover { opacity:.85; }

.hero-list { margin:.25rem 0 .25rem 1rem; }
.hero-list li { margin:.15rem 0; }

/* Logos on the RIGHT */
.hero-logos {
  display:flex;
  gap:12px;
  align-items:center;
  margin-left:auto;           /* pushes logos to the right edge */
}
.hero-logos .logo {
  height:56px;                /* adjust to taste */
  border-radius:6px;
}

/* Keep container width tidy */
.block-container { max-width: 980px; }

/* Give the entire main results area a soft background */
section.main > div {
    background-color: #f5faf9 !important; /* light mint-teal */
    padding: 1.5rem !important;
    border-radius: 12px !important;
}

/* Add subtle shadow and spacing to separate from top area */
section.main > div:nth-child(2) {
    box-shadow: 0 0 15px rgba(0,0,0,0.05);
    margin-top: 1rem;
}

</style>
""", unsafe_allow_html=True)

# ---- THEME PALETTE + CARD HELPER ----
PALETTE = {
    "mint":   {"bg":"#f3fbf9", "bd":"#e2efe9"},
    "sand":   {"bg":"#f8f5ef", "bd":"#ece6d9"},
    "lilac":  {"bg":"#f6f3fb", "bd":"#e6e0f3"},
    "blush":  {"bg":"#fbf3f5", "bd":"#f0dce2"},
    "sky":    {"bg":"#f3f8fb", "bd":"#dfeaf2"},
    "white":  {"bg":"#ffffff", "bd":"#edf4f2"},
}

def section_card_open(theme="mint", title_html=""):
    st.markdown(f'<div class="card card--{theme}">{title_html}', unsafe_allow_html=True)

def section_card_close():
    st.markdown("</div>", unsafe_allow_html=True)


# Results area wrapper
st.markdown("""
<style>
.results-wrap{
  background:#f3fbf9;                 /* same soft mint as header */
  border:1px solid #e2efe9;
  border-radius:16px;
  padding:20px 24px;
  margin-top:16px;
}
.results-wrap .card{
  background:#ffffff;
  border:1px solid #edf4f2;
  border-radius:12px;
  padding:14px 16px;
  margin:12px 0;
  box-shadow:0 1px 3px rgba(0,0,0,0.04);
}
</style>
""", unsafe_allow_html=True)

st.markdown("""
<style>
/* --- Shared card styling --- */
.card{
  background:#ffffff;
  border:1px solid #edf4f2;
  border-radius:14px;
  padding:16px 18px 18px;
  margin:14px 0 18px;
  box-shadow:0 2px 6px rgba(0,0,0,.06);
  background-image: linear-gradient(to bottom, #ffffff, #fafafa);
}

/* Title line with icon alignment */
.card h3{
  display:flex;
  align-items:center;
  gap:.45rem;
  margin:.15rem 0 .85rem 0;
  font-weight:700;
  letter-spacing:.2px;
}

/* Slightly larger icon feel if you include an emoji span */
.card h3 span.icon{ font-size:1.25em; line-height:1; }

/* Top accent strip per theme */
.card--mint   { border-top:5px solid #0f4c5c; }   /* deep teal */
.card--lilac  { border-top:5px solid #b99ccf; }   /* soft lilac */
.card--blush  { border-top:5px solid #e6a7b2; }   /* muted blush */
.card--sand   { border-top:5px solid #d6c8ab; }   /* warm neutral */

/* Optional: slightly tinted backgrounds per theme */
.card--mint   { background-color:#f4fbf9; }
.card--lilac  { background-color:#faf6fd; }
.card--blush  { background-color:#fef7f8; }
.card--sand   { background-color:#fbf9f3; }

/* Tighten table header to match brand */
.dataframe th{
  background:#e6f2ef !important;
  color:#0f4c5c !important;
}

/* Subtle caption tone inside cards */
.card .st-emotion-cache-6qob1r, .card .stCaption, .card small { color:#5b6b73 !important; }
</style>
""", unsafe_allow_html=True)

st.markdown("""
<style>
/* Catch most Streamlit versions */
div[data-testid="stNotification"],
div[role="alert"].stAlert,
div.stAlert {
  background-color: #f1fbfa !important;   /* mint */
  border: 1px solid #0f4c5c !important;    /* teal */
  color: #0d3b45 !important;
  border-radius: 10px !important;
  padding: 0.8rem 1rem !important;
  font-size: 15px !important;
  font-family: "Poppins", system-ui, -apple-system, Segoe UI, Roboto, sans-serif !important;
}

/* Tighten default spacing inside the alert */
div[role="alert"].stAlert p,
div[data-testid="stNotification"] p {
  margin: 0 !important;
}

/* Make the icon teal as well */
div[role="alert"] svg,
div[data-testid="stNotification"] svg {
  fill: #0f4c5c !important;
  height: 20px !important;
  width: 20px !important;
}
</style>
""", unsafe_allow_html=True)


# ---------- HERO HEADER ----------
PIM_LOGO_URL = "https://projectimproveme.com/wp-content/uploads/2025/08/PIM-New-Logo-8-10-2025-2000px-T.png"
SSM_LOGO_URL = "https://projectimproveme.com/wp-content/uploads/2025/08/Smart-Solo-Money-1-e1755393380895.png"

# --- HERO HEADER (logos on right, subtitle, clean layout) ---
HERO_HTML = f"""
<div style="
    background:#f3fbf9;
    border:1px solid #e2efe9;
    border-radius:16px;
    padding:24px;
    display:flex;
    justify-content:space-between;
    align-items:center;
    gap:24px;
    flex-wrap:wrap;
">
  <!-- Left text column -->
  <div style="flex:1; min-width:260px;">
    <h1 style="margin:0; color:#0f4c5c;">Subscription & Expense Audit Tool</h1>
    <h3 style="margin:.2rem 0 .2rem 0; color:#0f4c5c;">Find hidden money in 20 minutes</h3>
    <p style="margin:.2rem 0 .75rem 0;">
      <a href="https://projectimproveme.com/smart-solo-money-rebuild/" target="_blank"
         style="text-decoration:none; color:#0f4c5c; font-weight:600;">
         Rebuild Path · Project: Improve Me 🔗
      </a>
    </p>
    <ul style="margin:.25rem 0 .75rem 1rem; color:#222;">
      <li>Find <strong>regular payments or subscriptions</strong> (monthly/annual)</li>
      <li>Flag <strong>price increases</strong></li>
      <li>Catch <strong>possible repeated charges</strong></li>
    </ul>
    <p style="margin:.5rem 0 0 0; color:#222;">
      <strong>How to use it:</strong> <br>Export a recent <strong>CSV</strong> from your bank → 
      <strong>Upload</strong> below → <strong>Select</strong> your Settings → review your <strong>Results</strong> and 
      <strong>download</strong> the CSV or PDF report.
    </p>
  </div>

  <!-- Right logo column -->
  <div style="display:flex; align-items:center; gap:12px;">
    <img src="{SSM_LOGO_URL}" alt="Smart Solo Money" style="height:64px; border-radius:8px;">
  </div>
</div>
"""

st.markdown(HERO_HTML, unsafe_allow_html=True)

st.info("**Privacy:** Your file is processed in your browser session and is never stored by this app.")

# ---------- Utilities ----------
REQUIRED_COLS = ["date", "description", "amount"]

def canonicalize_header(col: str) -> str:
    # Normalize weird headers like BOM-prefixed 'Date' -> 'date'
    c = col.replace("\ufeff", "").strip().lower()
    c = re.sub(r"[^a-z0-9 ]+", " ", c)
    c = re.sub(r"\s+", " ", c).strip()

    HEADER_ALIASES = {
        "date": {"date", "transaction date", "posted date", "posting date"},
        "description": {"description", "details", "merchant", "payee", "transaction description"},
        "amount": {"amount", "debit", "credit", "transaction amount", "amt"},
        "balance": {"balance", "running balance", "account balance"},
        "category": {"category", "type"},
    }

    for target, variants in HEADER_ALIASES.items():
        if c in variants:
            return target
    return c  # keep unknowns

def load_and_normalize(uploaded_file) -> pd.DataFrame:
    # Try to read as UTF-8, then fallback to Windows-1252
    content = uploaded_file.read()
    for enc in ("utf-8", "cp1252"):
        try:
            df = pd.read_csv(io.BytesIO(content), encoding=enc)
            break
        except Exception:
            continue

    # Canonicalize headers
    df.columns = [canonicalize_header(c) for c in df.columns]

    # Basic presence check
    missing = [c for c in REQUIRED_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}. Make sure your file has Date, Description, Amount.")

    # Parse dates
    def parse_date_safe(x):
        try:
            return parser.parse(str(x)).date()
        except Exception:
            return pd.NaT
    df["date"] = df["date"].apply(parse_date_safe)

    # Clean text
    df["description"] = df["description"].astype(str).str.strip()

    # Merchant (cleaned) for grouping
    df["merchant"] = df["description"].apply(clean_merchant)

    # Amount numeric
    df["amount"] = pd.to_numeric(df["amount"].astype(str).str.replace(",", ""), errors="coerce")

    # Helpful derived columns (no business logic yet)
    df["abs_amount"] = df["amount"].abs()
    df["is_debit"]   = df["amount"] < 0

    # Sort newest → oldest
    df = df.sort_values("date", ascending=False).reset_index(drop=True)

    return df

# ---------- Recurring detection ----------
def infer_frequency(dates_sorted):
    """Return 'monthly' or 'annual' (or None) using average gap in days."""
    if len(dates_sorted) < 2:
        return None
    gaps = [
        (dates_sorted[i] - dates_sorted[i-1]).days
        for i in range(1, len(dates_sorted))
        if pd.notna(dates_sorted[i]) and pd.notna(dates_sorted[i-1])
    ]
    if not gaps:
        return None
    g = sum(gaps) / len(gaps)
    if 26 <= g <= 35:
        return "monthly"
    if 350 <= g <= 390:
        return "annual"
    return None

def amounts_similar(amounts):
    """Loose check: amounts within ~20% range counts as 'same plan'."""
    if len(amounts) < 2:
        return True
    m = float(np.mean(np.abs(amounts)))
    if m == 0:
        return True
    return (max(np.abs(amounts)) - min(np.abs(amounts))) <= 0.2 * m

def find_recurring(df, lookback_days=400, min_hits=2):
    if df.empty:
        return pd.DataFrame()
    # Use only payments within lookback window
    latest = df["date"].dropna().max()
    if pd.isna(latest):
        return pd.DataFrame()
    cutoff = latest - pd.Timedelta(days=lookback_days)
    sub = df[(df["is_debit"]) & (df["date"] >= cutoff)].copy()

    rows = []
    for merchant, g in sub.groupby("merchant"):
        if g.shape[0] < min_hits:
            continue
        dates = sorted(g["date"].dropna().tolist())
        freq = infer_frequency(dates)
        if not freq:
            continue
        amts = g["amount"].tolist()
        if not amounts_similar(amts):
            continue
        typical_amt = round(abs(median(amts)), 2)
        last_amount = round(abs(g.sort_values("date")["amount"].iloc[-1]), 2)
        last_three = [str(d) for d in sorted(dates)[-3:]]
        rows.append({
            "merchant": merchant.title(),
            "frequency": freq,
            "charges": int(g.shape[0]),
            "typical_amount": typical_amt,
            "last_amount": last_amount,
            "last_3_dates": ", ".join(last_three)
        })

    out = pd.DataFrame(rows)
    if not out.empty:
        # Simple sort for readability
        out = out.sort_values(["frequency", "typical_amount"], ascending=[True, False]).reset_index(drop=True)
    return out

def find_price_increases(df, lookback_days=420, min_hits=2, min_abs=1.0, min_pct=0.05):
    """
    Find merchants where the most recent charge is >= previous + $1 AND >= 5% higher.
    Only checks payments (money out) within the lookback window.
    """
    if df.empty:
        return pd.DataFrame()

    latest = df["date"].dropna().max()
    if pd.isna(latest):
        return pd.DataFrame()
    cutoff = latest - pd.Timedelta(days=lookback_days)

    sub = df[(df["is_debit"]) & (df["date"] >= cutoff)].copy()
    if sub.empty:
        return pd.DataFrame()

    rows = []
    for merchant, g in sub.groupby("merchant"):
        g = g.dropna(subset=["date", "amount"]).sort_values("date")
        if g.shape[0] < min_hits:
            continue

        # amounts as positive numbers for easier comparison
        amts = g["amount"].abs().tolist()
        if len(amts) < 2:
            continue

        prev = amts[-2]
        last = amts[-1]
        if last >= prev + min_abs and last >= prev * (1.0 + min_pct):
            pct = round((last - prev) / prev * 100.0, 1) if prev else None
            rows.append({
                "merchant": merchant.title(),
                "previous_amount": round(prev, 2),
                "last_amount": round(last, 2),
                "change_percent": pct,
                "last_date": str(g["date"].iloc[-1])
            })

    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values(["change_percent", "last_amount"], ascending=[False, False]).reset_index(drop=True)
    return out

def find_possible_duplicates(df, lookback_days=120, window_days=1):
    """
    Flags merchants where the same (absolute) amount hits twice on the same day,
    or within ±window_days. Uses only debits in the recent window.
    - Avoids double-reporting same-day as ±1 day ("+0 day(s) apart)").
    - De-dupes robustly using normalized merchant casing.
    """
    if df.empty:
        return pd.DataFrame()

    latest = df["date"].dropna().max()
    if pd.isna(latest):
        return pd.DataFrame()
    cutoff = latest - pd.Timedelta(days=lookback_days)

    sub = df[(df["is_debit"]) & (df["date"] >= cutoff)].copy()
    sub = sub.dropna(subset=["date", "amount"])
    if sub.empty:
        return pd.DataFrame()

    # Positive amounts for matching; round cents consistently
    sub["amt_abs"] = sub["amount"].abs().round(2)

    rows = []
    for (merchant, amt), g in sub.groupby(["merchant", "amt_abs"]):
        g = g.sort_values("date").reset_index(drop=True)

        # 1) Same-day duplicates
        same_day = g.groupby("date", as_index=False).agg(
            count=("date", "size"),
            descriptions=("description", lambda x: "; ".join(sorted(map(str, set(x)))[:4]))
        )
        for _, r in same_day.iterrows():
            if r["count"] >= 2:
                rows.append({
                    "merchant": merchant,                       # keep canonical (lower) for dedupe
                    "date_window": str(r["date"]),
                    "amount": float(amt),
                    "count": int(r["count"]),
                    "notes": "Same-day duplicates",
                    "examples": r["descriptions"]               # sample original descriptions
                })

        # 2) Within ±window_days (exclude 0-day gaps; already captured above)
        dates = pd.to_datetime(g["date"]).dt.date.tolist()
        descs = g["description"].tolist()
        for i in range(1, len(dates)):
            diff_days = int((pd.Timestamp(dates[i]) - pd.Timestamp(dates[i-1])).days)
            if diff_days == 0:
                continue  # avoid the "+0 day(s) apart" duplicate row
            if abs(diff_days) <= window_days:
                window_label = f"{dates[i-1]} ↔ {dates[i]}"
                examples = "; ".join(sorted({str(descs[i-1]), str(descs[i])}))
                rows.append({
                    "merchant": merchant,
                    "date_window": window_label,
                    "amount": float(amt),
                    "count": 2,
                    "notes": f"Charges {diff_days:+} day(s) apart",
                    "examples": examples
                })

    out = pd.DataFrame(rows)
    if out.empty:
        return out

    # Robust de-dupe (normalize merchant before comparing)
    out["_merchant_norm"] = out["merchant"].str.lower()
    out = out.drop_duplicates(
        subset=["_merchant_norm", "date_window", "amount", "notes"]
    ).drop(columns=["_merchant_norm"])

    # Sort newest windows first, then merchant and amount
    out = out.sort_values(
        by=["date_window", "merchant", "amount"],
        ascending=[False, True, False]
    ).reset_index(drop=True)

    return out


# ---------- UI ----------
uploaded = st.file_uploader(
    "Upload your CSV bank statement/export file here:",
    type=["csv"],
    help="CSV exports from most banks work fine."
)

if uploaded is None:
    st.info("Upload your CSV to see a preview.")
else:
    # We have a file – try to parse it
    try:
        df = load_and_normalize(uploaded)
    except Exception as e:
        st.error(f"Could not read this file: {e}")
    else:
        st.success(f"File loaded. {len(df):,} rows detected.")
        st.session_state["transactions"] = df

        st.markdown(
            """**What to do next**
1. Open **Settings** and choose how far back to review.  
2. Check the **Results** sections below for anything to cancel, question, or fix.  
3. **Download** your CSV or PDF report to save or share.
"""
        )

        # ---- Settings panel ----
        with st.expander("Settings", expanded=False):
            col1, col2, col3 = st.columns(3)
            with col1:
                lookback_days = st.number_input(
                    "Lookback window (days)",
                    min_value=30, max_value=720, value=400, step=10,
                    help="We'll review your recent payments (money out) over this many days."
                )
                anchor_choice = st.radio(
                    "Count the lookback window from…",
                    ["Latest date in this file (recommended)", "Today"],
                    index=0,
                    help="Anchoring to the latest date in your CSV makes the window correct even for older statements."
                )
            with col2:
                enable_recurring = st.checkbox("Find regular payments/subscriptions", value=True)
                enable_price_inc = st.checkbox("Find price increases", value=True)
            with col3:
                enable_duplicates = st.checkbox("Find repeated charges", value=True)
                min_hits = st.number_input(
                    "Minimum times a company must charge you",
                    min_value=2, max_value=6, value=2, step=1,
                    help="Example: 2 = show companies that charged you at least twice (common for subscriptions). Increase if you only want stronger patterns."
                )

        # Keep for later steps
        st.session_state["lookback_days"] = lookback_days
        st.session_state["min_hits"] = min_hits

        # ---- Build filtered view used by detectors (anchored to latest date in file or today) ----
        latest_date = df["date"].dropna().max()  # this is a datetime.date or NaT
        if anchor_choice.startswith("Today"):
            anchor_date = date.today()
        else:
            anchor_date = latest_date if pd.notna(latest_date) else date.today()

        cutoff = anchor_date - timedelta(days=int(lookback_days))
        df_scan = df[df["date"] >= cutoff].copy()

        scan_start = df_scan["date"].dropna().min() if not df_scan.empty else None
        scan_end   = df_scan["date"].dropna().max() if not df_scan.empty else None

        # What these results reflect
        st.caption(
            f"Results below reflect **{lookback_days} days** ending on **{anchor_date}** "
            f"(from **{scan_start or '—'}** to **{scan_end or '—'}**), anchored to "
            f"{'**today**' if anchor_choice.startswith('Today') else '**the latest date in your file**'}."
        )

        # ---------- About Your File ----------
        st.markdown("### About Your File")
        file_c1, file_c2, file_c3, file_c4 = st.columns(4)
        with file_c1:
            st.caption("**File rows**"); st.write(f"{len(df):,}")
        with file_c2:
            st.caption("**File earliest**"); st.write(str(df['date'].dropna().min()))
        with file_c3:
            st.caption("**File latest**"); st.write(str(df['date'].dropna().max()))
        with file_c4:
            st.caption("**Payments in file (money out)**"); st.write(f"{int((df['amount'] < 0).sum()):,}")

        st.divider()

        # ---------- RESULTS ----------
        st.markdown("#### Your Results (based on the settings above)")
        scan_c1, scan_c2, scan_c3, scan_c4 = st.columns(4)
        with scan_c1:
            st.caption("**Transactions reviewed**"); st.write(f"{len(df_scan):,}")
        with scan_c2:
            st.caption("**Start date**"); st.write(str(scan_start) if scan_start else "—")
        with scan_c3:
            st.caption("**End date**"); st.write(str(scan_end) if scan_end else "—")
        with scan_c4:
            st.caption("**Payments (money out)**")
            payments = int((df_scan['amount'] < 0).sum()) if not df_scan.empty else 0
            st.write(f"{payments:,}")

        # Preview
        section_card_open("blush", '<h3><span class="icon">👀</span> Preview</h3>')
        st.dataframe(df_scan[["date", "description", "amount"]].head(10), width='stretch')
        st.caption("Positive amounts usually mean money coming **in**; negative amounts mean money **out**.")
        st.download_button(
            "Download transactions (CSV)",
            data=to_csv_bytes(df_scan[["date", "description", "merchant", "amount"]]),
            file_name="smart_audit_transactions.csv",
            mime="text/csv"
        )
        section_card_close()

        # ----- Regular payments / subscriptions -----
        section_card_open("blush", '<h3><span class="icon">📅</span> Regular payments or subscriptions</h3>')
        recurring = pd.DataFrame()
        if enable_recurring:
            recurring = find_recurring(df, lookback_days=lookback_days, min_hits=min_hits)

        if recurring.empty:
            st.write("No repeating monthly or annual payments were found in your selected time window.")
        else:
            rec = recurring.copy()
            rec["merchant"] = rec["merchant"].str.title()
            rec = rec.rename(columns={
                "frequency": "billing_cycle",
                "charges": "times_charged",
                "typical_amount": "usual_amount",
                "last_amount": "most_recent_amount",
                "last_3_dates": "most_recent_dates"
            })
            st.caption(
                "These look like repeating charges from the same company around the same amount. "
                "They’re good candidates to review, downgrade, or cancel."
            )
            st.dataframe(rec, width='stretch')
            st.download_button(
                "Download subscriptions (CSV)",
                data=to_csv_bytes(rec),
                file_name="smart_audit_subscriptions.csv",
                mime="text/csv"
            )
        section_card_close()
        
        # ----- Price increases -----
        section_card_open("blush", '<h3><span class="icon">📈</span> Possible price increases</h3>')
        price_inc = pd.DataFrame()
        if enable_price_inc:
            price_inc = find_price_increases(df, lookback_days=lookback_days)

        if price_inc.empty:
            st.write("No clear price increases were found in your selected time window.")
        else:
            pi = price_inc.copy()
            pi["merchant"] = pi["merchant"].str.title()
            pi = pi.rename(columns={
                "previous_amount": "previous_amount",
                "last_amount": "current_amount",
                "change_percent": "increase_percent",
                "last_date": "last_charge_date"
            })
            st.caption(
                "These companies charged more most recently than the previous charge "
                "(we flag increases that are at least $1 and at least 5% higher)."
            )
            st.dataframe(pi, width='stretch')
            st.download_button(
                "Download price increases (CSV)",
                data=to_csv_bytes(pi),
                file_name="smart_audit_price_increases.csv",
                mime="text/csv"
            )
        section_card_close()
        
        # ----- Repeated charges -----
        section_card_open("blush", '<h3><span class="icon">🔁</span> Possible repeated charges</h3>')
        dupes = pd.DataFrame()
        if enable_duplicates:
            dupes = find_possible_duplicates(df, lookback_days=lookback_days, window_days=1)

        if dupes.empty:
            st.write("No repeated or duplicate charges were found in your selected time window.")
        else:
            dupes = dupes.copy()
            dupes["merchant"] = dupes["merchant"].str.title()
            dupes = dupes.rename(columns={"examples": "charge_descriptions"})
            st.caption(
                "These are potential repeated or duplicate transactions from the same merchant "
                "with the same amount, found on the same day or within ±1 day."
            )
            st.dataframe(dupes, width='stretch')
            st.download_button(
                "Download repeated charges (CSV)",
                data=to_csv_bytes(dupes),
                file_name="smart_audit_repeated_charges.csv",
                mime="text/csv"
            )
        section_card_close()
        st.divider()
        
        # ----- PDF -----
        section_card_open("blush",'<h3><span class="icon">📄</span> Download full report (PDF)</h3>')
        pdf_bytes = build_pdf_bytes(
            trans_df=df_scan if df_scan is not None else pd.DataFrame(),
            recurring_df=recurring if not recurring.empty else pd.DataFrame(),
            price_inc_df=price_inc if not price_inc.empty else pd.DataFrame(),
            dupes_df=dupes if not dupes.empty else pd.DataFrame(),
        )
        st.download_button(
            "Download full report (PDF)",
            data=pdf_bytes,
            file_name="smart_audit_summary.pdf",
            mime="application/pdf"
        )
        section_card_close()