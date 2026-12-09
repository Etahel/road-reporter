import json, shutil, sys, time, traceback
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ewidencja_core as R
import ewidencja_gui as G
import Dialogs as D

s = Path(sys.argv[2]) / "lists"
shutil.rmtree(s, ignore_errors=True); s.mkdir()
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)
read = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))

# 1. Address text & config handling
P1 = {"name": "Biuro", "street": "ul. Złota", "number": "1", "apartment": "2", "postal_code": "00-120", "city": "Warszawa"}
check(R.place_text(P1) == "Biuro, ul. Złota 1/2, 00-120 Warszawa", f"place_text full, name first: {R.place_text(P1)}")
check(R.place_text({"city": "Nowa Wieś", "number": "12"}) == "12, Nowa Wieś", "place_text village without street")
check(R.place_text({"name": "Klient X", "city": ""}) == "Klient X" and R.place_text("stary tekst") == "stary tekst", "name only / legacy string passes through")
cfg = s / "config.json"
cfg.write_text(json.dumps({"places": [P1, "Stary adres 5", {"city": "Łódź", "number": 7}], "purpose": ["A"]}), encoding="utf-8")
c = R.load_config(cfg)
check(c["places"][2] == {"city": "Łódź", "number": "7"} and c["places"][1] == "Stary adres 5", "load_config keeps address dicts (values as text) and legacy strings")
fc = R.field_choices(c)
check(fc["route_from"] == fc["route_to"] == ["Biuro, ul. Złota 1/2, 00-120 Warszawa", "Stary adres 5", "7, Łódź"], f"field_choices shows address texts: {fc['route_from']}")
words = ["Żyrardów", "Łódź", "Lublin", "Zamość", "Ełk", "Elbląg", "Ąbc", "Azory", "10 Pułk"]
check(sorted(words, key=D.polish_sort_key) == ["10 Pułk", "Azory", "Ąbc", "Elbląg", "Ełk", "Lublin", "Łódź", "Zamość", "Żyrardów"],
      f"Polish alphabetical order: {sorted(words, key=D.polish_sort_key)}")

# 2. GUI setup (scratch config/state/data)
G.CONFIG_FILE = cfg
G.load_config = lambda: R.load_config(cfg)
G.STATE_FILE = s / "state.json"
R.DATA_FILE = G.DATA_FILE = (s / "default.json").resolve()
tbl = s / "t.json"
legacy = "Stary adres 5"
R.save_table({"fields": {"start_odometer": "100"}, "rows": [
    {"date": "2026-11-01", "route_from": legacy, "route_to": "7, Łódź", "purpose": "A", "length_km": 5.0},
    {"date": "2026-11-02", "route_from": "7, Łódź", "route_to": legacy, "purpose": "A", "length_km": 5.0}]}, tbl)
G.save_state({"last_file": str(tbl)})
errors, infos = [], []
G.messagebox.showerror = D.messagebox.showerror = lambda *a, **k: errors.append(a[1])
G.messagebox.showinfo = D.messagebox.showinfo = lambda *a, **k: infos.append(a[1])
app = G.RoadReporterApp()
app.report_callback_exception = lambda *a: (traceback.print_exception(*a, file=sys.stdout), fails.append("exception"))

def find(cls, root=None):
    root = root or app
    for w in root.winfo_children():
        if isinstance(w, cls) and w.winfo_exists():
            return w
        hit = find(cls, w)
        if hit: return hit

def steps(*actions):
    """Run actions one after another (each waits for the UI), while a modal dialog blocks the main call."""
    def run(i=0):
        if i < len(actions):
            # schedule the next step first: this step may open a modal dialog and block until it closes
            app.after(250, lambda: run(i + 1))
            try: actions[i]()
            except Exception: traceback.print_exc(file=sys.stdout); fails.append("exception in step")
    app.after(300, run)

def fill_place(values):
    def act():
        dlg = find(D.PlaceDialog)
        for k, v in values.items(): dlg.vars[k].set(v)
        dlg.on_ok()
    return act

def fill_text(text):
    def act():
        dlg = find(D.TextValueDialog); dlg.var.set(text); dlg.on_ok()
    return act

# 3. Address form validation
box = {}
def place_checks():
    dlg = find(D.PlaceDialog)
    box["preview_legacy"] = dlg.vars["street"].get()
    dlg.vars["street"].set(""); dlg.vars["city"].set("")
    errors.clear(); dlg.on_ok(); box["no_city"] = errors[:]
    dlg.vars["city"].set("Kraków"); dlg.vars["postal_code"].set("123")
    errors.clear(); dlg.on_ok(); box["bad_postal"] = errors[:]
    dlg.vars["postal_code"].set("30001"); dlg.vars["street"].set("  ul.   Floriańska "); dlg.vars["number"].set("3")
    box["preview"] = dlg.preview.cget("text")
    dlg.on_ok()
steps(place_checks)
res = D.PlaceDialog(app, "Stary adres 5").result
check(box["preview_legacy"] == "Stary adres 5", "legacy text address opens with its text in the street field")
check(box["no_city"] and "miejscowość" in box["no_city"][0], "town is required")
check(box["bad_postal"] and "NN-NNN" in box["bad_postal"][0], "bad postal code rejected")
check(box["preview"] == "ul. Floriańska 3, 30001 Kraków", f"live preview: {box['preview']}")
check(res and res["postal_code"] == "30-001" and res["street"] == "ul. Floriańska", f"postal code normalised, spaces collapsed: {res}")

# 4. List manager via Settings > Adresy…
NEW1 = {"name": "Magazyn", "street": "ul. Długa", "number": "15", "apartment": "", "postal_code": "80-827", "city": "Gdańsk"}
DUP = {"name": "", "street": "", "number": "7", "apartment": "", "postal_code": "", "city": "Łódź"}
def lm(): return find(D.ListManagerDialog)
def add_click(): lm().add()
def select_text(text):
    def act():
        d = lm(); d.select(d.listbox.get(0, "end").index(text))
    return act
asked = []
G.messagebox.askyesno = D.messagebox.askyesno = lambda title, msg, **k: asked.append(msg) or True
def snapshot(key):
    def act(): box[key] = list(lm().listbox.get(0, "end"))
    return act
def search(q):
    def act(): lm().query.set(q)
    return act
steps(add_click, fill_place(NEW1), snapshot("after_add"),
      add_click, fill_place(DUP), lambda: box.update(dup_err=errors[-1] if errors else ""),
      search("gdańsk długa"), snapshot("search"), search(""),
      select_text("7, Łódź"), lambda: lm().delete(), snapshot("after_delete"),
      lambda: lm().sort(), snapshot("sorted"),
      lambda: lm().on_ok())
app.manage_list("places")
check(box["after_add"][-1] == "Magazyn, ul. Długa 15, 80-827 Gdańsk", "add: new address appended and shown")
check("już jest na liście" in box["dup_err"], "duplicate address rejected")
check(box["search"] == ["Magazyn, ul. Długa 15, 80-827 Gdańsk"], f"search filters (multi-word, case-insensitive): {box['search']}")
check(asked and "(2×)" in asked[-1], f"delete warns how often the value is used in the open log: {asked[-1][-90:] if asked else ''}")
check("7, Łódź" not in box["after_delete"], "delete removes the entry")
check(box["sorted"] == sorted(box["sorted"], key=D.polish_sort_key), "sort A–Z (Polish order)")
saved = read(cfg)["places"]
check(NEW1 in saved and not any(isinstance(p, dict) and p.get("city") == "Łódź" for p in saved) and "Stary adres 5" in saved,
      "Zapisz writes the list to config.json (dicts + kept legacy entry)")
check(app.choices["route_to"] == app.choices["route_from"] and "Magazyn, ul. Długa 15, 80-827 Gdańsk" in app.choices["route_to"],
      "dropdown values refreshed after saving")

# cancel discards changes
before = read(cfg)
steps(add_click, fill_place({"city": "Radom"}), lambda: lm().destroy())
app.manage_list("places")
check(read(cfg) == before, "Anuluj: list unchanged")

# purposes: edit an entry
steps(select_text("A"), lambda: lm().edit(), fill_text("  Spotkanie   z klientem "), lambda: lm().on_ok())
app.manage_list("purpose")
check(read(cfg)["purpose"] == ["Spotkanie z klientem"], f"purpose edited (whitespace tidied): {read(cfg)['purpose']}")

# 5. "+" in the trip dialog
NEW2 = {"name": "", "street": "ul. Nowa", "number": "8", "apartment": "", "postal_code": "02-001", "city": "Warszawa"}
NEW2_TEXT = "ul. Nowa 8, 02-001 Warszawa"
def plus_to():
    rd = find(G.RowDialog)
    box["grab_before"] = str(rd.grab_current())
    rd.add_to_list("route_to")
def after_plus():
    rd = find(G.RowDialog)
    box["to_value"] = rd.vars["route_to"].get()
    box["from_values"] = list(rd.widgets["route_from"].values)
    box["grab_after"] = str(rd.grab_current()) == str(rd)
    rd.vars["route_from"].set(box["from_values"][0]); rd.vars["purpose"].set("Spotkanie z klientem")
    rd.vars["length_km"].set("12"); rd.on_ok()
steps(plus_to, fill_place(NEW2), after_plus)
G.RowDialog  # real dialog
app.add_row()
check(box["to_value"] == NEW2_TEXT, "'+' adds the address and selects it in 'Dokąd'")
check(NEW2_TEXT in box["from_values"], "new address also available in 'Skąd' (shared list)")
check(box["grab_after"], "after the address form closes, the trip dialog has the input grab again")
check(app.rows[-1]["route_to"] == NEW2_TEXT and NEW2 in read(cfg)["places"], "trip saved with the new address; address saved in config.json")

# "+" with an address that already exists just selects it
def plus_dup():
    find(G.RowDialog).add_to_list("route_from")
def after_dup():
    rd = find(G.RowDialog); box["dup_value"] = rd.vars["route_from"].get(); rd.destroy()
n_before = len(read(cfg)["places"])
steps(plus_dup, fill_place(NEW2), after_dup)
app.add_row()
check(box["dup_value"] == NEW2_TEXT and len(read(cfg)["places"]) == n_before, "'+' with an existing address selects it, no duplicate")

# "+" for purposes
def plus_purpose():
    find(G.RowDialog).add_to_list("purpose")
def after_purpose():
    rd = find(G.RowDialog); box["purpose"] = rd.vars["purpose"].get(); rd.destroy()
steps(plus_purpose, fill_text("Szkolenie"), after_purpose)
app.add_row()
check(box["purpose"] == "Szkolenie" and "Szkolenie" in read(cfg)["purpose"], "'+' next to Cel wyjazdu adds a purpose")
app.destroy()

# 6. Empty lists: hint mentions the + button
cfg.write_text('{"places": [], "purpose": []}', encoding="utf-8")
app = G.RoadReporterApp()
def peek():
    rd = find(G.RowDialog); box["hints"] = [w.cget("text") for w in rd.grid_slaves(column=1) if isinstance(w, G.ttk.Label)]; rd.destroy()
steps(peek)
app.add_row()
check(box["hints"].count(G.EMPTY_LIST_HINT) == 3, f"empty lists: '+' hint for Skąd, Dokąd, Cel wyjazdu: {box['hints']}")
app.destroy()

sys.exit(1 if fails else 0)
