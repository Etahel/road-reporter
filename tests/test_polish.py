import json, shutil, sys, time, traceback
from datetime import date
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ewidencja_core as R
import ewidencja_gui as G
import fixtures
import pdftext
G.PROFILE_FILE = G.Path(__file__).parent / '_test_profile.json'
import ewidencja_core as _R; _R.PROFILE_FILE = G.PROFILE_FILE

s = Path(sys.argv[2]) / "polish"
shutil.rmtree(s, ignore_errors=True); s.mkdir()
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

# 1. Dates
check(R.parse_date("2026-11-03") == date(2026, 11, 3) and R.parse_date("3.11.2026") == date(2026, 11, 3)
      and R.parse_date("03.11.2026") == date(2026, 11, 3) and R.parse_date("") is None, "parse_date: ISO, D.M.YYYY, DD.MM.YYYY, empty")
for bad in ["2026-13-01", "31.02.2026", "yesterday", "2026/11/03"]:
    try: R.parse_date(bad); check(False, f"parse_date rejects {bad!r}")
    except ValueError: check(True, f"parse_date rejects {bad!r}")
check(R.fmt_date_pl("2026-11-03") == "03.11.2026" and R.fmt_date_pl("") == "" and R.fmt_date_pl("junk") == "junk", "fmt_date_pl")
check(R.fmt_km_pl(45272.5) == "45272,5" and R.fmt_km_pl(45230) == "45230", "fmt_km_pl uses decimal comma")

# 2. A fresh default log is empty, with all table fields present
real = R.DATA_FILE
R.DATA_FILE = (s / "default.json").resolve()
t = R.load_table(s / "default.json")
R.DATA_FILE = real
check(t["rows"] == [] and set(t["fields"]) == set(dict(R.TABLE_FIELDS)) and not any(t["fields"].values()),
      "fresh default log: no trips, all table fields present and empty")

# 3. Old road rows still load (new fields default to empty, old keys kept)
old = s / "old.json"
old.write_text(json.dumps([{"id": "R-1", "name": "Main St", "length_km": 4.2, "condition": "Good"}]), encoding="utf-8")
r = R.load_table(old)["rows"][0]
check(r["date"] == "" and "driver" not in r and r["name"] == "Main St", "old rows load: new fields empty, old keys kept")

# 4. PDF validation
rows = [dict(x) for x in fixtures.SAMPLE_TRIPS]
for fields, msg in [({"start_odometer": "1", "period_from": "zly"}, "invalid period date"),
                    ({"start_odometer": "1", "period_from": "2026-12-01", "period_to": "2026-11-01"}, "period from after to")]:
    try: R.generate_report(str(s / "x.pdf"), rows, fields); check(False, f"PDF refused: {msg}")
    except ValueError: check(not (s / "x.pdf").exists(), f"PDF refused: {msg}")

# 5. PDF content: Polish text extracted from the real PDF
PROFILE = {"driver": "Anna Wiśniewska", "company": "Przykładowa Firma Sp. z o.o.", "nip": "1234567890", "registration": "WX 12345", "vehicle": "Škoda Octavia"}
pdf = s / "pl.pdf"
R.generate_report(str(pdf), rows, dict(fixtures.SAMPLE_FIELDS, title="Zażółć gęślą jaźń"), PROFILE)
if pdftext.AVAILABLE:
    text = pdftext.first_page(pdf).replace("\n", " ")  # narrow cells wrap names
    for needle in ["Numer rejestracyjny pojazdu", "WX 12345", "Okres prowadzenia ewidencji",
                   "01.11.2026 – 30.11.2026", "Stan licznika na koniec okresu", "45522,5 km", "Liczba km przejechanych w okresie",
                   "292,5 km", "Zażółć gęślą jaźń", "ul. Piotrkowska 10, 90-001 Łódź", "Anna Wiśniewska", "Podpis podatnika", "Razem", "Lp."]:
        check(needle in text, f"PDF text contains {needle!r}")
    check("Uwagi" not in text, "no 'Uwagi' in the PDF header")
    fonts = pdftext.fonts(pdf)
    check(fonts and not any("Helvetica" in f for f in fonts), f"only the embedded TrueType font is used, no Helvetica: {fonts}")
else:
    print(pdftext.SKIP_MESSAGE)

# 6. No usable font -> clear error
saved_candidates, R.FONT_CANDIDATES, R._font_file = R.FONT_CANDIDATES, [], None
try: R.register_fonts(); check(False, "missing font gives clear error")
except RuntimeError as e: check("fonts" in str(e), "missing font gives clear error mentioning the fonts folder")
R.FONT_CANDIDATES = saved_candidates

# 7. GUI
G.STATE_FILE = s / "state.json"
R.DATA_FILE = G.DATA_FILE = (s / "default.json").resolve()
tbl = s / "gui.json"
R.save_table({"fields": {"start_odometer": "1000"}, "rows": [
    {"date": "2026-11-10", "route_from": "A", "route_to": "B", "purpose": "P", "length_km": 10.0, "driver": "Jan Kowalski"},
    {"date": "2026-11-02", "route_from": "C", "route_to": "D", "purpose": "P", "length_km": 20.0, "driver": "Anna Nowak", "extra": "keep"},
    {"date": "bad", "route_from": "E", "route_to": "F", "purpose": "P", "length_km": 5.0, "driver": "X"},
    {"date": "2026-11-02", "route_from": "G", "route_to": "H", "purpose": "P", "length_km": 1.0, "driver": "Y"},
]}, tbl)
G.save_state({"last_file": str(tbl)})
G.load_config = lambda: {"places": ["Warszawa", "Łódź"], "purpose": ["Spotkanie"]}
errors = []
G.messagebox.showerror = lambda *a, **k: errors.append(a[1])
app = G.RoadReporterApp()
app.report_callback_exception = lambda *a: (traceback.print_exception(*a, file=sys.stdout), fails.append("exception"))
check(app.tree.item("0", "values")[0] == "1" and app.tree.item("3", "values")[0] == "4", "No. column numbers trips")

app.sort_by_date()
check([r["route_from"] for r in app.rows] == ["C", "G", "A", "E"], f"sort by date: stable, bad dates last: {[r['route_from'] for r in app.rows]}")
check([r["route_from"] for r in json.loads(tbl.read_text(encoding="utf-8"))["rows"]] == ["C", "G", "A", "E"], "sorted order saved")

def dialog(action, row=None, defaults=None, title="Add trip"):
    box = {}
    def go():
        dlg = [w for w in app.winfo_children() if isinstance(w, G.RowDialog)][0]
        box["initial"] = {k: v.get() for k, v in dlg.vars.items()}
        action(dlg)
        if dlg.winfo_exists(): dlg.destroy()
    app.after(200, go)
    errors.clear()
    d = G.RowDialog(app, title, row, choices=app.choices, defaults=defaults)
    return d.result, box, errors[:]

def fill(**over):
    def act(dlg):
        vals = {"date": "5.11.2026", "route_from": "Warszawa", "route_to": "Łódź", "purpose": "Spotkanie", "length_km": "135"}
        vals.update(over)
        for k, v in vals.items(): dlg.vars[k].set(v)
        dlg.on_ok()
    return act

res, box, errs = dialog(fill())
check(res and res["date"] == "2026-11-05" and res["length_km"] == 135.0 and res["route_to"] == "Łódź", "date DD.MM.YYYY normalised to ISO")
res, box, errs = dialog(fill(purpose="", route_to=""))
check(res is None and errs and "Cel wyjazdu" in errs[0] and "Dokąd" in errs[0], f"missing fields listed: {errs[:1]}")
res, box, errs = dialog(fill(date="31.02.2026"))
check(res is None and errs and "data" in errs[0], "invalid date rejected")

# add_row defaults: today (driver comes from the profile)
captured = {}
real_dialog = G.RowDialog
G.RowDialog = lambda parent, title, row=None, choices=None, defaults=None, add_value=None: captured.update(defaults=defaults) or type("D", (), {"result": None})()
app.add_row()
G.RowDialog = real_dialog
check(captured["defaults"] == {"date": date.today().isoformat()}, f"new trip defaults: {captured['defaults']}")

# edit keeps extra keys from the file
app.tree.selection_set("0")
G.RowDialog = lambda parent, title, row=None, choices=None, defaults=None, add_value=None: type("D", (), {"result": dict({k: row[k] for k, _ in R.ROW_FIELDS}, purpose="Changed")})()
app.edit_row()
G.RowDialog = real_dialog
saved0 = json.loads(tbl.read_text(encoding="utf-8"))["rows"][0]
check(saved0["purpose"] == "Changed" and saved0.get("extra") == "keep", "editing a trip keeps unknown keys stored in the file")
app.destroy()

sys.exit(1 if fails else 0)
