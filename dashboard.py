"""
Stock Dashboard v1.0
Τρέξε με: streamlit run dashboard.py
"""

import streamlit as st
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import pandas as pd
import base64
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

# Για την αλλαγή Target Price: GITHUB_TOKEN = "..." στο .streamlit/secrets.toml
WATCHLIST_API = "https://api.github.com/repos/Jondilinger/stocks-tracker/contents/watchlist.csv"
try:
    GITHUB_TOKEN = st.secrets.get("GITHUB_TOKEN", "")
except Exception:  # δεν υπάρχει καθόλου secrets.toml
    GITHUB_TOKEN = ""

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
    /* οι καρτέλες να μην κρύβονται κάτω από την πάνω μπάρα του Streamlit */
    .block-container, [data-testid="stMainBlockContainer"] { padding-top: 4rem !important; }
    .stTabs [data-baseweb="tab-list"], .stTabs [role="tablist"] { padding-top: 6px; }
    .stTabs [role="tab"] { min-height: 40px; line-height: 1.6; overflow: visible; }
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

# Σύρσιμο με το ποντίκι σε μια γραμμή -> άθροισμα (όπως στο Excel)
SUM_HTML = """
<style>
.stk td.pick { box-shadow: inset 0 0 0 2px #60a5fa; }
#sum { text-align: right; padding: 6px 4px; min-height: 20px; font-size: 0.9rem; }
</style>
<div id="sum">Σύρε με το ποντίκι πάνω σε ημέρες μιας μετοχής</div>
<script>
(() => {
  const tbody = document.querySelector(".stk tbody");
  const out = document.getElementById("sum");
  const FIRST = 3;  // οι 3 πρώτες στήλες είναι KIND, Name, Price
  let row = null, start = 0;
  function pick(end) {
    tbody.querySelectorAll(".pick").forEach(c => c.classList.remove("pick"));
    let sum = 0, total = 1, n = 0;
    for (let i = Math.min(start, end); i <= Math.max(start, end); i++) {
      const cell = row.cells[i];
      cell.classList.add("pick");
      const v = parseFloat(cell.textContent);
      if (isNaN(v)) continue;
      sum += v; total *= 1 + v / 100; n++;
    }
    const name = row.cells[1].querySelector(".nm").textContent;
    out.textContent = name + " | Ημέρες: " + n + " | Sum: " + sum.toFixed(2)
      + "% | Πραγματική μεταβολή: " + ((total - 1) * 100).toFixed(2) + "%";
  }
  tbody.addEventListener("mousedown", e => {
    const cell = e.target.closest("td");
    if (e.button !== 0 || !cell || cell.cellIndex < FIRST) return;
    e.preventDefault();  // να μη μαρκάρεται το κείμενο
    row = cell.parentNode; start = cell.cellIndex;
    pick(start);
  });
  tbody.addEventListener("mouseover", e => {
    const cell = e.target.closest("td");
    // μένουμε στη γραμμή από όπου ξεκίνησε το σύρσιμο
    if (e.buttons === 1 && row && cell && cell.cellIndex >= FIRST) pick(cell.cellIndex);
  });
  document.addEventListener("mouseup", () => { row = null; });
})();
</script>
"""

def render_table(headers, rows, frozen=2, drag_sum=False):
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
        f'<tbody>{body}</tbody></table></div>{TABLE_JS}<script>freeze({frozen});</script>'
        + (SUM_HTML if drag_sum else ""),
        height=min(540, 50 + 52 * len(rows)) + (40 if drag_sum else 0),
    )

def kind_cell(val):
    return ("" if pd.isna(val) else escape(str(val)), kind_style(val))


# ── ΠΙΝΑΚΑΣ ΜΕ ΚΛΙΚ ΣΕ ΜΕΤΟΧΗ + ΔΙΑΓΡΑΜΜΑ ───────────────────────────────────
# Component v2: σε αντίθεση με το st.iframe, μπορεί να στείλει το κλικ πίσω στην Python
CLICK_CSS = TABLE_CSS.replace("<style>", "").replace("</style>", "").replace("body {", ".stk-wrap {") + """
.stk tbody tr { cursor: pointer; }
.stk .sym2 { font-size: 0.75rem; color: #9ca3af; font-weight: 400; }
.stk tbody tr:hover td { filter: brightness(1.35); }
.stk tbody tr.sel td { box-shadow: inset 0 2px 0 #60a5fa, inset 0 -2px 0 #60a5fa; }
"""

CLICK_JS = """
export default function ({ data, parentElement, setStateValue }) {
  let box = parentElement.querySelector(".stk-box");
  if (!box) { box = document.createElement("div"); box.className = "stk-box"; parentElement.appendChild(box); }
  // ξαναχτίζεται μόνο όταν αλλάζουν τα δεδομένα, για να μένουν ταξινόμηση και scroll
  if (box._html !== data.html) { box.innerHTML = data.html; box._html = data.html; }

  const tbody = box.querySelector("tbody");
  const mark = sym => tbody.querySelectorAll("tr").forEach(
    r => r.classList.toggle("sel", r.querySelector(".sym").textContent === sym));
  mark(data.selected);
  tbody.onclick = e => {
    const row = e.target.closest("tr");
    if (!row) return;
    const sym = row.querySelector(".sym").textContent;
    mark(sym);
    setStateValue("symbol", sym);
  };

  box.querySelectorAll("th").forEach((th, i) => th.onclick = () => {
    const dir = th.dataset.dir === "asc" ? "desc" : "asc";
    box.querySelectorAll("th").forEach(h => delete h.dataset.dir);
    th.dataset.dir = dir;
    const val = r => {
      const d = r.cells[i].querySelector("[data-v]");
      return d ? d.dataset.v : (r.cells[i].querySelector(".nm") || r.cells[i]).textContent.trim();
    };
    const empty = v => v === "" || v === "—";
    const rows = Array.from(tbody.rows);
    const numeric = rows.every(r => empty(val(r)) || !isNaN(Number(val(r).replace("%", ""))));
    rows.sort((a, b) => {
      const x = val(a), y = val(b);
      if (empty(x) || empty(y)) return empty(x) - empty(y);
      const c = numeric ? parseFloat(x) - parseFloat(y) : x.localeCompare(y, "el");
      return dir === "asc" ? c : -c;
    });
    rows.forEach(r => tbody.appendChild(r));
  });
}
"""

click_table = st.components.v2.component("stock_table", css=CLICK_CSS, js=CLICK_JS)

# Κουμπιά περιόδου: ("intraday", period, interval) ή ("daily", πόσο πίσω) ή ("all",)
PERIODS = {
    "1 μέρα": ("intraday", "1d", "5m"), "5 μέρες": ("intraday", "5d", "30m"),
    "1 μήνας": ("daily", pd.DateOffset(months=1)), "6 μήνες": ("daily", pd.DateOffset(months=6)),
    "1 χρόνος": ("daily", pd.DateOffset(years=1)), "5 χρόνια": ("daily", pd.DateOffset(years=5)),
    "Όλα": ("all",),
}
CHART_INDICES = {"S&P 500": "^GSPC", "Nasdaq 100": "^NDX", "Dow Jones": "^DJI"}

def yahoo(symbol):
    return symbol.replace(".", "-")

@st.cache_data(ttl=300, show_spinner=False)
def load_history(symbol, period, interval):
    """(τιμές, όγκος, προηγούμενο κλείσιμο). Το τρίτο χρειάζεται μόνο στη 1 μέρα."""
    ticker = yf.Ticker(yahoo(symbol))
    history = ticker.history(period=period, interval=interval).dropna(subset=["Close"])
    previous = None
    if period == "1d" and not history.empty:
        daily = ticker.history(period="10d")["Close"].dropna()
        earlier = daily[[d.date() < history.index[-1].date() for d in daily.index]]
        previous = None if earlier.empty else float(earlier.iloc[-1])
    return history["Close"], history["Volume"], previous

def load_chart(symbol, label):
    spec = PERIODS[label]
    if spec[0] == "intraday":
        return load_history(symbol, spec[1], spec[2])
    if spec[0] == "all":
        return load_history(symbol, "max", "1mo")
    close, volume, _ = load_history(symbol, "max", "1d")
    if close.empty:
        return close, volume, None
    since = close.index[-1] - spec[1]
    return close[close.index >= since], volume[volume.index >= since], None

@st.cache_data(ttl=43200, show_spinner=False)
def load_earnings_dates(symbols):
    """Επόμενη ημερομηνία αποτελεσμάτων ανά μετοχή (None αν δεν τη δίνει το Yahoo)."""
    def one(symbol):
        try:
            dates = yf.Ticker(yahoo(symbol)).calendar.get("Earnings Date") or []
            future = sorted(d for d in dates if d >= date.today())
            return symbol, future[0] if future else None
        except Exception:
            return symbol, None
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(one, symbols))

def earnings_cell(day):
    """Ημερομηνία + πόσες μέρες μένουν. Κίτρινο όταν μένει έως μία εβδομάδα."""
    if day is None:
        return ("—", "")
    left = (day - date.today()).days
    html = f'<span data-v="{day.isoformat()}">{day:%d/%m/%Y}</span><div class="sym2">σε {left} μέρες</div>'
    return (html, "color: #f59e0b; font-weight: 600" if left <= 7 else "")

@st.cache_data(ttl=43200, show_spinner=False)
def load_info(symbol):
    return yf.Ticker(yahoo(symbol)).info

def core_loss(info):
    """True όταν η εταιρεία χάνει από την κανονική της δουλειά. Τότε τυχόν "κέρδη"
    είναι από λογιστικά/έκτακτα στοιχεία και το P/E παραπλανά."""
    operating = info.get("operatingMargins")
    return operating is not None and operating < 0

def inflated_profit(info):
    """True όταν τα καθαρά κέρδη ξεπερνούν αισθητά τα κέρδη από την κανονική δουλειά.
    Συνήθως μετά από φόρους συμβαίνει το αντίθετο, άρα υπάρχει κάτι έκτακτο."""
    net, operating = info.get("profitMargins"), info.get("operatingMargins")
    return net is not None and operating is not None and operating >= 0 and net > 0 and net > operating * 1.1

def pe_value(info):
    """P/E για εμφάνιση: "ζημίες", αριθμός, ή "αριθμός ⚠" όταν τον φουσκώνουν έκτακτα."""
    if core_loss(info):
        return "ζημίες"
    value = info.get("trailingPE")
    if value is not None and inflated_profit(info):
        return f"{value:.1f} ⚠"
    return value

@st.cache_data(ttl=43200, show_spinner=False)
def load_pe_ratios(symbols):
    def one(symbol):
        try:
            info = load_info(symbol)
            return symbol, pe_value(info)
        except Exception:
            return symbol, None
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(pool.map(one, symbols))

def pe_cell(value):
    if value is None:
        return ("—", "")
    if isinstance(value, str):
        return (value, "color: #f59e0b" if "⚠" in value else "color: #f87171")
    return (f"{value:.1f}", "")

@st.fragment(run_every=120)
def auto_refresh():
    """Ξανατρέχει το dashboard κάθε 2 λεπτά, για να ανανεώνεται η στήλη «Τώρα»."""
    if time.time() - st.session_state.get("last_run", 0) >= 115:
        st.rerun()

def money(value):
    if value is None:
        return "—"
    for size, unit in ((1e12, "τρισ."), (1e9, "δισ."), (1e6, "εκ.")):
        if abs(value) >= size:
            return f"{value / size:.2f} {unit} $"
    return f"{value:,.0f} $"

def show_fundamentals(symbol, last):
    st.markdown("**Βασικά οικονομικά**")
    try:
        info = load_info(symbol)
    except Exception as e:
        st.warning(f"Δεν φορτώθηκαν: {e}")
        return
    ratio = lambda v: "—" if v is None else "ζημίες" if v < 0 else f"{v:.1f}"
    margin, dividend = info.get("operatingMargins"), info.get("dividendRate")
    loses = core_loss(info)
    items = [
        ("Κεφαλαιοποίηση", money(info.get("marketCap")), "Αξία όλων των μετοχών μαζί."),
        ("P/E", pe_value(info) if isinstance(pe_value(info), str) else ratio(pe_value(info)), "Τιμή προς κέρδη ανά μετοχή του τελευταίου χρόνου."),
        ("P/E επόμενου έτους", ratio(info.get("forwardPE")), "Με τα κέρδη που ΠΡΟΒΛΕΠΟΥΝ οι αναλυτές."),
        ("Έσοδα 12μήνου", money(info.get("totalRevenue")), "Πωλήσεις των τελευταίων 12 μηνών."),
        ("Κέρδη/ζημίες 12μήνου", "ζημίες" if loses else money(info.get("netIncomeToCommon")), "Ό,τι μένει μετά από όλα τα έξοδα."),
        ("Λειτουργικό περιθώριο", "—" if margin is None else f"{margin:.1%}", "Πόσα μένουν από κάθε δολάριο εσόδων από την κανονική δουλειά. Αρνητικό = χάνει."),
        ("Μέρισμα (ετήσιο)", "—" if not dividend else f"{dividend / last:.2%}", "Ετήσιο μέρισμα ως ποσοστό της τιμής."),
    ]
    if inflated_profit(info):
        st.caption("⚠ Τα κέρδη είναι μεγαλύτερα από όσα βγάζει η κανονική δουλειά (έκτακτα στοιχεία). Το P/E βγαίνει παραπλανητικά χαμηλό.")
    columns = st.columns(3)
    for n, (label, value, text) in enumerate(items):
        columns[n % 3].metric(label, value, help=text)

def show_52_weeks(symbol):
    try:
        close = load_chart(symbol, "1 χρόνος")[0]
    except Exception:
        return
    if close.empty:
        return
    low, high, now = float(close.min()), float(close.max()), float(close.iloc[-1])
    position = 0 if high == low else (now - low) / (high - low) * 100
    st.markdown("**Εύρος 52 εβδομάδων** (με τιμές κλεισίματος)")
    st.markdown(
        '<div style="position:relative; height:8px; border-radius:4px; margin:6px 0; '
        'background:linear-gradient(90deg,#f87171,#eab308,#4ade80)">'
        f'<div style="position:absolute; left:calc({position:.1f}% - 2px); top:-4px; width:4px; height:16px; background:#fff"></div></div>'
        '<div style="display:flex; justify-content:space-between; font-size:0.85rem">'
        f'<span>Χαμηλό {low:.2f} $</span><span><b>Τώρα {now:.2f} $</b></span><span>Υψηλό {high:.2f} $</span></div>',
        unsafe_allow_html=True,
    )
    st.caption(f"{now / high - 1:+.1%} από το υψηλό  ·  {now / low - 1:+.1%} από το χαμηλό")

CHART_CSS = """
.ch { color: #fafafa; font-family: "Source Sans Pro", "Segoe UI", sans-serif; }
.ch svg { display: block; width: 100%; touch-action: pan-y; cursor: crosshair; user-select: none; }
.ch .info { min-height: 1.5em; font-size: 0.95rem; margin-bottom: 4px; }
.ch text { fill: #9ca3af; font-size: 11px; }
.ch .bar { display: flex; flex-direction: column; align-items: center; gap: 2px; margin-top: 4px; }
.ch .buttons button { background: none; border: 0; color: #9ca3af; font: inherit; font-size: 0.8rem;
    padding: 2px 8px; border-radius: 10px; cursor: pointer; }
.ch .buttons button.on { background: #374151; color: #fff; }
.ch input[type=range] { -webkit-appearance: none; appearance: none; width: 70%; height: 3px;
    background: #374151; border-radius: 2px; margin: 8px 0 2px; cursor: ew-resize; }
.ch input[type=range]::-webkit-slider-thumb { -webkit-appearance: none; width: 12px; height: 12px;
    border-radius: 50%; background: #9ca3af; }
.ch input[type=range]::-moz-range-thumb { width: 12px; height: 12px; border: 0; border-radius: 50%; background: #9ca3af; }
.ch .span { font-size: 0.75rem; color: #6b7280; }
"""

CHART_JS = """
export default function ({ data, parentElement, setStateValue }) {
  let box = parentElement.querySelector(".ch");
  if (!box) { box = document.createElement("div"); box.className = "ch"; parentElement.appendChild(box); }
  box.innerHTML = '<div class="info"></div><svg height="330"></svg><div class="bar"><div class="buttons"></div>'
    + '<input type="range" title="Σύρε για περισσότερο ή λιγότερο ιστορικό"><div class="span"></div></div>';
  const info = box.querySelector(".info"), svg = box.querySelector("svg");
  const total = data.labels.length, cmp = data.series.length > 1;
  // ό,τι φαίνεται είναι το "παράθυρο" από το start μέχρι σήμερα· η μπάρα αλλάζει μόνο το start
  let start = data.start, series, when, n, volume, overlays, lines, mean, vmax, VH, B;
  function slice() {
    when = data.labels.slice(start);
    n = when.length;
    series = data.series.map(s => ({ ...s, values: s.values.slice(start),
      base: (start === 0 && s.prev) ? s.prev : s.values[start] }));
    // στη σύγκριση οι μέσοι της κύριας μετοχής μετατρέπονται σε % από την ίδια αφετηρία
    overlays = data.overlays.map(o => ({ ...o, values: o.values.slice(start).map(
      v => v === null || !cmp ? v : (v / series[0].base - 1) * 100) }));
    volume = data.volume.slice(start);
    vmax = Math.max(0, ...volume); VH = vmax ? 60 : 0; B = 22 + VH;   // ο όγκος κάτω από τις τιμές
    mean = data.showMean ? series[0].values.reduce((a, b) => a + b, 0) / n : null;
    // στη σύγκριση η "δική μου τιμή" (της κύριας μετοχής) μετατρέπεται κι αυτή σε %
    lines = data.lines.map(l => cmp ? { ...l, value: (l.value / series[0].base - 1) * 100 } : l).concat(mean === null ? [] : [{ value: mean, color: "#e5e7eb", label: `Μ.Ο. ${mean.toFixed(2)} $` }]);
  }
  const tick = i => {
    const w = when[i];
    if (data.kind === "1d") return w.slice(-5);
    if (data.kind === "5d" || n <= 140) return w.slice(0, 5);
    return w.slice(3);
  };
  const H = 330, L = 56, R = 8, T = 8;
  let W = 0, x, y, from = null, to = null, dragging = false;

  const pct = (i, k) => (series[k].values[i] / series[k].base - 1) * 100;
  const val = (i, k) => cmp ? pct(i, k) : series[k].values[i];
  const sign = v => (v >= 0 ? "+" : "") + v.toFixed(2);
  const col = v => v >= 0 ? "#4ade80" : "#f87171";
  const line = (x1, y1, x2, y2, stroke, extra = "") =>
    `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${stroke}" ${extra}/>`;

  function draw() {
    W = svg.clientWidth || box.clientWidth || 600;
    let all = [];
    series.forEach((_, k) => { for (let i = 0; i < n; i++) all.push(val(i, k)); });
    lines.forEach(l => all.push(l.value));
    overlays.forEach(o => o.values.forEach(v => { if (v !== null) all.push(v); }));
    let lo = Math.min(...all), hi = Math.max(...all);
    const pad = (hi - lo) * 0.06 || 1; lo -= pad; hi += pad;
    x = i => L + (W - L - R) * i / Math.max(n - 1, 1);
    y = v => T + (H - T - B) * (hi - v) / (hi - lo);

    let out = "";
    for (let g = 0; g <= 4; g++) {
      const v = lo + (hi - lo) * g / 4;
      out += line(L, y(v), W - R, y(v), "#374151", 'stroke-width="0.6"');
      out += `<text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${v.toFixed(cmp ? 1 : 2)}${cmp ? "%" : ""}</text>`;
    }
    for (let t = 0; t < 5; t++) {
      const i = Math.round((n - 1) * t / 4), anchor = t === 0 ? "start" : t === 4 ? "end" : "middle";
      out += `<text x="${x(i)}" y="${H - 6}" text-anchor="${anchor}">${tick(i)}</text>`;
    }
    if (from !== null && to !== null && from !== to) {
      out += `<rect x="${Math.min(x(from), x(to))}" y="${T}" width="${Math.abs(x(to) - x(from))}" height="${H - T - B}" fill="#60a5fa" opacity="0.15"/>`;
    }
    if (vmax) {
      const bw = Math.max((W - L - R) / n * 0.7, 1);
      volume.forEach((v, i) => {
        const h = v / vmax * (VH - 8);
        out += `<rect class="vol" x="${x(i) - bw / 2}" y="${H - 22 - h}" width="${bw}" height="${h}" fill="#64748b" opacity="0.7"/>`;
      });
      out += `<text x="${L - 6}" y="${H - 22 - VH + 18}" text-anchor="end">Όγκος</text>`;
    }
    series.forEach((s, k) => {
      const pts = s.values.map((_, i) => `${x(i)},${y(val(i, k))}`).join(" ");
      out += `<polyline points="${pts}" fill="none" stroke="${s.color}" stroke-width="2"/>`;
    });
    overlays.forEach(o => {
      const pts = o.values.map((v, i) => v === null ? "" : `${x(i)},${y(v)}`).filter(Boolean).join(" ");
      out += `<polyline class="ma" points="${pts}" fill="none" stroke="${o.color}" stroke-width="1.3" stroke-dasharray="${o.dash}"/>`;
    });
    lines.forEach(l => {
      out += line(L, y(l.value), W - R, y(l.value), l.color, 'stroke-width="1.5" stroke-dasharray="6 4"');
      if (l.label) out += `<text x="${W - R - 4}" y="${y(l.value) - 5}" text-anchor="end" style="fill:${l.color}; font-weight:600">${l.label}</text>`;
    });
    [from, to].forEach(i => {
      if (i === null) return;
      out += line(x(i), T, x(i), H - B, "#9ca3af", 'stroke-width="1"');
      series.forEach((s, k) => { out += `<circle cx="${x(i)}" cy="${y(val(i, k))}" r="4" fill="${s.color}"/>`; });
    });
    svg.innerHTML = out;
    describe();
  }

  function describe() {
    if (from === null && to === null) {
      info.innerHTML = cmp
        ? series.map((s, k) => `<span style="color:${s.color}">● ${s.symbol} ${sign(pct(n - 1, k))}%</span>`).join(" &nbsp; ")
        : "";
      return;
    }
    if (from === null || from === to) {   // απλό πέρασμα με το ποντίκι
      const i = to;
      info.innerHTML = `${when[i]} &nbsp; ` + series.map((s, k) => cmp
        ? `<span style="color:${s.color}">${s.symbol} ${s.values[i].toFixed(2)} $ (${sign(pct(i, k))}%)</span>`
        : `<b>${s.values[i].toFixed(2)} $</b>`).join(" &nbsp; ")
        + (mean ? ` &nbsp; <span style="color:#9ca3af">(${sign((series[0].values[i] / mean - 1) * 100)}% από Μ.Ο.)</span>` : "")
        + (vmax ? ` &nbsp; <span style="color:#9ca3af">όγκος ${volume[i].toLocaleString("el-GR")}</span>` : "");
      return;
    }
    const a = Math.min(from, to), b = Math.max(from, to);   // πάντα από το παλιότερο στο νεότερο
    info.innerHTML = `${when[a]} → ${when[b]} &nbsp; ` + series.map(s => {
      const d = s.values[b] - s.values[a], p = d / s.values[a] * 100;
      return `<b style="color:${col(d)}">${cmp ? s.symbol + " " : ""}${sign(d)} $ (${sign(p)}%)</b>`;
    }).join(" &nbsp; ");
  }

  const index = e => {
    const r = svg.getBoundingClientRect();
    return Math.max(0, Math.min(n - 1, Math.round((e.clientX - r.left - L) / (W - L - R) * (n - 1))));
  };
  svg.onpointerdown = e => { dragging = true; svg.setPointerCapture(e.pointerId); from = to = index(e); draw(); };
  svg.onpointermove = e => {
    if (dragging) { to = index(e); draw(); }
    else if (from === null || from === to) { from = null; to = index(e); draw(); }
  };
  svg.onpointerup = () => { dragging = false; };
  svg.onpointerleave = () => { if (!dragging && (from === null || from === to)) { from = to = null; draw(); } };

  const observer = new ResizeObserver(() => { if (svg.clientWidth !== W) draw(); });
  observer.observe(box);

  const buttons = box.querySelector(".buttons"), range = box.querySelector("input"), span = box.querySelector(".span");
  data.periods.forEach(p => {
    const b = document.createElement("button");
    b.textContent = p;
    if (p === data.period && !data.custom) b.className = "on";
    b.onclick = () => setStateValue("view", { period: p, days: 0 });
    buttons.appendChild(b);
  });
  const describeSpan = () => { span.textContent = `${n} συνεδριάσεις · από ${when[0]}`; };
  if (data.slider && total > 10) {
    range.min = 10; range.max = total; range.value = total - start;
    range.oninput = () => {
      start = total - Number(range.value);
      from = to = null;
      slice(); draw(); describeSpan();
      buttons.querySelectorAll("button").forEach(b => b.className = "");
    };
    range.onchange = () => setStateValue("view", { period: data.period, days: Number(range.value) });
  } else {
    range.style.display = "none"; span.style.display = "none";
  }
  slice();
  describeSpan();
  draw();
  return () => observer.disconnect();
}
"""

price_chart = st.components.v2.component("price_chart", css=CHART_CSS, js=CHART_JS)

@st.cache_data(ttl=3600, show_spinner=False)
def load_moving_averages(symbol):
    """MA50 / MA200 από όλο το ημερήσιο ιστορικό, ώστε να βγαίνουν και στο 1Μ."""
    close = yf.Ticker(symbol.replace(".", "-")).history(period="max", interval="1d")["Close"].dropna()
    result = pd.DataFrame({n: close.rolling(n).mean() for n in (50, 200)})
    result.index = result.index.date
    return result

def draw_chart(symbol, names, target):
    st.markdown(f"**{names[symbol]}** · {symbol}")
    others = st.multiselect(
        "Σύγκριση με", [x for x in names if x != symbol], max_selections=4,
        format_func=lambda x: f"{names[x]} ({x})", key="compare",
        placeholder="Σύγκριση με άλλη εταιρεία…", label_visibility="collapsed",
    )
    others = [x for x in others if x != symbol]
    indices = st.multiselect(
        "Δείκτες", list(CHART_INDICES), key="chart_indices",
        placeholder="Σύγκριση με δείκτη…", label_visibility="collapsed",
    )
    view = (st.session_state.get("price_chart_view") or {}).get("view") or {}
    label, days = view.get("period", "1 μήνας"), view.get("days", 0)
    spec = PERIODS[label]
    intraday, daily = spec[0] == "intraday", spec[0] == "daily"
    names = {**names, **{CHART_INDICES[x]: x for x in indices}}
    others += [CHART_INDICES[x] for x in indices]
    short = {v: k for k, v in CHART_INDICES.items()}

    closes, previous, volumes = {}, {}, {}
    for sym in [symbol] + others:
        try:
            close, volume, prev = load_chart(sym, "5 χρόνια" if daily else label)
        except Exception as e:
            st.warning(f"{sym}: δεν φορτώθηκε το διάγραμμα ({e})")
            continue
        if close.empty:
            st.warning(f"{sym}: το Yahoo Finance δεν έδωσε δεδομένα για αυτή την περίοδο.")
        else:
            closes[sym], previous[sym], volumes[sym] = close, prev, volume
    if symbol not in closes:
        return

    # κοινός άξονας χρόνου: ξεκινάει από εκεί που έχουν όλες δεδομένα
    table = pd.concat(closes, axis=1).sort_index().ffill().dropna()
    if table.empty:
        st.warning("Οι εταιρείες δεν έχουν κοινό διάστημα σε αυτή την περίοδο.")
        return
    full = table   # όλο το ιστορικό που μπορεί να δείξει η μπάρα
    start = 0
    if daily:
        since = full.index[-1] - spec[1]
        start = max(len(full) - days, 0) if days else int((full.index < since).sum())
        table = full.iloc[start:]
    index = full.index.tz_convert("Europe/Athens") if intraday and full.index.tz else full.index
    bases = {x: previous[x] or float(table[x].iloc[0]) for x in table}
    last = float(table[symbol].iloc[-1])
    change = last / bases[symbol] - 1
    main_color = "#4ade80" if change >= 0 else "#f87171"
    palette = ["#60a5fa", "#f472b6", "#22d3ee", "#a3e635", "#fb923c"]
    compare = len(table.columns) > 1
    series = [
        {"symbol": short.get(x, x), "values": [float(v) for v in full[x]], "prev": previous[x],
         "color": palette[i % len(palette)] if compare else main_color}
        for i, x in enumerate(table.columns)
    ]
    if not compare:
        color = "#4ade80" if change >= 0 else "#f87171"
        st.markdown(
            f'<span style="font-size:1.8rem; font-weight:700">{last:.2f} $</span> '
            f'<span style="color:{color}; font-weight:600">{last - bases[symbol]:+.2f} ({change:+.2%})</span>',
            unsafe_allow_html=True,
        )

    lines, notes = [], []
    if not compare:
        low, high = table[symbol].min(), table[symbol].max()
        if pd.notna(target):
            if low * 0.8 <= target <= high * 1.2:
                lines.append({"value": float(target), "color": "#f59e0b"})
                notes.append(f"🟠 target {float(target):.2f} $")
            else:
                notes.append(f"🟠 target {float(target):.2f} $ ({float(target) / last - 1:+.0%}, εκτός διαγράμματος)")

    mean = None
    if not compare and st.toggle("⚪ Μέσος όρος περιόδου", key="show_mean"):
        mean = float(table[symbol].mean())
        notes.append(f"⚪ η τελευταία τιμή είναι {last / mean - 1:+.1%} από τον μέσο όρο")

    overlays = []
    if daily and st.toggle("📈 Κινητοί μέσοι 50 & 200 ημερών", key="show_ma"):
        try:
            averages = load_moving_averages(symbol).reindex(index.date)
        except Exception as e:
            st.warning(f"Δεν υπολογίστηκαν οι κινητοί μέσοι: {e}")
        else:
            for days, color in ((50, "#22d3ee"), (200, "#f472b6")):
                values = [None if pd.isna(v) else float(v) for v in averages[days]]
                if any(v is not None for v in values):
                    # στη σύγκριση τα χρώματα μοιάζουν με των εταιρειών: άλλα χρώματα και διακεκομμένη
                    if compare:
                        color = "#e5e7eb" if days == 50 else "#a78bfa"
                    overlays.append({"values": values, "color": color, "dash": "3 3" if compare else ""})
                    newest = next(v for v in reversed(values) if v is not None)
                    icon = ("⚪" if days == 50 else "🟣") if compare else ("🔵" if days == 50 else "🌸")
                    notes.append(f"{icon} MA{days}: {newest:.2f} $ (τιμή {last / newest - 1:+.1%})")
                else:
                    notes.append(f"MA{days}: δεν υπάρχει αρκετό ιστορικό")
    elif not daily:
        st.caption("Οι κινητοί μέσοι εμφανίζονται από 1 μήνα έως 5 χρόνια.")

    chart_area = st.container()
    temp = st.number_input(
        "🟣 Δική μου τιμή",
        min_value=0.0, value=None, format="%.2f", key=f"temp_{symbol}",
    )
    if temp:
        lines.append({"value": float(temp), "color": "#a855f7"})
        notes.append(f"🟣 {temp:.2f} $ ({temp / last - 1:+.1%} από την τιμή)")
    with chart_area:
        price_chart(
            data={
                "series": series, "labels": list(index.strftime("%d/%m %H:%M" if intraday else "%d/%m/%Y")),
                "start": start, "lines": lines, "overlays": overlays, "showMean": mean is not None,
                "volume": [] if compare else [float(v) for v in volumes[symbol].reindex(full.index).fillna(0)],
                "periods": list(PERIODS), "period": label, "custom": bool(days), "slider": daily,
                "kind": spec[1] if intraday else "",
            },
            key="price_chart_view",
            on_view_change=lambda: None,
        )
        if notes:
            st.caption("  ·  ".join(notes).replace("$", "\\$"))
        if compare:
            st.caption("Σύγκριση σε % από την αρχή της περιόδου. Τα target κρύβονται· η δική σου τιμή αφορά την κύρια μετοχή.")
    show_52_weeks(symbol)
    show_fundamentals(symbol, last)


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

def github_headers():
    return {"Authorization": f"Bearer {GITHUB_TOKEN}", "Accept": "application/vnd.github+json"}

def fetch_watchlist_file():
    """(κείμενο, sha) του watchlist.csv όπως είναι αυτή τη στιγμή στο GitHub."""
    r = requests.get(WATCHLIST_API, headers=github_headers(), timeout=15)
    r.raise_for_status()
    data = r.json()
    return base64.b64decode(data["content"]).decode("utf-8"), data["sha"]

def save_targets(changes):
    """changes: {symbol: νέο target ("" = χωρίς)}. Αλλάζει μόνο αυτή τη στήλη, με ένα commit."""
    text, sha = fetch_watchlist_file()
    lines = text.splitlines(keepends=True)
    header = [h.strip().lstrip("\ufeff") for h in lines[0].split(";")]
    sym_col, target_col = header.index("Symbol"), header.index("Target Price")
    pending = dict(changes)
    for i, line in enumerate(lines[1:], start=1):
        body = line.rstrip("\r\n")
        cells = body.split(";")
        if len(cells) == len(header) and cells[sym_col].strip() in pending:
            cells[target_col] = pending.pop(cells[sym_col].strip())
            lines[i] = ";".join(cells) + line[len(body):]
    if pending:
        raise ValueError(f"Δεν βρέθηκαν στο watchlist.csv: {', '.join(pending)}")
    payload = {
        "message": "Target: " + ", ".join(f"{s} {v or '-'}" for s, v in changes.items()),
        "content": base64.b64encode("".join(lines).encode("utf-8")).decode(),
        "sha": sha,
    }
    r = requests.put(WATCHLIST_API, headers=github_headers(), json=payload, timeout=15)
    r.raise_for_status()

@st.cache_data(ttl=300)
def load_watchlist():
    if GITHUB_TOKEN:
        # μέσω API: η αλλαγή φαίνεται αμέσως (το raw link αργεί έως 5 λεπτά)
        text = fetch_watchlist_file()[0]
    else:
        r = requests.get(WATCHLIST_URL, timeout=15)
        r.raise_for_status()
        text = r.content.decode("utf-8")
    df = pd.read_csv(StringIO(text.lstrip("\ufeff")), sep=";", decimal=",")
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

@st.cache_data(ttl=110, show_spinner=False)
def load_live_prices(symbols):
    """{symbol: (τωρινή τιμή, προηγούμενο κλείσιμο, ημερομηνία)} από το Yahoo."""
    def one(symbol):
        try:
            close = yf.Ticker(symbol.replace(".", "-")).history(period="5d")["Close"].dropna()
            if len(close) < 2:
                return symbol, None
            return symbol, (float(close.iloc[-1]), float(close.iloc[-2]), close.index[-1].date())
        except Exception:
            return symbol, None
    with ThreadPoolExecutor(max_workers=8) as pool:
        return {k: v for k, v in pool.map(one, symbols) if v}

@st.cache_data(ttl=110)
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
st.session_state["last_run"] = time.time()
auto_refresh()

last_date = prices_df["Date"].max()
latest_df = prices_df[prices_df["Date"] == last_date].copy()

# merge με watchlist
merged = latest_df.merge(
    watchlist_df[["Symbol", "KIND", "Target Price"]],
    on="Symbol", how="left"
)
merged["Target Price"] = pd.to_numeric(merged["Target Price"], errors="coerce")

# Price = τωρινή τιμή, Prev Close = το τελευταίο κλείσιμο πριν από αυτήν.
# Όποια μετοχή δεν απαντήσει το Yahoo, κρατάει τις τιμές του prices.csv.
live = load_live_prices(tuple(merged["Symbol"]))
for row, symbol in merged["Symbol"].items():
    if symbol in live:
        price, previous, _ = live[symbol]
        merged.loc[row, ["Price", "Prev Close", "Change %"]] = [price, previous, price / previous - 1]
# οι δείκτες συγκρίνονται για την ίδια ημέρα με τις μετοχές
session = max((v[2] for v in live.values()), default=last_date.date())
index_changes = load_index_changes(session)
if len(live) < len(merged):
    st.warning(f"Το Yahoo δεν απάντησε για {len(merged) - len(live)} μετοχές· δείχνουν το τελευταίο αποθηκευμένο κλείσιμο.")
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




# ── ΚΑΡΤΕΛΕΣ ─────────────────────────────────────────────────────────────────
NOTES = r"""
### 💰 Βασικά οικονομικά
*Σε όλα τα παραδείγματα φαντάσου ότι έχεις ένα περίπτερο.*

**Κεφαλαιοποίηση (Market Capitalization / Market Cap)**
Πόσο κοστίζουν όλες οι μετοχές μαζί (τιμή μετοχής × αριθμός μετοχών).
> Αν το περίπτερο έχει 1.000 μετοχές των 246 €, όλο αξίζει 246.000 €.

**Έσοδα 12μήνου (Revenue, TTM)**
Όλες οι πωλήσεις προϊόντων και υπηρεσιών των τελευταίων 4 τριμήνων, πριν τα έξοδα. Όχι πωλήσεις μετοχών.
> Μέσα στον χρόνο πούλησες πράγματα αξίας 100.000 €. Αυτά είναι τα έσοδα.

**Καθαρά κέρδη (Net Income)**
Ό,τι μένει μετά από όλα τα έξοδα και τους φόρους.
> Από τις 100.000 € πλήρωσες 90.000 € σε εμπόρευμα, ενοίκιο, μισθούς και φόρους. Σου μένουν 10.000 €.

**Λειτουργικό περιθώριο (Operating Margin)**
Πόσα μένουν από κάθε 100 € πωλήσεων από την κανονική δουλειά, πριν από τόκους και φόρους.
> Πουλάς 100 € και πληρώνεις 69 € για εμπόρευμα, ενοίκιο και μισθούς. Μένουν 31 €, άρα περιθώριο 31%. Αν πλήρωνες 120 €, το περιθώριο θα ήταν -20% (χάνεις).

**P/E – Τιμή προς κέρδη (Price-to-Earnings Ratio)**
Κεφαλαιοποίηση ÷ καθαρά κέρδη: πόσα πληρώνεις για 1 € ετήσιου κέρδους.
> Το περίπτερο βγάζει 10.000 € τον χρόνο και σου ζητούν 246.000 €. P/E = 24,6. Με σταθερά κέρδη θα έβγαζες τα λεφτά σου σε περίπου 24,6 χρόνια.

Ψηλό P/E σημαίνει μεγάλες προσδοκίες, όχι απαραίτητα «φούσκα». Χαμηλό δεν σημαίνει απαραίτητα «ευκαιρία».

**P/E επόμενου έτους (Forward P/E)**
Η σημερινή τιμή με τα κέρδη που προβλέπονται για του χρόνου.
> Η τιμή μένει 246.000 €, αλλά περιμένεις κέρδη 12.100 €. Forward P/E = 20,3. Μικρότερο από το σημερινό σημαίνει ότι περιμένουν αύξηση κερδών.

**Μέρισμα (Dividend / Dividend Yield)**
Χρήματα που δίνει η εταιρεία στους μετόχους, ως ποσοστό της τιμής τον χρόνο.
> Με μέρισμα 0,29%, αν έχεις μετοχές 1.000 € παίρνεις περίπου 2,90 € τον χρόνο, πριν τους φόρους.

### 🔎 Σύμβολα στο P/E
**ζημίες (Loss)**: χάνει από την κανονική της δουλειά.

**⚠ Έκτακτα κέρδη (One-off / Non-operating Gains)**: τα κέρδη φαίνονται φουσκωμένα, άρα το P/E βγαίνει πιο χαμηλό από το πραγματικό.
> Από τις πωλήσεις έχασες 5.000 €, αλλά ένα οικόπεδό σου εκτιμήθηκε 8.000 € ακριβότερα. Στα χαρτιά έχεις «κέρδος» 3.000 €, χωρίς να πάρεις λεφτά.

### 📈 Διάγραμμα
**Εύρος 52 εβδομάδων (52-Week Range)**
Η χαμηλότερη και η υψηλότερη τιμή του τελευταίου χρόνου.
> Χαμηλό 50 €, τώρα 60 €, υψηλό 100 €: είναι 40% κάτω από το υψηλό και 20% πάνω από το χαμηλό.

**Όγκος συναλλαγών (Trading Volume)**
Πόσες μετοχές άλλαξαν χέρια.
> Συνήθως αλλάζουν χέρια 1 εκ. μετοχές την ημέρα. Αν σήμερα άλλαξαν 5 εκ. με μεγάλη άνοδο, συμμετείχαν πολλοί, άρα η κίνηση έχει περισσότερο βάρος.

**Μέσος όρος περιόδου (Period Average)**
Σημείο αναφοράς, όχι σήμα αγοράς.
> Τρεις τιμές 8, 10 και 12 € έχουν μέσο όρο 10 €.

**Κινητός μέσος όρος MA50 / MA200 (Moving Average)**
Μέσος όρος των τελευταίων 50 ή 200 κλεισιμάτων, που υπολογίζεται ξανά κάθε μέρα. Τιμή πάνω από τον MA200 δείχνει ανοδική τάση.
> Στον MA50, κάθε μέρα μπαίνει το νέο κλείσιμο και βγαίνει το παλιότερο από τα 50.

**Χρυσός σταυρός / σταυρός θανάτου (Golden Cross / Death Cross)**
Ο MA50 περνά πάνω / κάτω από τον MA200. Είναι ενδείξεις με καθυστέρηση και συχνά βγαίνουν ψευδείς.

### 📌 Να θυμάμαι
- Συγκρίνω P/E και περιθώριο με 2–3 εταιρείες του ίδιου κλάδου (Peers) και με τα προηγούμενα χρόνια της ίδιας.
- Τα οικονομικά ενημερώνονται κάθε τρίμηνο (Quarterly Results), ενώ το P/E αλλάζει και με την τιμή.
- Στα αποτελέσματα (Earnings) μετράει αν βγήκαν καλύτερα ή χειρότερα από όσα περίμενε η αγορά.
- Κανένα νούμερο μόνο του δεν αρκεί για απόφαση.
"""

tab_data, tab_notes = st.tabs(["📊 Δεδομένα", "📚 Σημειώσεις"])

with tab_notes:
    st.markdown(NOTES)

with tab_data:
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


    # ── ALERTS (αριστερά) + ΣΥΓΚΡΙΣΗ ΜΕ ΔΕΙΚΤΕΣ (δεξιά) ──────────────────────
    col_alerts, col_indices = st.columns([4, 5], gap="large")

    with col_alerts:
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

    with col_indices:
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
    earnings = load_earnings_dates(tuple(merged["Symbol"]))
    pe_ratios = load_pe_ratios(tuple(merged["Symbol"]))
    for _, r in filtered.iterrows():
        below = pd.notna(r["Target Price"]) and r["Price"] < r["Target Price"]
        rows.append([
            kind_cell(r["KIND"]),
            (stock_cell(r["Name"], r["Symbol"]), ""),
            (num(r["Price"]), ""),
            (num(r["Prev Close"]), ""),
            (num(r["Change %"] * 100, "{:.2f}%"), posneg_style(r["Change %"])),
            (num(r["Target Price"]), "color: #4ade80; font-weight: 600" if below else ""),
            pe_cell(pe_ratios.get(r["Symbol"])),
            earnings_cell(earnings.get(r["Symbol"])),
        ])
    # Αριστερά ο πίνακας, δεξιά η αλλαγή target (κλειστή μέχρι να την πατήσεις)
    col_table, col_edit = st.columns([6, 5])
    with col_table:
        picked = st.session_state.get("wl_table", {}).get("symbol")
        if picked:
            st.session_state["chart_symbol"] = picked
        headers = ["KIND", "Name", "Price", "Prev Close", "Change %", "Target Price", "P/E", "Αποτελέσματα"]
        html = (
            '<div class="stk-wrap"><table class="stk"><thead><tr>'
            + "".join(f"<th>{h}</th>" for h in headers) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f'<td style="{css}">{c}</td>' for c, css in row) + "</tr>" for row in rows)
            + "</tbody></table></div>"
        )
        click_table(
            data={"html": html, "selected": st.session_state.get("chart_symbol")},
            key="wl_table",
            on_symbol_change=lambda: None,
        )

    with col_edit:
        selected = st.session_state.get("chart_symbol")
        if selected in set(merged["Symbol"]):
            names = dict(zip(merged["Symbol"], merged["Name"]))
            target = merged.loc[merged["Symbol"] == selected, "Target Price"].iloc[0]
            draw_chart(selected, names, pd.to_numeric(target, errors="coerce"))

        # ── ΑΛΛΑΓΗ TARGET PRICE ─────────────────────────────────────────────────────
        with st.expander("✏️ Αλλαγή Target Price"):
            if not GITHUB_TOKEN:
                st.info('Πρόσθεσε GITHUB_TOKEN = "..." στο .streamlit/secrets.toml για να αποθηκεύεις από εδώ.')
            else:
                prices = dict(zip(merged["Symbol"], merged["Price"]))
                table = watchlist_df[["KIND", "Name", "Symbol", "Target Price"]].copy()
                table["KIND"] = table["KIND"].fillna("")
                table["Target Price"] = pd.to_numeric(table["Target Price"], errors="coerce").astype(float)
                table.insert(3, "Price", table["Symbol"].map(prices))
                table = table.sort_values("Name").reset_index(drop=True)

                st.caption("Διπλό κλικ στο Target Price, γράψε την τιμή, Enter. Στο τέλος πάτα Αποθήκευση.")
                version = st.session_state.get("target_version", 0)
                edited = st.data_editor(
                    table.style.map(kind_style, subset=["KIND"]),
                    key=f"targets_{version}",
                    hide_index=True,
                    width="stretch",
                    num_rows="fixed",
                    disabled=["KIND", "Name", "Symbol", "Price"],
                    column_config={
                        "KIND": st.column_config.Column(width=60, alignment="center"),
                        "Name": st.column_config.Column(width="medium"),
                    "Symbol": st.column_config.Column(width=60),
                    "Price": st.column_config.NumberColumn(width=70, format="%.2f"),
                        "Target Price": st.column_config.NumberColumn(width=100, min_value=0.01, format="%.2f", alignment="center"),
                    },
                )
                if st.button("💾 Αποθήκευση"):
                    changes = {}
                    for sym, old, new in zip(table["Symbol"], table["Target Price"], edited["Target Price"]):
                        if pd.isna(new):
                            if not pd.isna(old):
                                changes[sym] = ""
                        elif pd.isna(old) or new != old:
                            changes[sym] = f"{new:.4f}".rstrip("0").rstrip(".").replace(".", ",")
                    if not changes:
                        st.info("Δεν άλλαξες κάποιο target.")
                    else:
                        try:
                            save_targets(changes)
                        except Exception as e:
                            st.error(f"Δεν αποθηκεύτηκε: {e}")
                        else:
                            load_watchlist.clear()
                            st.session_state["target_version"] = version + 1
                            st.rerun()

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
    # Πόσες ημέρες διαπραγμάτευσης φαίνονται (το ιστορικό δεν σβήνεται).
    # Για νέα επιλογή πρόσθεσε μια γραμμή: "κείμενο": αριθμός ημερών.
    HEATMAP_PERIODS = {
        "2 εβδομάδες": 10,
        "1 μήνας": 20,
        "1,5 μήνας": 30,
        "2 μήνες": 40,
        "3 μήνες": 60,
        "6 μήνες": 120,
        "Όλες": None,
    }
    period = st.radio(
        "Περίοδος", list(HEATMAP_PERIODS), index=1,
        horizontal=True, key="heatmap_period",
    )
    days = HEATMAP_PERIODS[period]
    if days:
        pivot = pivot.iloc[:, -days:]

    pivot.columns = [d.strftime("%d/%m") for d in pivot.columns]
    pivot = pivot.sort_index()

    # Στήλη "Price" — τιμή Price στην πιο πρόσφατη ημερομηνία
    last_price = (
        heatmap_source[heatmap_source["Date"] == last_date]
        .set_index(["KIND", "Name", "Symbol"])["Price"]
    )
    current = merged.set_index("Symbol")["Price"]
    symbols_in_pivot = last_price.index.get_level_values("Symbol")
    last_price = pd.Series(current.reindex(symbols_in_pivot).values, index=last_price.index).fillna(last_price)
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
    render_table(["KIND", "Name", "Price"] + date_cols, rows, frozen=3, drag_sum=True)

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

    # Για κάθε (σύμβολο, μήνα): % μεταβολή από το τελευταίο κλείσιμο του
    # ΠΡΟΗΓΟΥΜΕΝΟΥ μήνα έως το τελευταίο του μήνα. Στον πρώτο μήνα των
    # δεδομένων δεν υπάρχει προηγούμενος, οπότε μετράει από την πρώτη τιμή.
    monthly_source = monthly_source.sort_values("Date")
    monthly_grouped = (
        monthly_source.groupby(["KIND", "Name", "Symbol", "MonthPeriod"])
        .agg(FirstPrice=("Price", "first"), LastPrice=("Price", "last"))
        .reset_index()
        .sort_values(["Symbol", "MonthPeriod"])
    )
    base_price = (
        monthly_grouped.groupby("Symbol")["LastPrice"].shift(1)
        .fillna(monthly_grouped["FirstPrice"])
    )
    monthly_grouped["MonthReturn"] = (monthly_grouped["LastPrice"] - base_price) / base_price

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
