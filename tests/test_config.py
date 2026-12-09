import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ewidencja_core as R
import ewidencja_gui as G
G.PROFILE_FILE = G.Path(__file__).parent / '_test_profile.json'
import ewidencja_core as _R; _R.PROFILE_FILE = G.PROFILE_FILE
from tkinter import ttk

s = Path(sys.argv[2])
cfg, data = s / "test_config.json", s / "test_data2.json"
for p in (cfg, data): p.unlink(missing_ok=True)
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

# 1. Missing config -> created with defaults
c = R.load_config(cfg)
check(json.loads(cfg.read_text(encoding="utf-8")) == R.DEFAULT_CONFIG and c == R.DEFAULT_CONFIG
      and set(c) == {"places", "purpose"}, "missing config.json created with defaults (places, purpose)")
fc = R.field_choices({"places": ["P1", "P2"], "purpose": ["X"], "driver": ["D"]})
check(fc == {"route_from": ["P1", "P2"], "route_to": ["P1", "P2"], "purpose": ["X"], "driver": ["D"]},
      "field_choices: 'places' feeds both From and To; other lists map to their own field")

# 2. Invalid configs rejected; empty lists allowed ("not filled in yet")
for bad, why in [('["x"]', "not an object"), ('{"purpose": "Good"}', "not a list")]:
    cfg.write_text(bad, encoding="utf-8")
    try: R.load_config(cfg); check(False, f"rejects config: {why}")
    except ValueError: check(True, f"rejects config: {why}")
cfg.write_text('{"purpose": []}', encoding="utf-8")
check(R.load_config(cfg) == {"purpose": []}, "empty list accepted")

# 3. GUI with custom config: two dropdown fields
cfg.write_text(json.dumps({"purpose": ["New", "Worn", "Broken"], "length_km": [1, 2.5]}), encoding="utf-8")
G.load_config = lambda: R.load_config(cfg)
data.write_text("[]", encoding="utf-8")
G.STATE_FILE = s / "test_state_cfg.json"
G.DATA_FILE = s / "no_default.json"
G.save_state({"last_file": str(data)})
errors = []
G.messagebox.showerror = lambda *a, **k: errors.append(a[1])
app = G.RoadReporterApp()
import traceback
app.report_callback_exception = lambda *a: traceback.print_exception(*a, file=sys.stdout)

def open_dialog(row, action):
    """Open the real RowDialog, run `action(dlg)` once it's shown, return dlg."""
    box = {}
    def go():
        dlg = [w for w in app.winfo_children() if isinstance(w, G.RowDialog)][0]
        box["dlg"] = dlg
        box["info"] = {k: type(w).__name__ for k, w in dlg.widgets.items()}
        box["hints"] = [w.cget("text") for w in dlg.grid_slaves(column=1) if isinstance(w, G.ttk.Label)]
        box["values"] = {k: v.get() for k, v in dlg.vars.items()}
        action(dlg, box)
    app.after(200, go)
    d = G.RowDialog(app, "t", row, choices=app.choices)
    return d, box

# 3a. New row: dropdowns for configured fields, first value preselected
def fill_ok(dlg, box):
    dlg.vars["date"].set("2026-11-03"); dlg.vars["route_from"].set("A"); dlg.vars["route_to"].set("B"); dlg.vars["length_km"].set("2.5")
    dlg.vars["purpose"].set("New"); dlg.on_ok()
    if dlg.winfo_exists():  # save refused (e.g. empty address list): close it, don't leave a window waiting
        dlg.destroy()
d, box = open_dialog(None, fill_ok)
check(box["info"]["purpose"] == "SearchableSelect" and box["info"]["length_km"] == "Entry" and box["info"]["route_from"] == "SearchableSelect",
      "From/To/Purpose are always dropdowns (even with no addresses yet); distance stays a numeric entry")
check(box["values"]["purpose"] == "" and box["values"]["length_km"] == "", "new row: dropdown starts empty (nothing preselected)")
check(box["hints"].count("Lista jest pusta") == 2, f"'list is empty' hint for From and To only: {box['hints']}")
check(d.result is None and errors and "pusta" in errors[-1], "empty address list: saving refused with a hint to add entries")

app.choices = R.field_choices({"places": ["A", "B"], "purpose": ["New", "Worn", "Broken"]})
errors.clear()
d, box = open_dialog(None, fill_ok)
check(d.result and d.result["purpose"] == "New" and d.result["length_km"] == 2.5, "OK returns valid row (distance converted to number)")

# 3b. Dropdown is read-only: typing/forcing an unlisted value is rejected
def readonly_check(dlg, box):
    cb = dlg.widgets["purpose"]
    box["state"] = str(cb.display.cget("state"))
    dlg.vars["date"].set("2026-11-03"); dlg.vars["route_from"].set("A"); dlg.vars["route_to"].set("B"); dlg.vars["length_km"].set("3")
    dlg.vars["purpose"].set("Hacked"); dlg.on_ok()
    box["still_open"] = dlg.winfo_exists()
    dlg.destroy()
d, box = open_dialog(None, readonly_check)
check(box["state"] == "readonly", "dropdown is readonly (no free typing)")
check(d.result is None and errors and "Cel wyjazdu" in errors[-1], "value not in config is rejected on OK")

# 3c. Editing an old row whose value is no longer allowed
errors.clear()
def ok_unchanged(dlg, box):
    dlg.on_ok(); dlg.destroy()
d, box = open_dialog({"date": "2026-11-01", "route_from": "A", "route_to": "B", "purpose": "Good", "length_km": 1.0}, ok_unchanged)
check(d.result is None and errors, "old row with value no longer in config must be re-picked")

# 3d. Shared "places" list -> From and To are both dropdowns with the same values
app.choices = R.field_choices({"places": ["Biuro", "Klient A", "Magazyn"], "purpose": ["Dostawa"]})
errors.clear()
def places_ok(dlg, box):
    box["from_vals"], box["to_vals"] = dlg.widgets["route_from"].values, dlg.widgets["route_to"].values
    for k, v in {"date": "2026-11-03", "route_from": "Magazyn", "route_to": "Biuro", "purpose": "Dostawa",
                 "length_km": "12"}.items():
        dlg.vars[k].set(v)
    dlg.on_ok()
d, box = open_dialog(None, places_ok)
check(box["info"]["route_from"] == box["info"]["route_to"] == "SearchableSelect"
      and box["from_vals"] == box["to_vals"] == ["Biuro", "Klient A", "Magazyn"], "'places' list used for both From and To")
check(d.result and d.result["route_from"] == "Magazyn" and d.result["route_to"] == "Biuro" and not errors,
      "a place can be used as From in one trip and To in another")

app.destroy()

# 4. Broken config -> error shown, defaults used, file untouched
cfg.write_text("{ broken", encoding="utf-8")
errors.clear()
app = G.RoadReporterApp()
check(errors and app.choices == R.field_choices(R.DEFAULT_CONFIG) and cfg.read_text(encoding="utf-8") == "{ broken", "broken config: error shown, defaults used, file untouched")
app.destroy()

sys.exit(1 if fails else 0)
