import json, shutil, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import RoadReporter as R
import RoadReporterGUI as G
G.PROFILE_FILE = G.Path(__file__).parent / '_test_profile.json'
import RoadReporter as _R; _R.PROFILE_FILE = G.PROFILE_FILE
from SearchableSelect import SearchableSelect

s = Path(sys.argv[2]) / "fields"
shutil.rmtree(s, ignore_errors=True); s.mkdir()
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)
read = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))

G.STATE_FILE = s / "state.json"
R.DATA_FILE = G.DATA_FILE = (s / "default.json").resolve()
G.load_config = lambda: {"title": ["Listopad 2026", "Grudzień 2026"]}
errors = []
G.messagebox.showerror = lambda *a, **k: errors.append(a)
G.messagebox.showinfo = lambda *a, **k: None

# 1. Old format (plain list) loads; unknown field keys are preserved
old = s / "old.json"
old.write_text(json.dumps([{"id": "A", "name": "Old Rd", "length_km": 1, "condition": "Good", "last_inspection": ""}]), encoding="utf-8")
t = R.load_table(old)
check(len(t["rows"]) == 1 and t["fields"] == {"title": "", "period_from": "", "period_to": "", "start_odometer": "", "notes": ""}, "old list-format file loads, fields empty")
extra = s / "extra.json"
extra.write_text(json.dumps({"fields": {"title": "T", "custom": "keep me", "date": None}, "rows": []}), encoding="utf-8")
t = R.load_table(extra)
check(t["fields"]["custom"] == "keep me" and t["fields"]["date"] == "" and t["fields"]["title"] == "T", "unknown field keys kept, null -> empty")
for content, why in [('{"fields": [], "rows": []}', "fields not an object"), ('{"fields": {}}', "no rows")]:
    bad = s / "bad.json"; bad.write_text(content, encoding="utf-8")
    try: R.load_table(bad); check(False, f"rejects: {why}")
    except ValueError: check(True, f"rejects: {why}")

# 2. GUI
G.save_state({"last_file": str(old)})
app = G.RoadReporterApp()
def pump(ms):
    end = time.time() + ms / 1000
    while time.time() < end: app.update()
pump(100)
check(app.data_file == old.resolve() and all(v.get() == "" for v in app.field_vars.values()), "GUI opens old-format table with empty details")
region = [w for w in app.field_widgets if isinstance(w, SearchableSelect)]
check(len(region) == 1 and region[0].var is app.field_vars["title"] and not {"registration", "company", "nip", "vehicle"} & set(app.field_vars), "config dropdown works in the panel; profile fields are not per-table")

# typing -> debounced save
app.field_vars["title"].set("North district 2026")
check(read(old) == [{"id": "A", "name": "Old Rd", "length_km": 1, "condition": "Good", "last_inspection": ""}], "no write on every keystroke (debounced)")
pump(800)
d = read(old)
check(isinstance(d, dict) and d["fields"]["title"] == "North district 2026" and len(d["rows"]) == 1, "title saved after pause; file converted to new format, rows kept")

app.field_vars["period_to"].set("2026-11-30"); app.field_vars["period_from"].set("2026-11-01")
app.notes.insert("1.0", "Line one & <two>\nLine two")
pump(800)
f = read(old)["fields"]
check(f["period_to"] == "2026-11-30" and f["period_from"] == "2026-11-01", "period saved")
check(f["notes"] == "Line one & <two>\nLine two", "multi-line notes saved")

# 3. Switching tables right after typing must not lose or misplace the edit
app.field_vars["period_to"].set("2026-12-31")      # pending (not yet saved)
app.open_table(extra)
check(read(old)["fields"]["period_to"] == "2026-12-31", "pending edit flushed to the OLD table before switching")
check(app.field_vars["title"].get() == "T" and app.field_vars["period_to"].get() == "" and app.notes.get("1.0", "end-1c") == "",
      "panel shows the new table's fields")
pump(800)
check(read(extra)["fields"].get("period_to", "") == "" and read(extra)["fields"]["custom"] == "keep me", "loading a table doesn't write the old values into it")
app.notes.edit_undo() if app.notes.edit("canundo") else None
check(app.notes.get("1.0", "end-1c") == "", "undo history doesn't carry over between tables")

# 4. Row edits keep fields
G.RowDialog = lambda parent, title, row=None, choices=None, defaults=None, add_value=None: type("D", (), {"result": {"id": "N", "name": "New", "length_km": 2.0, "condition": "Good", "last_inspection": ""}})()
app.add_row()
check(read(extra)["fields"]["title"] == "T" and len(read(extra)["rows"]) == 1, "adding a row keeps table fields in file")

# 5. Save as copies fields
G.filedialog.asksaveasfilename = lambda **k: str(s / "copy.json")
app.field_vars["title"].set("Copied title")
app.save_table_as()
check(read(s / "copy.json")["fields"]["title"] == "Copied title" and read(extra)["fields"]["title"] == "Copied title",
      "Save as: pending edit saved to original, copy has fields")

# 6. New table has empty fields
G.filedialog.asksaveasfilename = lambda **k: str(s / "new.json")
app.new_table()
check(read(s / "new.json") == {"fields": {"title": "", "period_from": "", "period_to": "", "start_odometer": "", "notes": ""}, "rows": []} and
      app.field_vars["title"].get() == "", "New table: empty fields in file and panel")

# 7. Closing right after typing saves
app.field_vars["title"].set("Typed then closed")
app.close()
check(read(s / "new.json")["fields"]["title"] == "Typed then closed", "close() flushes pending edit")

# 8. No table open -> panel disabled
(s / "broken.json").write_text("nope", encoding="utf-8")
G.save_state({"last_file": str(s / "broken.json")})
R.DATA_FILE = G.DATA_FILE = (s / "broken.json").resolve()
app = G.RoadReporterApp()
entry = [w for w in app.field_widgets if not isinstance(w, SearchableSelect)][0]
check(app.data_file is None and str(entry.cget("state")) == "disabled" and str(app.notes.cget("state")) == "disabled"
      and not region[0].enabled if False else (app.data_file is None and str(entry.cget("state")) == "disabled"
      and str(app.notes.cget("state")) == "disabled" and not [w for w in app.field_widgets if isinstance(w, SearchableSelect)][0].enabled),
      "no table open: details panel disabled")
app.destroy()

# 9. PDF with fields
t = R.load_table(old)
t["fields"]["start_odometer"] = "45230"
R.generate_report(str(s / "fields_report.pdf"), t["rows"], t["fields"])
try:
    R.generate_report(str(s / "nofields_report.pdf"), t["rows"], {}); check(False, "PDF without start odometer refused")
except ValueError:
    check(not (s / "nofields_report.pdf").exists(), "PDF without start odometer refused (no file created)")
check((s / "fields_report.pdf").stat().st_size > 1000, "PDF builds with fields")
print("PDF:", s / "fields_report.pdf")

sys.exit(1 if fails else 0)
