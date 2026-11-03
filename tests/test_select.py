"""Drive the real SearchableSelect inside the real RowDialog with generated key/mouse events."""
import sys, time, traceback
sys.path.insert(0, sys.argv[1])
import RoadReporterGUI as G
G.PROFILE_FILE = G.Path(__file__).parent / '_test_profile.json'
import RoadReporter as _R; _R.PROFILE_FILE = G.PROFILE_FILE
import SearchableSelect as S

VALUES = [f"Value {i:03d}" for i in range(600)] + ["River Road", "Riverside Avenue", "Big River Lane", "Łódzka"]
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

G.load_table = lambda *a, **k: G.make_table()
G.save_table = lambda *a, **k: None
G.save_data = lambda *a, **k: None
G.STATE_FILE = G.Path(sys.argv[2]) / "no_state.json"
G.load_config = lambda: {"places": ["A", "B"], "purpose": VALUES}
app = G.RoadReporterApp()
app.report_callback_exception = lambda *a: (traceback.print_exception(*a, file=sys.stdout), fails.append("exception"))
app.geometry("+300+200")

def pump(ms=60):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.update()

def key(widget, keysym):
    widget.focus_force(); pump(30)
    widget.event_generate(f"<{keysym}>")
    pump()

def scenario():
    try:
        dlg = [w for w in app.winfo_children() if isinstance(w, G.RowDialog)][0]
        sel = dlg.widgets["purpose"]
        var = dlg.vars["purpose"]
        check(isinstance(sel, S.SearchableSelect) and var.get() == "", "purpose is a SearchableSelect, starts empty (nothing preselected)")

        # Open with the Down key
        key(sel.display, "Down")
        p = sel.popup
        check(p is not None and p.winfo_viewable(), "Down key opens popup")
        check(sel.listbox.size() == 604 and sel.count.cget("text") == "Pozycji: 604", "all 604 items listed, count shown")
        check(p.grab_current() is not None and str(p.grab_current()) == str(p), "popup holds the grab while open")
        check(abs(p.winfo_rooty() - (sel.winfo_rooty() + sel.winfo_height())) <= 2 and abs(p.winfo_rootx() - sel.winfo_rootx()) <= 2,
              "popup is placed directly under the field")

        # Filtering
        sel.query.set("riv"); pump()
        check(sel.shown == ["River Road", "Riverside Avenue", "Big River Lane"], f"'riv' filters + prefix first: {sel.shown}")
        check(sel.count.cget("text") == "Pasujące: 3 z 604", "match count shown")
        sel.query.set("RIV  lane"); pump()
        check(sel.shown == ["Big River Lane"], "multi-word, case-insensitive filter")
        sel.query.set("łódz"); pump()
        check(sel.shown == ["Łódzka"], "non-ASCII filter")
        sel.query.set("zzz"); pump()
        check(sel.shown == [] and sel.count.cget("text") == "Brak wyników", "no matches message")
        key(sel.search, "Return")
        check(sel.popup is not None and var.get() == "", "Enter with no matches does nothing")

        # Keyboard navigation
        sel.query.set("value 1"); pump()   # Value 100..199
        check(sel.shown[:100] == [f"Value {i}" for i in range(100, 200)] and all("1" in v for v in sel.shown),
              f"'value 1' -> {len(sel.shown)} items, the 100 starting with 'Value 1' first")
        key(sel.search, "Down"); key(sel.search, "Down")
        check(sel.listbox.curselection() == (2,), "Down moves highlight")
        key(sel.search, "Next")
        check(sel.listbox.curselection() == (13,), "PageDown moves a page")
        key(sel.search, "Prior"); key(sel.search, "Prior")
        check(sel.listbox.curselection() == (0,), "PageUp clamps at top")
        for _ in range(3): key(sel.search, "Down")
        key(sel.search, "Return")
        check(sel.popup is None and var.get() == "Value 103", f"Enter picks highlighted item: {var.get()}")
        check(str(dlg.grab_current()) == str(dlg), "modal grab returned to dialog after close")

        # Reopen: current value highlighted & scrolled into view
        key(sel.display, "Down")
        cur = sel.listbox.curselection()
        first, last = sel.listbox.yview()
        check(cur == (103,) and first <= 103 / 604 <= last, "reopening highlights + scrolls to current value")

        # Mouse wheel scrolling
        before = sel.listbox.nearest(0)
        sel.listbox.event_generate("<MouseWheel>", delta=-120, x=10, y=10); pump()
        after = sel.listbox.nearest(0)
        check(after - before == 3, f"wheel scrolls 3 rows per notch ({before}->{after})")

        # Escape cancels
        key(sel.search, "Escape")
        check(sel.popup is None and var.get() == "Value 103", "Escape closes without changing value")
        check(dlg.winfo_exists(), "Escape in popup doesn't close the dialog")

        # Typing on the closed field opens with that text
        sel.display.focus_force(); pump(30)
        sel.display.event_generate("<KeyPress>", keysym="b"); pump()
        check(sel.popup is not None, "typing on the field opens the popup")
        sel.query.set("big"); pump()

        # Click on an item picks it
        bbox = sel.listbox.bbox(0)
        sel.listbox.event_generate("<ButtonPress-1>", x=bbox[0] + 5, y=bbox[1] + 2)
        sel.listbox.event_generate("<ButtonRelease-1>", x=bbox[0] + 5, y=bbox[1] + 2); pump()
        check(sel.popup is None and var.get() == "Big River Lane", f"click picks item: {var.get()}")

        # Click outside closes
        key(sel.display, "Down")
        p = sel.popup
        p.event_generate("<ButtonPress-1>", x=-50, y=-50, rootx=p.winfo_rootx() - 50, rooty=p.winfo_rooty() - 50); pump()
        check(sel.popup is None and var.get() == "Big River Lane", "click outside closes without change")

        # Clicking the field opens; ▾ button opens
        sel.button.invoke(); pump()
        check(sel.popup is not None, "▾ button opens popup")
        sel.close(); pump()

        # Dialog accepts the picked value
        dlg.vars["date"].set("2026-11-03"); dlg.vars["route_from"].set("A"); dlg.vars["route_to"].set("B"); dlg.vars["length_km"].set("1")
        dlg.on_ok()
    except Exception:
        traceback.print_exc(file=sys.stdout); fails.append("exception")
        for w in app.winfo_children():
            if isinstance(w, G.RowDialog): w.destroy()

def run():
    app.after(300, scenario)
    app.add_row()
    check(len(app.rows) == 1 and app.rows[0]["purpose"] == "Big River Lane", "row saved with picked value")
    # Popup near bottom of screen opens above the field
    app.geometry(f"+300+{app.winfo_vrootheight() - 420}"); pump(200)
    def bottom():
        dlg = [w for w in app.winfo_children() if isinstance(w, G.RowDialog)][0]
        sel = dlg.widgets["purpose"]
        sel.open(); pump()
        p = sel.popup
        check(p.winfo_rooty() + p.winfo_height() <= sel.winfo_rooty() + 2, "near screen bottom, popup opens above the field")
        sel.close(); dlg.destroy()
    app.after(300, bottom)
    app.add_row()
    app.destroy()

app.after(300, run)
app.mainloop()
sys.exit(1 if fails else 0)
