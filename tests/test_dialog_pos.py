"""Dialogs open centred over the main window, also on a monitor left of the main one."""
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ewidencja_gui as G
G.PROFILE_FILE = G.Path(__file__).parent / '_test_profile.json'
import ewidencja_core as _R; _R.PROFILE_FILE = G.PROFILE_FILE
G.load_table = lambda *a, **k: G.make_table()
G.save_table = lambda *a, **k: None
G.save_data = lambda *a, **k: None
G.STATE_FILE = Path(sys.argv[2]) / "no_state.json"

app = G.RoadReporterApp()
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

def check_and_close(pos):
    def inner():
        dlg = [w for w in app.winfo_children() if isinstance(w, G.RowDialog)][0]
        dlg.update_idletasks()
        dx = dlg.winfo_rootx() + dlg.winfo_width() // 2
        dy = dlg.winfo_rooty() + dlg.winfo_height() // 2
        px = app.winfo_rootx() + app.winfo_width() // 2
        py = app.winfo_rooty() + app.winfo_height() // 2
        check(abs(dx - px) < 40 and abs(dy - py) < 40,
              f"main window at {pos}: dialog centred (parent centre {px},{py}; dialog centre {dx},{dy})")
        dlg.destroy()
    return inner

def run():
    positions = ["+100+100", "+600+300"]
    if app.winfo_vrootx() < 0:  # a monitor left of the main one (negative desktop coordinates)
        positions.append(f"+{app.winfo_vrootx() + 300}+200")
    else:
        print("SKIP left-monitor check: no monitor left of the main one")
    for pos in positions:
        app.geometry(pos)
        app.update()
        app.after(300, check_and_close(pos))
        app.add_row()
    app.destroy()

app.after(300, run)
app.mainloop()
sys.exit(1 if fails else 0)
