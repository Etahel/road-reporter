import json, shutil, subprocess, sys, time, traceback
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ewidencja_core as R
import ewidencja_gui as G
G.PROFILE_FILE = G.Path(__file__).parent / '_test_profile.json'
import ewidencja_core as _R; _R.PROFILE_FILE = G.PROFILE_FILE

s = Path(sys.argv[2]) / "odo"
shutil.rmtree(s, ignore_errors=True); s.mkdir()
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)
trip = lambda i, km: {"id": f"T-{i}", "name": f"Trip {i}", "length_km": km, "condition": "Good", "last_inspection": ""}

# 1. parse_km / fmt_km
check(R.parse_km("45230") == 45230 and R.parse_km("12,5") == 12.5 and R.parse_km(" 45 230.4 ") == 45230.4 and R.parse_km("") is None,
      "parse_km: int, comma decimal, spaces, empty")
for bad in ["abc", "-5", "nan", "inf", "1.2.3"]:
    try: R.parse_km(bad); check(False, f"parse_km rejects {bad!r}")
    except ValueError: check(True, f"parse_km rejects {bad!r}")
check(R.fmt_km(45230.0) == "45230" and R.fmt_km(12.5) == "12.5" and R.fmt_km(0.1 + 0.2) == "0.3", "fmt_km formatting")

# 2. Odometer chain
rows = [trip(1, 12), trip(2, 30.5), trip(3, 7.5)]
r = R.odometer_readings(45230, rows)
check(r == [(45230, 45242), (45242, 45272.5), (45272.5, 45280)], f"readings: {r}")
check(all(r[i][1] == r[i + 1][0] for i in range(len(r) - 1)), "each trip's end == next trip's start")
many = [trip(i, 0.1) for i in range(1000)]
r = R.odometer_readings(0, many)
check(abs(r[-1][1] - 100) < 1e-9 and R.fmt_km(r[-1][1]) == "100", "no float drift over 1000 x 0.1 km")
check(R.odometer_readings(100, []) == [], "no trips -> no readings")

# 3. start_odometer validation
for fields, ok in [({"start_odometer": "45230"}, True), ({"start_odometer": ""}, False), ({}, False), ({"start_odometer": "x"}, False)]:
    try: R.start_odometer(fields); got = True
    except ValueError: got = False
    check(got == ok, f"start_odometer({fields}) {'accepted' if ok else 'rejected'}")

# 4. PDF table structure: odometer column split, other columns spanned
R.register_fonts()
t = R.build_page_table(rows, R.odometer_readings(45230, rows), 1, 0.0, R.pdf_styles())
txt = lambda c: c.text if hasattr(c, "text") else c  # cells are Paragraphs
cells = [[txt(c) for c in row] for row in t._cellvalues]
O = R.ODO_COL
check(cells[0][O] == "Stan licznika – początek" and cells[1][O] == "Stan licznika – koniec", "header: odometer cell split into start/end (Polish)")
check([cells[2 + 2 * i][O] for i in range(3)] == ["45230", "45242", "45272,5"], "top cells = trip start readings (decimal comma)")
check([cells[3 + 2 * i][O] for i in range(3)] == ["45242", "45272,5", "45280"], "bottom cells = trip end readings")
check([cells[2 + 2 * i][4] for i in range(3)] == ["12", "30,5", "7,5"], "distance column = user values")
check([cells[2 + 2 * i][0] for i in range(3)] == ["1", "2", "3"], "entry numbers (Lp.) are sequential")
check([c[0] for c in cells[-3:]] == R.PAGE_SUMMARY and [c[4] for c in cells[-3:]] == ["50", "0", "50"], "page summary rows: this page / carried over / total")
spans = {(c[1], c[2]) for c in t._spanCmds} if hasattr(t, "_spanCmds") else set()
check(((0, 2), (0, 3)) in spans and ((O, 2), (O, 3)) not in spans, "other columns span both sub-rows; odometer column doesn't")
routes = [dict(r, route_from=f"Skąd {i}", route_to=f"Dokąd {i}") for i, r in enumerate(rows, 1)]
t2 = R.build_page_table(routes, R.odometer_readings(45230, routes), 1, 0.0, R.pdf_styles())
c2 = [[txt(c) for c in row] for row in t2._cellvalues]
RC = R.ROUTE_COL
check([c2[2][RC], c2[3][RC], c2[4][RC], c2[5][RC]] == ["Skąd 1", "Dokąd 1", "Skąd 2", "Dokąd 2"]
      and ((RC, 2), (RC, 3)) not in {(c[1], c[2]) for c in t2._spanCmds},
      "route cell split: 'from' on top, 'to' below (not spanned)")

# 5. Long log spanning pages builds (row pairs across page breaks)
R.generate_report(str(s / "long.pdf"), [trip(i, 10 + i % 7) for i in range(120)], {"start_odometer": "100000", "title": "Long log"})
check((s / "long.pdf").stat().st_size > 3000, "120-trip PDF (multiple pages) builds")
R.generate_report(str(s / "sample.pdf"), rows, {"start_odometer": "45230", "title": "Company car - November 2026", "inspector": "J. Kowalski"})
R.generate_report(str(s / "empty.pdf"), [], {"start_odometer": "45230"})
check((s / "empty.pdf").exists(), "PDF with no trips builds")

# 6. CLI
tbl = s / "cli.json"
R.save_table({"fields": {"start_odometer": ""}, "rows": rows}, tbl)
p = subprocess.run([sys.executable, str(Path(sys.argv[1]) / "ewidencja_core.py"), str(tbl), "-o", str(s / "cli.pdf")], capture_output=True, text=True)
check(p.returncode == 1 and "Nie podano stanu licznika" in p.stderr and not (s / "cli.pdf").exists(), f"CLI without start odometer: clear error ({p.stderr.strip()[:60]}...)")

# 7. GUI
G.STATE_FILE = s / "state.json"
G.load_config = lambda: {"places": ["A", "B"], "purpose": ["P"]}
R.DATA_FILE = G.DATA_FILE = (s / "default.json").resolve()
gtbl = s / "gui.json"
R.save_table({"fields": {}, "rows": [dict(x) for x in rows]}, gtbl)
G.save_state({"last_file": str(gtbl)})
errors = []
G.messagebox.showerror = lambda *a, **k: errors.append(a)
app = G.RoadReporterApp()
app.report_callback_exception = lambda *a: (traceback.print_exception(*a, file=sys.stdout), fails.append("exception"))
def pump(ms):
    end = time.time() + ms / 1000
    while time.time() < end: app.update()
pump(100)
vals = lambda i: app.tree.item(str(i), "values")
check(vals(0)[6:] == ("", "") and "uzupełnij stan licznika" in app.status.cget("text"), "no start odometer: readings blank, status warns")

# export blocked without start odometer (before file dialog)
asked = []
G.filedialog.asksaveasfilename = lambda **k: asked.append(k) or ""
app.export_pdf()
check(errors and "Nie podano" in errors[-1][1] and not asked, "export refused before asking for a file name")

# numeric-only entry for start odometer
entry = [w for w in app.field_widgets if str(w.cget("validate")) == "key"][0]
entry.focus_force(); pump(30)
entry.insert(0, "45a230")  # inserting text runs the key validation
check(app.field_vars["start_odometer"].get() == "", "start odometer entry rejects letters")
entry.insert(0, "45230"); pump(50)
check(app.field_vars["start_odometer"].get() == "45230", "start odometer entry accepts digits")
check(vals(0)[6:] == ("45230", "45242") and vals(2)[6:] == ("45272,5", "45280"), f"GUI columns update live: {vals(0)[6:]} .. {vals(2)[6:]}")
check("licznik 45230 → 45280" in app.status.cget("text") and "łącznie 50 km" in app.status.cget("text"), f"status: {app.status.cget('text')[:60]}")
pump(700)
check(json.loads(gtbl.read_text(encoding="utf-8"))["fields"]["start_odometer"] == "45230", "start odometer saved to table file")

# move rows
app.tree.selection_set("2"); app.move_row(-1)
check([r["id"] for r in app.rows] == ["T-1", "T-3", "T-2"] and app.tree.selection() == ("1",), "move up swaps and keeps selection")
check(vals(1)[6:] == ("45242", "45249,5") and vals(2)[6:] == ("45249,5", "45280"), "readings recalculated after reorder (decimal comma)")
check([r["id"] for r in json.loads(gtbl.read_text(encoding="utf-8"))["rows"]] == ["T-1", "T-3", "T-2"], "new order saved")
app.tree.selection_set("0"); app.move_row(-1)
check([r["id"] for r in app.rows] == ["T-1", "T-3", "T-2"], "move up on first row does nothing")
app.tree.selection_set("1"); app.move_row(1)
check([r["id"] for r in app.rows] == ["T-1", "T-2", "T-3"], "move down")

# row dialog: distance validation
def dialog_case(distance):
    out = {}
    def go():
        dlg = [w for w in app.winfo_children() if isinstance(w, G.RowDialog)][0]
        dlg.vars["date"].set("2026-11-03"); dlg.vars["route_from"].set("A"); dlg.vars["route_to"].set("B"); dlg.vars["purpose"].set("P"); dlg.vars["length_km"].set(distance)
        dlg.on_ok()
        if dlg.winfo_exists(): dlg.destroy()
    app.after(200, go)
    errors.clear()
    d = G.RowDialog(app, "Add row", choices=app.choices)
    return d.result, errors[:]
res, errs = dialog_case("0");    check(res is None and errs, "distance 0 rejected")
res, errs = dialog_case("");     check(res is None and errs, "empty distance rejected")
res, errs = dialog_case("12,5"); check(res and res["length_km"] == 12.5 and not errs, "distance '12,5' accepted as 12.5")
app.destroy()

sys.exit(1 if fails else 0)
