"""
Stock Dashboard v1.0
Τρέξε με: streamlit run dashboard.py
"""

import streamlit as st
import pandas as pd
import requests
import yfinance as yf
from html import escape
from io import StringIO

# ── CONFIG ──────────────────────────────────────────────────────────────────
PRICES_URL   = "https://raw.githubusercontent.com/Jondilinger/stocks-tracker/main/prices.csv"
WATCHLIST_URL = "https://raw.githubusercontent.com/Jondilinger/stocks-tracker/main/watchlist.csv"

st.set_page_config(
    page_title="Stock Dashboard",
    page_icon="📈",
    layout="wide",
)

# ── CUSTOM STYLE ─────────────────────────────────────────────────────────────
st.markdown("""
<style>
    .block-container { padding-top: 1.5rem; }
    .metric-card {
        background: #1e1e2e;
        border-radius: 10px;
        padding: 1rem 1.5rem;
        margin-bottom: 0.5rem;
    }
    .alert-up   { color: #4ade80; font-weight: 700; }
    .alert-down { color: #f87171; font-weight: 700; }
    h1 { font-size: 1.6rem !important; }
    h2 { font-size: 1.2rem !important; border-bottom: 1px solid #333; padding-bottom: 4px; }
</style>
""", unsafe_allow_html=True)


# ── ΧΡΩΜΑΤΑ KIND ──────────────────────────────────────────────────────────────
# Ζητήθηκε ρητά ανά τιμή KIND, ώστε να ξεχωρίζουν με μια ματιά. Το πράσινο
# του "U" είναι σκόπιμα ΔΙΑΦΟΡΕΤΙΚΗ απόχρωση από το πράσινο που
# χρησιμοποιείται παρακάτω για θετικούς αριθμούς/ποσοστά — αλλιώς θα
# μπέρδευε "θετικό νούμερο" με "KIND = U".
KIND_COLORS = {
    "7":  ("#1d4ed8", "#ffffff"),  # γαλάζιο/μπλε
    "U":  ("#0f766e", "#ffffff"),  # πράσινο (teal), διαφορετικό από το πράσινο των θετικών νούμερων
    "KV": ("#eab308", "#111111"),  # κίτρινο
    "AI": ("#7c3aed", "#ffffff"),  # μοβ
    "H":  ("#ec4899", "#ffffff"),  # ροζ
}

def kind_style(val):
    """CSS style string για κελί/ετικέτα KIND — background+χρώμα γραμμάτων
    ανά τιμή. Τιμές εκτός λίστας (π.χ. 'Χωρίς KIND') μένουν χωρίς χρώμα."""
    bg, fg = KIND_COLORS.get(str(val).strip().upper(), (None, None))
    if bg:
        return f"background-color: {bg}; color: {fg}; font-weight: 600"
    return ""

def posneg_style(val):
    """CSS style string για θετικό/αρνητικό αριθμό ή ποσοστό — πράσινο αν >0,
    κόκκινο αν <0. Χρησιμοποιείται σε ΟΛΕΣ τις στήλες εκτός από Price/Prev
    Close/Target Price, που είναι πάντα θετικές τιμές (δεν έχουν νόημα εδώ)."""
    if pd.isna(val):
        return ""
    if val > 0:
        return "color: #4ade80; font-weight: 600"
    elif val < 0:
        return "color: #f87171; font-weight: 600"
    return ""


# ── UI HELPER: φίλτρο πολλαπλής επιλογής σε στυλ Excel ──────────────────────
def checkbox_filter_popover(label, options, state_prefix):
    """Φίλτρο πολλαπλής επιλογής μέσω st.popover με ένα checkbox ανά επιλογή
    (στυλ Excel: πατάς το βελάκι, ανοίγει λίστα με τικ) — αντί για
    st.multiselect, που δείχνει τις επιλογές σαν chips/ετικέτες και ήταν πιο
    "φαρδύ" οπτικά. Κρατάει την επιλογή σε st.session_state ώστε να μένει
    ανάμεσα σε reruns. Επιστρέφει τη λίστα των επιλεγμένων options (με τη
    σειρά του αρχικού options).
    """
    options = list(options)
    for opt in options:
        key = f"{state_prefix}__{opt}"
        if key not in st.session_state:
            st.session_state[key] = True  # προεπιλογή: όλα επιλεγμένα

    selected = [o for o in options if st.session_state.get(f"{state_prefix}__{o}", True)]

    with st.popover(f"🔽 {label} ({len(selected)}/{len(options)})"):
        col_all, col_none = st.columns(2)
        if col_all.button("Επιλογή όλων", key=f"{state_prefix}__all_btn", width="stretch"):
            for opt in options:
                st.session_state[f"{state_prefix}__{opt}"] = True
            st.rerun()
        if col_none.button("Καμία επιλογή", key=f"{state_prefix}__none_btn", width="stretch"):
            for opt in options:
                st.session_state[f"{state_prefix}__{opt}"] = False
            st.rerun()
        st.divider()
        for opt in options:
            st.checkbox(str(opt), key=f"{state_prefix}__{opt}")

    return [o for o in options if st.session_state.get(f"{state_prefix}__{o}", True)]


# ── ΠΙΝΑΚΑΣ (κοινός για όλες τις λίστες) ─────────────────────────────────────
TABLE_CSS = """
<style>
body { margin: 0; color: #fafafa; background: #0e1117; font-family: "Source Sans Pro", "Segoe UI", sans-serif; }
.stk th { cursor: pointer; user-select: none; }
.stk th[data-dir="asc"]::after { content: " ▲"; font-size: 0.7em; }
.stk th[data-dir="desc"]::after { content: " ▼"; font-size: 0.7em; }
.stk-wrap { overflow: auto; max-height: 520px; width: fit-content; max-width: 100%;
    scrollbar-width: thin; scrollbar-color: #4b5563 transparent; }
.stk { border-collapse: separate; border-spacing: 0; width: max-content; font-size: 0.9rem; }
.stk th, .stk td { padding: 5px 12px; text-align: center; vertical-align: middle;
    border-bottom: 1px solid rgba(128,128,128,0.25); white-space: nowrap; }
.stk th { position: sticky; top: 0; z-index: 2; background: #0e1117; }
.stk .nm { font-size: 1rem; font-weight: 600; max-width: 260px; overflow: hidden; text-overflow: ellipsis; }
.stk td.fz { position: sticky; z-index: 1; background: #0e1117; }
.stk th.fz { z-index: 3; }
.stk .sym { font-size: 0.75rem; color: #9ca3af; }
</style>
"""

# Ταξινόμηση με κλικ στην επικεφαλίδα (1ο κλικ αύξουσα, 2ο φθίνουσα)
TABLE_JS = """
<script>
// Σταθερές στήλες: κάθε μία "κολλάει" δεξιά από το πλάτος των προηγούμενων
function freeze(n) {
  const table = document.querySelector(".stk");
  let left = 0;
  Array.from(table.tHead.rows[0].cells).slice(0, n).forEach((th, i) => {
    Array.from(table.rows).forEach(r => {
      r.cells[i].classList.add("fz");
      r.cells[i].style.left = left + "px";
    });
    left += th.getBoundingClientRect().width;
  });
}
document.querySelectorAll(".stk th").forEach((th, i) => th.addEventListener("click", () => {
  const dir = th.dataset.dir === "asc" ? "desc" : "asc";
  th.parentNode.querySelectorAll("th").forEach(h => delete h.dataset.dir);
  th.dataset.dir = dir;
  const tbody = th.closest("table").tBodies[0];
  const val = row => (row.cells[i].querySelector(".nm") || row.cells[i]).textContent.trim();
  const empty = v => v === "" || v === "—";
  const rows = Array.from(tbody.rows);
  const numeric = rows.every(r => empty(val(r)) || !isNaN(Number(val(r).replace("%", ""))));
  rows.sort((a, b) => {
    const x = val(a), y = val(b);
    if (empty(x) || empty(y)) return empty(x) - empty(y);  // τα κενά πάντα στο τέλος
    const c = numeric ? parseFloat(x) - parseFloat(y) : x.localeCompare(y, "el");
    return dir === "asc" ? c : -c;
  });
  rows.forEach(r => tbody.appendChild(r));
}));
</script>
"""

def stock_cell(name, symbol):
    """Όνομα με μεγάλα γράμματα και από κάτω το σύμβολο σε γκρι."""
    name, symbol = escape(str(name)), escape(str(symbol))
    return f'<div class="nm" title="{name}">{name}</div><div class="sym">{symbol}</div>'

def num(val, pattern="{:.2f}"):
    return "—" if pd.isna(val) else pattern.format(val)

def render_table(headers, rows, frozen=2):
    """rows: λίστα γραμμών, κάθε κελί είναι (html, css).
    frozen: πόσες στήλες από αριστερά μένουν σταθερές στο οριζόντιο σύρσιμο."""
    head = "".join(f"<th>{escape(str(h))}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f'<td style="{css}">{content}</td>' for content, css in row) + "</tr>"
        for row in rows
    )
    # st.iframe γιατί το st.html δεν εκτελεί JavaScript
    st.iframe(
        f'{TABLE_CSS}<div class="stk-wrap"><table class="stk"><thead><tr>{head}</tr></thead>'
        f'<tbody>{body}</tbody></table></div>{TABLE_JS}<script>freeze({frozen});</script>',
        height=min(540, 50 + 52 * len(rows)),
    )

def kind_cell(val):
    return ("" if pd.isna(val) else escape(str(val)), kind_style(val))


# ── DATA LOADING ─────────────────────────────────────────────────────────────
@st.cache_data(ttl=300)
def load_prices():
    r = requests.get(PRICES_URL, timeout=15)
    r.raise_for_status()
    df = pd.read_csv(StringIO(r.text))
    df["Date"] = pd.to_datetime(df["Date"], dayfirst=True)
    df["Change %"] = pd.to_numeric(df["Change %"], errors="coerce")
    df["Price"]    = pd.to_numeric(df["Price"], errors="coerce")
    return df

@st.cache_data(ttl=300)
def load_watchlist():
    r = requests.get(WATCHLIST_URL, timeout=15)
    r.raise_for_status()
    df = pd.read_csv(StringIO(r.text), sep=";", decimal=",")
    df.columns = df.columns.str.strip()
    # Άμυνα: αν κατά λάθος μπει διπλότυπη γραμμή για το ίδιο Symbol (π.χ. κατά
    # την επεξεργασία μέσω του GitHub web editor), κρατάμε μόνο την πρώτη —
    # διαφορετικά παρακάτω στο heatmap σκάει "cannot handle a non-unique
    # multi-index" επειδή ο ίδιος Symbol/Name θα εμφανιζόταν δύο φορές.
    df = df.drop_duplicates(subset="Symbol", keep="first")
    return df

def _extract_tickers(url):
    """Βοηθητική: βρίσκει τη στήλη Symbol/Ticker σε πίνακα Wikipedia και επιστρέφει (tickers, error)."""
    try:
        # Η Wikipedia απορρίπτει (403) requests χωρίς User-Agent — pd.read_html(url)
        # απευθείας συχνά αποτυγχάνει σιωπηλά μέσα στο try/except. Φέρνουμε το HTML
        # εμείς με requests + header, και μετά το περνάμε στο read_html.
        headers = {"User-Agent": "Mozilla/5.0 (compatible; stocks-dashboard/1.0)"}
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        tables = pd.read_html(StringIO(resp.text))
        for t in tables:
            match = next((c for c in t.columns if isinstance(c, str) and c.strip().lower() in ("symbol", "ticker")), None)
            if match:
                raw = t[match].astype(str).tolist()
                tickers = set()
                for s in raw:
                    tickers.add(s)
                    tickers.add(s.replace(".", "-"))  # π.χ. BRK.B <-> BRK-B
                    tickers.add(s.replace("-", "."))
                return tickers, None
        return set(), "Δεν βρέθηκε στήλη 'Symbol'/'Ticker' σε κανέναν πίνακα της σελίδας."
    except Exception as e:
        return set(), f"{type(e).__name__}: {e}"

# Βασικοί δείκτες και το ETF που τους αντιπροσωπεύει για υπολογισμό ημερήσιας μεταβολής
INDEX_SOURCES = {
    "S&P 500":    ("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", "SPY"),
    "Nasdaq 100": ("https://en.wikipedia.org/wiki/List_of_NASDAQ-100_companies", "QQQ"),
    "Dow Jones":  ("https://en.wikipedia.org/wiki/List_of_Dow_Jones_Industrial_Average_companies", "DIA"),
}

@st.cache_data(ttl=86400)  # ανανεώνεται 1 φορά/μέρα — οι λίστες δεν αλλάζουν συχνά
def load_index_membership():
    """{'S&P 500': {'tickers': {...}, 'error': None|str}, ...}"""
    result = {}
    for name, (url, _etf) in INDEX_SOURCES.items():
        tickers, error = _extract_tickers(url)
        result[name] = {"tickers": tickers, "error": error}
    return result

@st.cache_data(ttl=300)
def load_index_changes(as_of):
    """% μεταβολή κάθε δείκτη (μέσω ETF) την ίδια ημέρα με τις τιμές των μετοχών."""
    changes = {}
    for name, (_url, etf) in INDEX_SOURCES.items():
        try:
            close = yf.Ticker(etf).history(period="1mo")["Close"].dropna()
            days = [d.date() for d in close.index]
            i = days.index(as_of)
            changes[name] = close.iloc[i] / close.iloc[i - 1] - 1 if i > 0 else None
        except Exception:
            changes[name] = None
    return changes

@st.cache_data(ttl=300)
def load_fx_rates():
    """Ισοτιμία EUR/USD και USD/EUR."""
    try:
        hist = yf.Ticker("EURUSD=X").history(period="1d")
        if not hist.empty:
            eur_usd = float(hist["Close"].iloc[-1])
            return eur_usd, 1 / eur_usd
    except Exception:
        pass
    return None, None

try:
    prices_df         = load_prices()
    watchlist_df       = load_watchlist()
    index_membership   = load_index_membership()
    eur_usd, usd_eur    = load_fx_rates()
except Exception as e:
    st.error(f"Σφάλμα φόρτωσης δεδομένων: {e}")
    st.stop()

# τελευταία ημερομηνία
last_date = prices_df["Date"].max()
index_changes = load_index_changes(last_date.date())
latest_df = prices_df[prices_df["Date"] == last_date].copy()

# merge με watchlist
merged = latest_df.merge(
    watchlist_df[["Symbol", "KIND", "Target Price"]],
    on="Symbol", how="left"
)
merged["Target Price"] = pd.to_numeric(merged["Target Price"], errors="coerce")
merged["% to Target"] = ((merged["Target Price"] - merged["Price"]) / merged["Price"] * 100).round(2)

# Name fallback: το prices.csv μερικές φορές έχει κενό Name (το yfinance δεν
# το επιστρέφει πάντα στο pipeline) — συμπληρώνουμε από το watchlist.csv, που
# το συντηρείς εσύ χειροκίνητα και έχει πάντα σωστό/πλήρες όνομα. Ίδια
# λογική με heatmap/monthly section παρακάτω, εδώ ώστε τα Top Stats να
# δείχνουν πάντα όνομα, όχι Symbol.
merged = merged.merge(
    watchlist_df[["Symbol", "Name"]].rename(columns={"Name": "Name_watchlist"}),
    on="Symbol", how="left"
)
merged["Name"] = merged["Name"].fillna(merged["Name_watchlist"])
merged["Name"] = merged["Name"].fillna(merged["Symbol"])
merged = merged.drop(columns=["Name_watchlist"])

# Σημείωση: η σύγκριση με τους δείκτες (S&P 500 / Nasdaq / Dow) δεν μπαίνει πια
# εδώ μέσα στο κύριο "merged" — υπολογίζεται ξεχωριστά στην δική της ενότητα
# (Section 3.5), όπου ο χρήστης διαλέγει ποιους δείκτες θέλει να δει.




# ── HEADER ───────────────────────────────────────────────────────────────────
col_title, col_date = st.columns([3, 1])
with col_title:
    st.title("📈 Stock Dashboard")
with col_date:
    st.markdown(f"<br><b>Τελευταία ενημέρωση:</b> {last_date.strftime('%d/%m/%Y')}", unsafe_allow_html=True)

if eur_usd:
    st.caption(f"💱 EUR/USD: {eur_usd:.4f}   ·   USD/EUR: {usd_eur:.4f}")

st.divider()


# ── SECTION 1: TOP STATS ─────────────────────────────────────────────────────
MOVE_LIMIT = 0.03    # άνοδος/πτώση ημέρας από 3% και πάνω
GAP_LIMIT = 0.04     # απόκλιση από τον δείκτη από 4 μονάδες και πάνω
MAX_ITEMS = 4

def summary_block(title, items, empty_message):
    """items: λίστα από (name, symbol, τιμή, σημείωση)."""
    st.markdown(f"**{title}**")
    if not items:
        st.caption(empty_message)
        return
    lines = ""
    for name, symbol, value, note in items[:MAX_ITEMS]:
        color = "#4ade80" if value > 0 else "#f87171"
        lines += (
            f'<div><div style="font-weight:600">{escape(str(name))}</div>'
            f'<div style="font-size:0.75rem; color:#9ca3af">{escape(str(symbol))}{note}</div></div>'
            f'<div style="color:{color}; font-weight:700">{value*100:+.2f}%</div>'
        )
    st.markdown(
        '<div style="display:grid; grid-template-columns:minmax(0,max-content) max-content; '
        f'column-gap:16px; row-gap:8px; align-items:center">{lines}</div>',
        unsafe_allow_html=True,
    )
    if len(items) > MAX_ITEMS:
        st.caption(f"+{len(items) - MAX_ITEMS} ακόμη")

day = merged.dropna(subset=["Change %"]).sort_values("Change %")
gainers = [(r["Name"], r["Symbol"], r["Change %"], "") for _, r in day[::-1].iterrows() if r["Change %"] >= MOVE_LIMIT]
losers = [(r["Name"], r["Symbol"], r["Change %"], "") for _, r in day.iterrows() if r["Change %"] <= -MOVE_LIMIT]

# Απόκλιση από τον δείκτη της μετοχής· όσες δεν ανήκουν σε κανέναν συγκρίνονται με τον S&P 500
gaps = []
for _, r in day.iterrows():
    benchmark = next(
        (n for n, info in index_membership.items() if r["Symbol"] in info["tickers"]), "S&P 500"
    )
    index_change = index_changes.get(benchmark)
    if index_change is not None and abs(r["Change %"] - index_change) >= GAP_LIMIT:
        gaps.append((r["Name"], r["Symbol"], r["Change %"] - index_change, f" · vs {benchmark}"))
gaps.sort(key=lambda x: abs(x[2]), reverse=True)

c1, c2, c3 = st.columns(3, gap="large")
with c1:
    summary_block("🚀 Μεγάλη άνοδος", gainers, f"Καμία μετοχή πάνω από +{MOVE_LIMIT:.0%}.")
with c2:
    summary_block("🔻 Μεγάλη πτώση", losers, f"Καμία μετοχή κάτω από -{MOVE_LIMIT:.0%}.")
with c3:
    gap_empty = (
        "Δεν φορτώθηκαν οι δείκτες για αυτή την ημέρα."
        if all(v is None for v in index_changes.values())
        else f"Καμία απόκλιση πάνω από {GAP_LIMIT*100:.0f} μονάδες."
    )
    summary_block("⚠️ Ακραία απόκλιση από δείκτη", gaps, gap_empty)

st.caption(f"Παρακολουθείς {len(merged)} μετοχές.")

st.divider()


# ── SECTION 2: ALERTS ────────────────────────────────────────────────────────
st.markdown("## 🔔 Alerts — Μετοχές κάτω από Target Price")

alerts = merged.dropna(subset=["Target Price"]).query("Price <= `Target Price`").copy()

if alerts.empty:
    st.info("Καμία μετοχή δεν βρίσκεται κάτω από το target price σου αυτή τη στιγμή.")
else:
    alerts_display = alerts[["Symbol", "Name", "KIND", "Price", "Target Price"]].copy()
    alerts_display["Διαφορά"] = alerts_display["Price"] - alerts_display["Target Price"]

    # Πράσινο = η τιμή είναι στο target ή κάτω από αυτό (ευκαιρία αγοράς)
    rows = []
    for _, r in alerts_display.iterrows():
        color = "color: #4ade80; font-weight: 600" if r["Price"] <= r["Target Price"] else "color: #f87171; font-weight: 600"
        rows.append([
            kind_cell(r["KIND"]),
            (stock_cell(r["Name"], r["Symbol"]), ""),
            (num(r["Price"]), ""),
            (num(r["Target Price"]), color),
            (num(r["Διαφορά"], "{:+.2f}"), color),
        ])
    render_table(["KIND", "Name", "Price", "Target Price", "Διαφορά"], rows)

st.divider()


# ── SECTION 3: WATCHLIST OVERVIEW ────────────────────────────────────────────
st.markdown("## 📋 Watchlist Overview")

# Φίλτρα
col_search, col_kind = st.columns([2, 1])
with col_search:
    search = st.text_input("🔍 Αναζήτηση", placeholder="Symbol ή όνομα...")
with col_kind:
    kinds = ["Όλα"] + sorted(merged["KIND"].dropna().unique().tolist())
    selected_kind = st.selectbox("KIND", kinds)

filtered = merged.copy()
if search:
    filtered = filtered[
        filtered["Symbol"].str.contains(search, case=False, na=False) |
        filtered["Name"].str.contains(search, case=False, na=False)
    ]
if selected_kind != "Όλα":
    filtered = filtered[filtered["KIND"] == selected_kind]

# Ταξινόμηση
sort_col = st.selectbox("Ταξινόμηση κατά", ["Symbol", "Change %", "Price", "% to Target"], index=1)
sort_asc  = st.checkbox("Αύξουσα σειρά", value=False)
filtered  = filtered.sort_values(sort_col, ascending=sort_asc)

rows = []
for _, r in filtered.iterrows():
    below = pd.notna(r["Target Price"]) and r["Price"] < r["Target Price"]
    rows.append([
        kind_cell(r["KIND"]),
        (stock_cell(r["Name"], r["Symbol"]), ""),
        (num(r["Price"]), ""),
        (num(r["Prev Close"]), ""),
        (num(r["Change %"] * 100, "{:.2f}%"), posneg_style(r["Change %"])),
        (num(r["Target Price"]), "color: #4ade80; font-weight: 600" if below else ""),
    ])
render_table(["KIND", "Name", "Price", "Prev Close", "Change %", "Target Price"], rows)

st.divider()


# ── SECTION 3.5: ΣΥΓΚΡΙΣΗ ΜΕ ΔΕΙΚΤΕΣ ─────────────────────────────────────────
st.markdown("## 📊 Σύγκριση με Δείκτες")

available_indices = list(index_membership.keys())
index_errors = {name: info["error"] for name, info in index_membership.items() if info["error"]}
if index_errors:
    details = "\n".join(f"- **{name}**: {err}" for name, err in index_errors.items())
    st.warning(
        "Δεν φορτώθηκε η λίστα συστατικών για κάποιους δείκτες. Λεπτομέρειες σφάλματος:\n\n"
        + details
    )

selected_indices = checkbox_filter_popover("Δείκτες προς σύγκριση", available_indices, "idx_cmp")

if not selected_indices:
    st.info("Διάλεξε τουλάχιστον έναν δείκτη για να δεις τη σύγκριση.")
else:
    comparison = merged[["Symbol", "Name", "KIND", "Change %"]].copy()
    for idx_name in selected_indices:
        tickers = index_membership.get(idx_name, {}).get("tickers", set())
        idx_chg = index_changes.get(idx_name)
        col = f"vs {idx_name}"
        if idx_chg is not None and tickers:
            comparison[col] = comparison.apply(
                lambda r: (r["Change %"] - idx_chg) if r["Symbol"] in tickers else pd.NA,
                axis=1
            )
        else:
            comparison[col] = pd.NA

    idx_change_caption = "   ·   ".join(
        f"{name}: {index_changes[name]*100:+.2f}%" if index_changes.get(name) is not None else f"{name}: —"
        for name in selected_indices
    )
    st.caption(f"Σημερινή μεταβολή δεικτών — {idx_change_caption}")
    st.caption(
        "🟢 πράσινο = η μετοχή πήγε καλύτερα από τον δείκτη&nbsp;&nbsp;·&nbsp;&nbsp;"
        "🔴 κόκκινο = πήγε χειρότερα από τον δείκτη&nbsp;&nbsp;·&nbsp;&nbsp;"
        "η ένταση του χρώματος ακολουθεί το μέγεθος της απόκλισης",
        unsafe_allow_html=True,
    )

    vs_cols = [f"vs {idx_name}" for idx_name in selected_indices]

    def _vs_color(val):
        if pd.isna(val):
            return ""  # καμία σύγκριση υπάρχει εδώ — μένει χωρίς χρώμα
        pct = val * 100
        mag = abs(pct)
        if mag <= 0.3:
            return "color: #9ca3af"  # ουσιαστικά ίδιο με τον δείκτη
        if pct > 0:
            # καλύτερα από τον δείκτη — πράσινο, ένταση ανάλογη του μεγέθους
            if mag <= 1.5:
                return "background-color: #16653433; color: #86efac"
            elif mag <= 4:
                return "background-color: #16653488; color: #86efac; font-weight: 600"
            return "background-color: #166534cc; color: #ffffff; font-weight: 700"
        else:
            # χειρότερα από τον δείκτη — κόκκινο, ένταση ανάλογη του μεγέθους
            if mag <= 1.5:
                return "background-color: #7f1d1d33; color: #fca5a5"
            elif mag <= 4:
                return "background-color: #7f1d1d88; color: #fca5a5; font-weight: 600"
            return "background-color: #7f1d1dcc; color: #ffffff; font-weight: 700"

    def _flag_fmt(val):
        if pd.isna(val):
            return "—"
        return f"{val*100:+.2f}%"

    comparison_display = comparison.dropna(
        subset=[f"vs {idx_name}" for idx_name in selected_indices], how="all"
    )

    rows = []
    for _, r in comparison_display.iterrows():
        rows.append(
            [kind_cell(r["KIND"]), (stock_cell(r["Name"], r["Symbol"]), ""),
             (_flag_fmt(r["Change %"]), posneg_style(r["Change %"]))]
            + [(_flag_fmt(r[c]), _vs_color(r[c])) for c in vs_cols]
        )
    render_table(["KIND", "Name", "Change %"] + vs_cols, rows)

st.divider()


# ── SECTION 4: HEATMAP ───────────────────────────────────────────────────────
st.markdown("## 🌡️ Heatmap — Ημερήσιες μεταβολές")

# Φέρνουμε το KIND ΚΑΙ το Name από το watchlist (το watchlist.csv το
# συντηρείς εσύ χειροκίνητα και έχει πάντα σωστό, πλήρες όνομα για όλα τα
# σύμβολα — σε αντίθεση με το prices.csv, όπου το yfinance μερικές φορές
# δεν επιστρέφει Name κατά το pipeline run).
heatmap_source = prices_df.merge(
    watchlist_df[["Symbol", "KIND", "Name"]].rename(columns={"Name": "Name_watchlist"}),
    on="Symbol", how="left"
)
heatmap_source["KIND"] = heatmap_source["KIND"].fillna("Χωρίς KIND")
# Όταν λείπει το Name από το prices.csv, το συμπληρώνουμε από το
# watchlist (πάντα ενημερωμένο) — ΟΧΙ πια από το Symbol. Το Symbol μένει
# μόνο σαν απόλυτα τελευταίο fallback, στην απίθανη περίπτωση που λείπει
# και από τα δύο (π.χ. σύμβολο που δεν υπάρχει καν στο watchlist).
heatmap_source["Name"] = heatmap_source["Name"].fillna(heatmap_source["Name_watchlist"])
heatmap_source["Name"] = heatmap_source["Name"].fillna(heatmap_source["Symbol"])
heatmap_source = heatmap_source.drop(columns=["Name_watchlist"])
# Ένα όνομα ανά σύμβολο, για να μη σπάει η μετοχή σε δύο γραμμές
heatmap_source["Name"] = heatmap_source["Symbol"].map(merged.set_index("Symbol")["Name"]).fillna(heatmap_source["Name"])

kind_options = sorted(heatmap_source["KIND"].unique().tolist())
selected_kinds = checkbox_filter_popover("Φίλτρο KIND", kind_options, "heatmap_kind")

heatmap_source = heatmap_source[heatmap_source["KIND"].isin(selected_kinds)]

# Άμυνα: αν το prices.csv έχει (έστω παροδικά) δύο γραμμές για το ίδιο
# (Symbol, Date) — π.χ. το GitHub Actions pipeline έτρεξε δύο φορές την
# ίδια μέρα — κρατάμε την τελευταία, ώστε να μην σκάει το
# "cannot handle a non-unique multi-index!" παρακάτω στο pivot.insert.
heatmap_source = heatmap_source.drop_duplicates(subset=["Symbol", "Date"], keep="last")

pivot = heatmap_source.pivot_table(
    index=["KIND", "Name", "Symbol"],
    columns="Date",
    values="Change %",
    aggfunc="first"
)
pivot.columns = [d.strftime("%d/%m") for d in pivot.columns]
pivot = pivot.sort_index()

# Στήλη "Price" — τιμή Price στην πιο πρόσφατη ημερομηνία
last_price = (
    heatmap_source[heatmap_source["Date"] == last_date]
    .set_index(["KIND", "Name", "Symbol"])["Price"]
)
pivot.insert(0, "Price", last_price)
date_cols = [c for c in pivot.columns if c != "Price"]

# Στυλ heatmap
def color_cell(val):
    if pd.isna(val):
        return "background-color: #1a1a1a; color: #555"
    pct = val * 100
    if pct > 4:
        return "background-color: #166534; color: white"
    elif pct > 2:
        return "background-color: #15803d; color: white"
    elif pct > 0.5:
        return "background-color: #4ade80; color: #111"
    elif pct > -0.5:
        return "background-color: #374151; color: #ccc"
    elif pct > -2:
        return "background-color: #f87171; color: #111"
    elif pct > -4:
        return "background-color: #dc2626; color: white"
    else:
        return "background-color: #7f1d1d; color: white"

def fmt(val):
    if pd.isna(val):
        return "—"
    return f"{val*100:.2f}%"

def fmt_price(val):
    if pd.isna(val):
        return "—"
    return f"{val:.2f}"

rows = []
for (kind, name, symbol), r in pivot.iterrows():
    rows.append(
        [kind_cell(kind), (stock_cell(name, symbol), ""), (fmt_price(r["Price"]), "font-weight: 600")]
        + [(fmt(r[c]), color_cell(r[c])) for c in date_cols]
    )
render_table(["KIND", "Name", "Price"] + date_cols, rows, frozen=3)

st.caption("Πράσινο = άνοδος  |  Κόκκινο = πτώση  |  Σκούρο = έντονη κίνηση")

st.divider()


# ── SECTION 5: ΜΗΝΙΑΙΑ ΑΠΟΔΟΣΗ ────────────────────────────────────────────────
st.markdown("## 📅 Μηνιαία Απόδοση")

GREEK_MONTHS = {
    1: "Ιανουάριος", 2: "Φεβρουάριος", 3: "Μάρτιος", 4: "Απρίλιος",
    5: "Μάιος", 6: "Ιούνιος", 7: "Ιούλιος", 8: "Αύγουστος",
    9: "Σεπτέμβριος", 10: "Οκτώβριος", 11: "Νοέμβριος", 12: "Δεκέμβριος",
}

# Ίδια λογική Name/KIND fallback όπως στο heatmap παραπάνω — το
# watchlist.csv έχει πάντα σωστό/πλήρες KIND και Name, το prices.csv όχι
# πάντα (το yfinance μερικές φορές δεν επιστρέφει Name στο pipeline).
monthly_source = prices_df.merge(
    watchlist_df[["Symbol", "KIND", "Name"]].rename(columns={"Name": "Name_watchlist"}),
    on="Symbol", how="left"
)
monthly_source["KIND"] = monthly_source["KIND"].fillna("Χωρίς KIND")
monthly_source["Name"] = monthly_source["Name"].fillna(monthly_source["Name_watchlist"])
monthly_source["Name"] = monthly_source["Name"].fillna(monthly_source["Symbol"])
monthly_source = monthly_source.drop(columns=["Name_watchlist"])
monthly_source["Name"] = monthly_source["Symbol"].map(merged.set_index("Symbol")["Name"]).fillna(monthly_source["Name"])
# Άμυνα: ίδια σκέψη με το heatmap — αν υπάρξει (παροδικά) διπλή γραμμή
# για το ίδιο (Symbol, Date), κρατάμε την τελευταία.
monthly_source = monthly_source.drop_duplicates(subset=["Symbol", "Date"], keep="last")

monthly_kind_options = sorted(monthly_source["KIND"].unique().tolist())
selected_monthly_kinds = checkbox_filter_popover("Φίλτρο KIND", monthly_kind_options, "monthly_kind")

monthly_source = monthly_source[monthly_source["KIND"].isin(selected_monthly_kinds)]
monthly_source["MonthPeriod"] = monthly_source["Date"].dt.to_period("M")

# Για κάθε (σύμβολο, μήνα): % μεταβολή από την ΠΡΩΤΗ έως την ΤΕΛΕΥΤΑΙΑ
# καταγεγραμμένη τιμή μέσα σε εκείνο τον μήνα — ΟΧΙ άθροισμα των
# ημερήσιων Change %, που θα συσσώρευε σφάλμα στρογγυλοποίησης σε
# σχέση με την πραγματική compounded απόδοση. Για τον τρέχοντα (μη
# ολοκληρωμένο) μήνα, αυτό δείχνει απλά "μέχρι στιγμής".
monthly_source = monthly_source.sort_values("Date")
monthly_grouped = (
    monthly_source.groupby(["KIND", "Name", "Symbol", "MonthPeriod"])
    .agg(FirstPrice=("Price", "first"), LastPrice=("Price", "last"))
    .reset_index()
)
monthly_grouped["MonthReturn"] = (
    (monthly_grouped["LastPrice"] - monthly_grouped["FirstPrice"]) / monthly_grouped["FirstPrice"]
)

monthly_pivot = monthly_grouped.pivot_table(
    index=["KIND", "Name", "Symbol"],
    columns="MonthPeriod",
    values="MonthReturn",
    aggfunc="first",
)
monthly_pivot = monthly_pivot.sort_index()

# Ο τρέχων (μη ολοκληρωμένος ακόμα) μήνας παίρνει ετικέτα "μέχρι DD/MM"
# ώστε να είναι σαφές ότι δεν είναι το τελικό κλείσιμο του μήνα.
current_period = pd.Timestamp.now().to_period("M")
def _month_col_label(period):
    label = f"{GREEK_MONTHS[period.month]} {period.year}"
    if period == current_period:
        label += f" (μέχρι {last_date.strftime('%d/%m')})"
    return label
monthly_pivot.columns = [_month_col_label(p) for p in monthly_pivot.columns]

# Επαναχρησιμοποιούμε τα ίδια color_cell/fmt από το heatmap παραπάνω —
# ίδια κλίμακα χρωμάτων (%), οπότε δεν χρειάζεται ξεχωριστός ορισμός.
rows = []
for (kind, name, symbol), r in monthly_pivot.iterrows():
    rows.append(
        [kind_cell(kind), (stock_cell(name, symbol), "")]
        + [(fmt(v), color_cell(v)) for v in r]
    )
render_table(["KIND", "Name"] + list(monthly_pivot.columns), rows)
st.caption(
    "Πράσινο = θετική απόδοση μήνα  |  Κόκκινο = αρνητική  |  "
    "Ο τρέχων μήνας δείχνει την απόδοση μέχρι σήμερα, όχι το τελικό κλείσιμο"
)
