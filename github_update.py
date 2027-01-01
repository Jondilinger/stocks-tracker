"""
Τρέχει μέσα στο GitHub Actions. Σε κάθε εκτέλεση ξανακατεβάζει όλο το ιστορικό
από την START_DATE και ξαναγράφει το prices.csv, ώστε κάθε λάθος να διορθώνεται.

- Γράφονται μόνο ΚΛΕΙΣΜΕΝΕΣ συνεδριάσεις (ποτέ η σημερινή πριν κλείσει η αγορά).
- auto_adjust=False: οι τιμές δεν αλλάζουν αναδρομικά μετά από κάθε μέρισμα.
- Αν μια μετοχή αποτύχει, κρατάει τις παλιές της γραμμές.
"""

import csv
import os
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

SYMBOLS = [
    "BRLT", "UEC", "SMR", "QBTS", "RGTI", "IONQ", "O", "NBIS", "OKLO", "CCJ",
    "ANET", "NVDA", "AMD", "ABBV", "AAPL", "TSM", "GOOGL", "V", "MSFT", "META",
    "BABA", "AMZN", "ASML", "ASTS", "BRK.B", "ENS", "INTC", "MRVL", "MELI",
    "PLTR", "ANT", "PEP", "SOFI", "TSLA", "KO", "UNH",
]

CSV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prices.csv")
FIELDS = ["Date", "Symbol", "Name", "Price", "Prev Close", "Change %"]
START_DATE = datetime(2026, 6, 30).date()   # πρώτη ημέρα του αρχείου σου

RETRY_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 5


def last_closed_day(now=None):
    """Τελευταία ημέρα (ώρα Νέας Υόρκης) της οποίας το κλείσιμο είναι οριστικό."""
    now = now or datetime.now(ZoneInfo("America/New_York"))
    # η αγορά κλείνει 16:00, αφήνουμε περιθώριο μέχρι τις 17:00
    return now.date() if now.hour >= 17 else now.date() - timedelta(days=1)


def to_date(text):
    return datetime.strptime(text, "%d/%m/%Y").date()


def differs(old_text, new_value):
    """True αν η παλιά τιμή λείπει, δεν διαβάζεται ή διαφέρει από τη νέα."""
    try:
        return abs(float(old_text) - new_value) > 0.005
    except (TypeError, ValueError):
        return True


def load_rows():
    if not os.path.exists(CSV_PATH):
        return []
    with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def fetch_history(ticker):
    """Κλεισίματα λίγο πριν την START_DATE (για το Prev Close) έως σήμερα."""
    last_error = None
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        try:
            t = yf.Ticker(ticker)
            start = START_DATE - timedelta(days=10)
            close = t.history(start=start.isoformat(), auto_adjust=False)["Close"].dropna()
            if len(close) >= 2:
                return t, close
            last_error = "ανεπαρκή δεδομένα"
        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"
        if attempt < RETRY_ATTEMPTS:
            time.sleep(RETRY_DELAY_SECONDS)
    raise RuntimeError(last_error)


def fetch_name(t):
    try:
        return t.info.get("shortName", "") or ""
    except Exception:
        return ""


def main():
    cutoff = last_closed_day()
    # ό,τι έχει γραφτεί για ημέρα που δεν έχει κλείσει ακόμα, πετιέται
    rows = {(r["Date"], r["Symbol"]): r for r in load_rows() if to_date(r["Date"]) <= cutoff}
    names = {r["Symbol"]: r["Name"] for r in rows.values() if r["Name"]}
    skipped, changed = [], 0

    for sym in SYMBOLS:
        try:
            t, close = fetch_history(sym.replace(".", "-"))
        except Exception as e:
            print(f"Σφάλμα στο {sym}: {e}")
            skipped.append(sym)
            continue

        name = names.get(sym) or fetch_name(t)
        previous = close.shift(1)
        for idx in close.index:
            day = idx.date()
            if not (START_DATE <= day <= cutoff) or pd.isna(previous[idx]):
                continue
            price, prev = round(float(close[idx]), 4), round(float(previous[idx]), 4)
            row = {
                "Date": day.strftime("%d/%m/%Y"), "Symbol": sym, "Name": name,
                "Price": price, "Prev Close": prev,
                "Change %": round((price - prev) / prev, 6),
            }
            key = (row["Date"], sym)
            old = rows.get(key)
            if old is None or differs(old["Price"], price) or differs(old["Prev Close"], prev):
                changed += 1
            rows[key] = row

    ordered = sorted(rows.values(), key=lambda r: (to_date(r["Date"]), r["Symbol"]))
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(ordered)
    print(f"Νέες ή διορθωμένες γραμμές: {changed}. Σύνολο: {len(ordered)}.")
    if skipped:
        print(f"⚠️  Δεν ενημερώθηκαν (κρατήθηκαν τα παλιά): {', '.join(skipped)}")


if __name__ == "__main__":
    main()
