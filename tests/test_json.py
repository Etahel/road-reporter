import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ewidencja_core as R
import ewidencja_gui as G
import fixtures
G.PROFILE_FILE = G.Path(__file__).parent / '_test_profile.json'
import ewidencja_core as _R; _R.PROFILE_FILE = G.PROFILE_FILE

s = Path(sys.argv[2])
tmp = s / "test_road_data.json"
tmp.unlink(missing_ok=True)
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

# Never touch the real project files
G.STATE_FILE = s / "test_state.json"
G.DATA_FILE = s / "no_default.json"
(s / "no_default.json").unlink(missing_ok=True)

# 1. Default table is created when missing; other missing tables are NOT
real_default = R.DATA_FILE
R.DATA_FILE = tmp.resolve()
created = R.load_table(tmp)
R.DATA_FILE = real_default
check(tmp.exists() and created["rows"] == [] and not any(created["fields"].values()),
      "missing default table is created EMPTY (no sample data in a fresh install)")
R.save_table(fixtures.sample_table(), tmp)  # the rest of this test works on the 3 example trips
try:
    R.load_table(s / "does_not_exist.json"); check(False, "missing non-default table raises")
except FileNotFoundError:
    check(not (s / "does_not_exist.json").exists(), "missing non-default table raises (not recreated as sample data)")

# 2. Round trip incl. non-ASCII and int length
data = json.loads(tmp.read_text(encoding="utf-8"))
data["rows"].append({"id": "R-200", "name": "Łódzka", "length_km": 3, "condition": "Good", "last_inspection": "2026-11-01"})
tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
rows = R.load_table(tmp)["rows"]
check(len(rows) == 4 and rows[-1]["name"] == "Łódzka" and rows[-1]["length_km"] == 3.0, "edited file is read back (unicode, int->float)")

# 3. Invalid tables are rejected with a clear message
for content, why in [('{"a": 1}', "not a list"), ('[1, 2]', "entry not an object"),
                     ('[{"id": "x"}]', "missing fields"), ('[{"id":"x","name":"y","length_km":"abc"}]', "bad number")]:
    bad = s / "bad_table.json"; bad.write_text(content, encoding="utf-8")
    try: R.load_table(bad); check(False, f"rejects table: {why}")
    except ValueError as e: check(True, f"rejects table: {why} ({e.args[0].split(': ', 1)[1]})")

# 4. PDF from JSON data
pdf = s / "json_report.pdf"
R.generate_report(str(pdf), rows, {"start_odometer": "1000"})
check(pdf.stat().st_size > 1000, "PDF generated from JSON rows")

# 5. GUI: load, add, edit, delete -> saved to file
G.save_state({"last_file": str(tmp)})
G.messagebox.askyesno = lambda *a, **k: True
infos = []
G.messagebox.showinfo = lambda *a, **k: infos.append(a)
app = G.RoadReporterApp()
check(len(app.rows) == 4 and app.data_file == tmp.resolve(), "GUI reopens last table from state")

class FakeDlg:
    def __init__(self, parent, title, row=None, choices=None, defaults=None, add_value=None):
        self.result = {"id": "R-300", "name": "Test Rd", "length_km": 1.5, "condition": "Fair", "last_inspection": "2026-11-03"} if title == "Dodaj przejazd" else dict(row, name="Renamed")
G.RowDialog = FakeDlg
saved = lambda: json.loads(tmp.read_text(encoding="utf-8"))["rows"]
app.add_row();   check(len(saved()) == 5 and saved()[-1]["id"] == "R-300", "add_row saves to JSON")
app.tree.selection_set("0"); app.edit_row(); check(saved()[0]["name"] == "Renamed", "edit_row saves to JSON")
app.tree.selection_set("0"); app.delete_row(); check(len(saved()) == 4 and saved()[0]["route_from"] == "ul. Piotrkowska 10, 90-001 Łódź", "delete_row saves to JSON")
app.destroy()

# 6. Corrupt file -> error shown, file NOT overwritten, editing blocked
tmp.write_text("{ broken", encoding="utf-8")
errors = []
G.messagebox.showerror = lambda *a, **k: errors.append(a)
app = G.RoadReporterApp()
app.add_row()
check(errors and tmp.read_text(encoding="utf-8") == "{ broken" and app.data_file is None and infos,
      "corrupt JSON: error shown, file left untouched, editing blocked")
app.destroy()

sys.exit(1 if fails else 0)
