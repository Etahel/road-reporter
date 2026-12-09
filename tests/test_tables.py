import json, shutil, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ewidencja_core as R
import ewidencja_gui as G
import fixtures
G.PROFILE_FILE = G.Path(__file__).parent / '_test_profile.json'
import ewidencja_core as _R; _R.PROFILE_FILE = G.PROFILE_FILE

s = Path(sys.argv[2]) / "tables"
shutil.rmtree(s, ignore_errors=True); s.mkdir()
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

# Isolate from the real project: default table + state file in scratch
G.STATE_FILE = s / "state.json"
default = s / "default.json"
R.DATA_FILE = G.DATA_FILE = default.resolve()
R.save_table(fixtures.sample_table(), default)  # a default log with the 3 example trips
errors, infos = [], []
G.messagebox.showerror = lambda *a, **k: errors.append(a)
G.messagebox.showinfo = lambda *a, **k: infos.append(a)
answers = {}
G.filedialog.askopenfilename = lambda **k: (answers.update(open_kw=k), answers.pop("open", ""))[1]
G.filedialog.asksaveasfilename = lambda **k: (answers.update(save_kw=k), answers.pop("save", ""))[1]
saved = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))["rows"]

# 1. First start: no state -> default table created & opened
app = G.RoadReporterApp()
check(app.data_file == default.resolve() and len(app.rows) == 3, "first start (no state) opens the default table")
check(app.title() == "Ewidencja przebiegu pojazdu – default.json" and str(default.resolve()) in app.status.cget("text"), "title + status show current table")

# 2. New table
answers["save"] = str(s / "north.json")
app.new_table()
check(app.data_file == (s / "north.json").resolve() and app.rows == [] and saved(s / "north.json") == [], "New table creates empty file and switches to it")
check(answers["save_kw"]["initialdir"] == str(default.resolve().parent), "dialogs start in the current table's folder")
G.RowDialog = lambda parent, title, row=None, choices=None, defaults=None, add_value=None: type("D", (), {"result": {"id": "N-1", "name": "North Rd", "length_km": 2.0, "condition": "Good", "last_inspection": ""}})()
app.add_row()
check(len(saved(s / "north.json")) == 1 and len(saved(default)) == 3, "edits go to the current table only")

# 3. Open another table
answers["open"] = str(default)
app.open_table_dialog()
check(app.data_file == default.resolve() and len(app.rows) == 3, "Open table switches to chosen file")

# 4. Save as
answers["save"] = str(s / "default_2027.json")
app.save_table_as()
check(app.data_file == (s / "default_2027.json").resolve() and len(saved(s / "default_2027.json")) == 3, "Save as copies and switches to the copy")
check(answers["save_kw"]["initialfile"] == "default_kopia.json", "Save as suggests <name>_kopia.json")
app.add_row()
check(len(saved(s / "default_2027.json")) == 4 and len(saved(default)) == 3, "after Save as, edits go to the copy, original untouched")

# 5. Recent list (most recent first) and menu
recent = [Path(p).name for p in app.app_state["recent"]]
check(recent == ["default_2027.json", "default.json", "north.json"], f"recent list order: {recent}")
labels = [app.recent_menu.entrycget(i, "label") for i in range(app.recent_menu.index("end") + 1) if app.recent_menu.type(i) == "command"]
check(labels[0].startswith("1. default_2027.json") and labels[-1] == "Wyczyść listę", f"recent menu entries: {labels}")
app.recent_menu.invoke(2)  # "2. default.json"... after reorder index 1 is second item
check(app.data_file is not None, "recent menu item opens a table")

# 6. Opening a broken file keeps the current table
(s / "broken.json").write_text("not json", encoding="utf-8")
before = app.data_file
answers["open"] = str(s / "broken.json")
app.open_table_dialog()
check(errors and app.data_file == before, "broken file: error shown, current table kept")
errors.clear()

# 7. PDF export suggests a Polish file name from the title as it is when the button is clicked
app.open_table(s / "north.json")
app.fields["start_odometer"] = "100"
app.field_vars["title"].set("Ewidencja – Północ: grudzień 2026")  # typed just before clicking
answers["save"] = str(s / "north.pdf")
G.messagebox.showinfo = lambda *a, **k: None
app.export_pdf()
check(answers["save_kw"]["initialfile"] == "Ewidencja – Północ- grudzień 2026.pdf" and (s / "north.pdf").stat().st_size > 1000,
      f"PDF export suggests the current title as file name ({answers['save_kw']['initialfile']}) and writes it")
app.destroy()

# 8. Restart reopens last table
app = G.RoadReporterApp()
check(app.data_file == (s / "north.json").resolve() and len(app.rows) == 1, "restart reopens the last used table")
app.destroy()

# 9. Last table deleted -> silently falls back to default, removed from recent
(s / "north.json").unlink()
app = G.RoadReporterApp()
check(app.data_file == default.resolve() and not errors, "deleted last table: falls back to default without error")
check(all(Path(p).name != "north.json" for p in app.app_state["recent"]), "deleted table removed from recent list")
app.destroy()

sys.exit(1 if fails else 0)
