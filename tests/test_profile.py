import json, shutil, sys, time, traceback
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ewidencja_core as R
import ewidencja_gui as G
import fixtures
import pdftext

s = Path(sys.argv[2]) / "profile"
shutil.rmtree(s, ignore_errors=True); s.mkdir()
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)
read = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
pdf_text = lambda p: pdftext.first_page(p) if pdftext.AVAILABLE else ""

prof = s / "profile.json"
R.PROFILE_FILE = G.PROFILE_FILE = prof

# 1. File handling
p = R.load_profile(prof)
check(read(prof) == {"driver": "", "company": "", "nip": "", "registration": "", "vehicle": ""} and p == read(prof),
      "missing profile.json created with all keys empty")
check(R.missing_profile_fields(p) == [label for _, label in R.PROFILE_FIELDS], "all fields reported missing")
prof.write_text(json.dumps({"driver": "Jan Kowalski", "nip": 1234567890, "extra": "keep"}), encoding="utf-8")
p = R.load_profile(prof)
check(p["driver"] == "Jan Kowalski" and p["nip"] == "1234567890" and p["company"] == "" and p["extra"] == "keep",
      "partial profile: values as text, missing keys empty, extra keys kept")
prof.write_text("[1]", encoding="utf-8")
try: R.load_profile(prof); check(False, "non-object profile rejected")
except ValueError: check(True, "non-object profile rejected")

# 2. PDF uses the profile
full = {"driver": "Jan Kowalski", "company": "JK Usługi Transportowe", "nip": "5260001234", "registration": "WE 7777A", "vehicle": "Toyota Corolla"}
R.save_profile(full, prof)
rows = [dict(r) for r in fixtures.SAMPLE_TRIPS]
rows[2]["driver"] = "Zastępca Żółkiewski"  # a trip from an older file with its own driver
R.generate_report(str(s / "p.pdf"), rows, dict(fixtures.SAMPLE_FIELDS))  # profile loaded from PROFILE_FILE
if pdftext.AVAILABLE:
    t = pdf_text(s / "p.pdf").replace("\n", " ")  # cells wrap long names onto two lines
    for needle in ["JK Usługi Transportowe", "5260001234", "WE 7777A", "Toyota Corolla", "Nr rej. WE 7777A · Strona 1 z 1"]:
        check(needle in t, f"PDF shows profile value {needle!r}")
    check(t.count("Jan Kowalski") == 2 and "Zastępca Żółkiewski" in t, "driver column: profile name, but a trip's own stored driver wins")
else:
    print(pdftext.SKIP_MESSAGE)

# 4. GUI
G.STATE_FILE = s / "state.json"
R.DATA_FILE = G.DATA_FILE = (s / "default.json").resolve()
G.load_config = lambda: {}
tbl = s / "t.json"
R.save_table({"fields": {"start_odometer": "100"}, "rows": [dict(r) for r in fixtures.SAMPLE_TRIPS]}, tbl)
G.save_state({"last_file": str(tbl)})
R.save_profile({"driver": "Jan Kowalski", "company": "", "nip": "", "registration": "WE 7777A", "vehicle": ""}, prof)
errors, asked = [], []
G.messagebox.showerror = lambda *a, **k: errors.append(a[1])
app = G.RoadReporterApp()
app.report_callback_exception = lambda *a: (traceback.print_exception(*a, file=sys.stdout), fails.append("exception"))
def pump(ms):
    end = time.time() + ms / 1000
    while time.time() < end: app.update()
pump(100)
lbl = app.profile_label.cget("text")
check("Jan Kowalski" in lbl and "WE 7777A" in lbl and "brak: Firma (podatnik), NIP, Marka i model pojazdu" in lbl, f"panel summary: {lbl}")
check("driver" not in app.tree["columns"] and not {"company", "nip", "registration", "vehicle"} & set(app.field_vars),
      "no driver column; profile fields not in table details")

# trip dialog has no driver field
box = {}
def peek():
    dlg = [w for w in app.winfo_children() if isinstance(w, G.RowDialog)][0]
    box["fields"] = list(dlg.vars); dlg.destroy()
app.after(200, peek); G.RowDialog(app, "Add trip", choices={})
check("driver" not in box["fields"] and box["fields"] == [k for k, _ in R.ROW_FIELDS], f"trip dialog fields: {box['fields']}")

# export with incomplete profile asks first; "No" stops before the file dialog
G.messagebox.askyesno = lambda title, msg, **k: asked.append(msg) or False
G.filedialog.asksaveasfilename = lambda **k: (_ for _ in ()).throw(AssertionError("file dialog must not open"))
app.export_pdf()
check(asked and "Firma (podatnik), NIP, Marka i model pojazdu" in asked[0], "incomplete profile: asks before generating")

# profile dialog: NIP validation and save
def run_profile(values):
    out = {}
    def go():
        dlg = [w for w in app.winfo_children() if isinstance(w, G.ProfileDialog)][0]
        out["initial"] = {k: v.get() for k, v in dlg.vars.items()}
        for k, v in values.items(): dlg.vars[k].set(v)
        errors.clear(); dlg.on_ok(); out["errors"] = errors[:]
        if dlg.winfo_exists(): dlg.destroy()
    app.after(200, go)
    app.edit_profile()
    return out
out = run_profile({"nip": "123"})
check(out["initial"]["driver"] == "Jan Kowalski" and out["errors"] and "10 cyfr" in out["errors"][0], "profile dialog: prefilled; bad NIP rejected")
check(read(prof)["nip"] == "", "rejected profile not saved")
out = run_profile({"company": "JK Usługi", "nip": "526-000-12-34", "vehicle": "Toyota Corolla"})
check(not out["errors"] and read(prof)["company"] == "JK Usługi" and read(prof)["nip"] == "526-000-12-34", "valid profile saved to profile.json")
check("⚠" not in app.profile_label.cget("text") and "JK Usługi (NIP 526-000-12-34)" in app.profile_label.cget("text"),
      "summary updated, no warning once complete")

# complete profile -> no question, PDF generated with profile
asked.clear()
G.filedialog.asksaveasfilename = lambda **k: str(s / "gui.pdf")
G.messagebox.showinfo = lambda *a, **k: None
app.export_pdf()
check(not asked and (s / "gui.pdf").exists() and ("JK Usługi" in pdf_text(s / "gui.pdf") or not pdftext.AVAILABLE),
      "complete profile: PDF without asking, uses saved profile")
app.destroy()

sys.exit(1 if fails else 0)
