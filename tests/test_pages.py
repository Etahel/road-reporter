import math, re, shutil, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ewidencja_core as R
import pdftext

s = Path(sys.argv[2]) / "pages"
shutil.rmtree(s, ignore_errors=True); s.mkdir()
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

PROFILE = {"driver": "Jan Kowalski", "company": "JK", "nip": "5260001234", "registration": "WE 7777A", "vehicle": "Toyota"}
FIELDS = {"start_odometer": "10000", "period_from": "2026-01-01", "period_to": "2026-12-31"}

def pages_text(pdf):
    return [t.replace("\n", " ") for t in pdftext.pages(pdf)]

def summary(text):
    """(page km, carried, total) read from a page's summary rows."""
    nums = []
    for label in R.PAGE_SUMMARY:
        m = re.search(re.escape(label) + r"\s+([\d,]+)", text)
        nums.append(float(m.group(1).replace(",", ".")) if m else None)
    return nums

def trip(i, km, long=False):
    route = "Bardzo długi adres ul. Wielopoziomowa 123/45, budynek C, wejście od podwórza, Warszawa" if long else "Biuro"
    return {"date": f"2026-{1 + i % 12:02d}-{1 + i % 28:02d}", "route_from": route, "route_to": "Klient",
            "purpose": "Spotkanie" if not long else "Spotkanie handlowe z kontrahentem w sprawie umowy ramowej",
            "length_km": km}

def run_case(name, rows):
    pdf = s / f"{name}.pdf"
    n_pages = R.generate_report(str(pdf), rows, FIELDS, PROFILE)
    texts = pages_text(pdf)
    return n_pages, texts

check(R.plural(1, "a", "b", "c") == "a" and R.plural(3, "a", "b", "c") == "b" and R.plural(12, "a", "b", "c") == "c"
      and R.plural(22, "a", "b", "c") == "b" and R.plural(5, "a", "b", "c") == "c", "Polish plural forms")

from datetime import date
check(R.closing_month({"period_to": "2026-11-30"}, []) == date(2026, 11, 30), "closing month: from 'Okres do'")
check(R.closing_month({}, [{"date": "2026-10-03"}, {"date": "zła"}, {"date": "2026-10-28"}, {"date": ""}]) == date(2026, 10, 28),
      "closing month: no 'Okres do' -> latest valid trip date")
check(R.closing_month({}, []) is None, "closing month: nothing known -> None (blanks to fill by hand)")
for fields, rows, expected, why in [
    ({"title": "Ewidencja – listopad 2026"}, [], "Ewidencja – listopad 2026.pdf", "title used as is, Polish letters kept"),
    ({"title": '  Auto: WX/12345  "nowe" ?* '}, [], "Auto- WX-12345 -nowe- --.pdf", "characters Windows forbids replaced"),
    ({"title": "", "period_to": "2026-11-30"}, [], "Ewidencja przebiegu pojazdu – listopad 2026.pdf", "no title: default + month of 'Okres do'"),
    ({"title": ""}, [{"date": "2026-02-10"}], "Ewidencja przebiegu pojazdu – luty 2026.pdf", "no title/period: month of the last trip"),
    ({"title": "", "period_to": "zła data"}, [], "Ewidencja przebiegu pojazdu.pdf", "invalid period: just the default title"),
    ({"title": "..."}, [], "Ewidencja przebiegu pojazdu.pdf", "title that is only dots: default title"),
    ({"title": "x" * 300}, [], "x" * 120 + ".pdf", "very long title shortened"),
]:
    got = R.pdf_file_name(fields, rows)
    check(got == expected, f"PDF file name: {why} -> {got!r}")
check(len(R.COL_WIDTHS) == 7 and abs(sum(R.COL_WIDTHS) - 18) < 1e-9, "table has 7 columns ('Podpis' removed), 18 cm wide")

if not pdftext.AVAILABLE:
    # Without PyMuPDF we can't read pages back; only check the page count is plausible.
    n = R.generate_report(str(s / "basic.pdf"), [trip(i, 10) for i in range(100)], FIELDS, PROFILE)
    check(n >= math.ceil(100 / R.MAX_TRIPS_PER_PAGE), f"100 trips -> at least {math.ceil(100 / R.MAX_TRIPS_PER_PAGE)} pages ({n})")
    print(pdftext.SKIP_MESSAGE)
    sys.exit(1 if fails else 0)

for name, rows in [("short", [trip(i, 10 + i % 9 + 0.5 * (i % 2)) for i in range(100)]),
                   ("long", [trip(i, 25.5, long=(i % 3 == 0)) for i in range(40)]),
                   ("alllong", [trip(i, 33.3, long=True) for i in range(30)]),
                   ("exact15", [trip(i, 10) for i in range(15)]),
                   ("empty", [])]:
    n_pages, texts = run_case(name, rows)
    check(n_pages == len(texts), f"[{name}] generate_report returns real page count ({n_pages})")
    total = round(sum(r["length_km"] for r in rows), 3)
    carried_expected, seen_numbers, ok_pages = 0.0, [], True
    for p, text in enumerate(texts, 1):
        nums = [int(x) for x in re.findall(r"(?<!\d)(\d{1,3}) (?=\d\d\.\d\d\.2026)", text)]  # "Lp." before the date
        page_km_expected = round(sum(r["length_km"] for r in rows if rows.index(r) + 1 in nums), 3) if nums else 0.0
        page_km, carried, page_total = summary(text)
        good = (f"Strona {p} z {len(texts)}" in text and text.count("Lp.") == 1 and len(nums) <= R.MAX_TRIPS_PER_PAGE
                and page_km == page_km_expected and carried == carried_expected
                and page_total == round(carried_expected + page_km_expected, 3))
        if not good:
            ok_pages = False
            print(f"   page {p}: trips {nums[:3]}..{nums[-3:] if nums else ''} summary={page_km, carried, page_total} "
                  f"expected={page_km_expected, carried_expected}")
        seen_numbers += nums
        carried_expected = round(carried_expected + page_km_expected, 3)
    check(ok_pages, f"[{name}] every page: own header, ≤{R.MAX_TRIPS_PER_PAGE} trips, footer 'Strona N z M', correct sums")
    check(seen_numbers == list(range(1, len(rows) + 1)), f"[{name}] each trip on exactly one page, in order")
    check(summary(texts[-1])[2] == total, f"[{name}] last page 'Razem' = total of all trips ({total})")
    check(all(t.count("Podpis podatnika") == 1 for t in texts), f"[{name}] signature line on every page")
    if name == "short":
        counts = [len(re.findall(r"(?<!\d)(\d{1,3}) (?=\d\d\.\d\d\.2026)", t)) for t in texts]
        check(all(c == R.MAX_TRIPS_PER_PAGE for c in counts[1:-1]) and counts[0] <= R.MAX_TRIPS_PER_PAGE,
              f"[short] one-line trips: pages after the first (which also has the header) filled to the limit: {counts}")
    if name == "alllong":
        counts = [len(re.findall(r"(?<!\d)(\d{1,3}) (?=\d\d\.\d\d\.2026)", t)) for t in texts]
        check(max(counts) < R.MAX_TRIPS_PER_PAGE and counts[0] < max(counts),
              f"[alllong] wrapping texts -> fewer trips per page, page 1 fewest (header): {counts}")
    end = R.fmt_km_pl(R.odometer_readings(10000, rows)[-1][1] if rows else 10000)
    check(all(f"Stan licznika {end} km na koniec miesiąca grudzień roku 2026" in t for t in texts),
          f"[{name}] footer on every page: end-of-month odometer, month/year from 'Okres do'")
    check(all(f"Nr rej. WE 7777A · Strona {p} z {len(texts)}" in t for p, t in enumerate(texts, 1))
          and all(R.DEFAULT_TITLE not in t for t in texts[1:]),
          f"[{name}] one footer: registration + page number, no repeated title (the month appears once)")
    if name == "empty":
        check(n_pages == 1 and summary(texts[0]) == [0.0, 0.0, 0.0], "[empty] one page, zero sums")

sys.exit(1 if fails else 0)
