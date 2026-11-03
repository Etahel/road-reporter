"""SearchableSelect - a dropdown for long lists (hundreds of items): type to filter, scroll, pick."""

import tkinter as tk
from tkinter import ttk


def clamp_to_desktop(widget, x, y, w, h):
    """Keep a w x h window at (x, y) inside the desktop, across all monitors.

    Uses the virtual root, which on Windows spans every monitor (it can start at
    negative coordinates when a monitor is to the left of / above the main one).
    """
    vx, vy = widget.winfo_vrootx(), widget.winfo_vrooty()
    vw, vh = widget.winfo_vrootwidth(), widget.winfo_vrootheight()
    x = max(vx, min(x, vx + vw - w))
    y = max(vy, min(y, vy + vh - h))
    return x, y


class SearchableSelect(ttk.Frame):
    """Read-only field whose value can only be one of `values`, chosen from a searchable popup list.

    Opening: click the field or the ▾ button, press Down / Alt+Down / Space, or just start
    typing (the typed text becomes the search).
    In the popup:
      - type to filter: case-insensitive, every word must appear, items starting with the
        search come first ("riv rd" finds "River Road")
      - Up/Down, PageUp/PageDown move the highlight; mouse wheel / scrollbar scroll
      - Enter or a click picks the item; Escape, Tab or a click outside cancels
    """

    LIST_HEIGHT = 12  # visible rows in the popup

    def __init__(self, parent, textvariable, values, width=30):
        super().__init__(parent)
        self.var = textvariable
        self.values = [str(v) for v in values]
        self._lower = [v.lower() for v in self.values]  # precomputed for fast filtering
        self.popup = None
        self.enabled = True
        self.shown = []  # values currently listed in the popup, in display order

        self.display = ttk.Entry(self, textvariable=textvariable, state="readonly", width=width - 3)
        self.display.pack(side="left", fill="x", expand=True)
        self.button = ttk.Button(self, text="▾", width=2, takefocus=False, command=self.open)
        self.button.pack(side="left")

        self.display.bind("<Button-1>", lambda e: self.open())
        for seq in ("<Down>", "<Alt-Down>", "<space>"):
            self.display.bind(seq, lambda e: self.open())
        self.display.bind("<Key>", self._on_type)

    def focus_set(self):
        self.display.focus_set()

    def set_values(self, values):
        """Replace the list (e.g. after the user added an entry); an open popup is re-filtered."""
        self.values = [str(v) for v in values]
        self._lower = [v.lower() for v in self.values]
        if self.popup:
            self._filter(select=self.var.get())

    def set_enabled(self, enabled):
        self.enabled = enabled
        self.display.configure(state="readonly" if enabled else "disabled")
        self.button.configure(state="normal" if enabled else "disabled")

    # --- popup -------------------------------------------------------------
    def open(self, initial=""):
        if self.popup or not self.enabled:
            return "break"
        self._prev_grab = self.grab_current()  # the modal dialog's grab, restored on close

        self.popup = p = tk.Toplevel(self)
        p.withdraw()
        p.overrideredirect(True)  # borderless, like a real dropdown

        frame = ttk.Frame(p, padding=4, relief="solid", borderwidth=1)
        frame.pack(fill="both", expand=True)
        self.query = tk.StringVar(value=initial)
        self.search = ttk.Entry(frame, textvariable=self.query)
        self.search.pack(fill="x")

        list_frame = ttk.Frame(frame)
        list_frame.pack(fill="both", expand=True, pady=(4, 0))
        self.listbox = tk.Listbox(list_frame, height=self.LIST_HEIGHT, exportselection=False,
                                  activestyle="none", takefocus=False)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scrollbar.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.count = ttk.Label(frame, foreground="gray")
        self.count.pack(fill="x", pady=(2, 0))

        self.query.trace_add("write", lambda *a: self._filter())
        s = self.search
        s.bind("<Down>", lambda e: self._move(1))
        s.bind("<Up>", lambda e: self._move(-1))
        s.bind("<Next>", lambda e: self._move(self.LIST_HEIGHT - 1))
        s.bind("<Prior>", lambda e: self._move(-(self.LIST_HEIGHT - 1)))
        s.bind("<Return>", lambda e: self._pick())
        s.bind("<KP_Enter>", lambda e: self._pick())
        s.bind("<Escape>", lambda e: self.close())
        s.bind("<Tab>", lambda e: self.close())
        self.listbox.bind("<ButtonRelease-1>", self._on_list_click)
        for w in (s, self.listbox):
            w.bind("<MouseWheel>", self._on_wheel)
        p.bind("<ButtonPress>", self._on_press, add="+")
        p.bind("<FocusOut>", lambda e: self.after(50, self._close_if_focus_left))

        # Place right under the field (or above it if there's no room below), at least as wide.
        p.update_idletasks()
        w = max(self.winfo_width(), p.winfo_reqwidth())
        h = p.winfo_reqheight()
        x, y = self.winfo_rootx(), self.winfo_rooty() + self.winfo_height()
        if y + h > self.winfo_vrooty() + self.winfo_vrootheight():
            y = self.winfo_rooty() - h
        x, y = clamp_to_desktop(self, x, y, w, h)
        p.geometry(f"{w}x{h}+{x}+{y}")
        p.deiconify()
        p.lift()
        p.wait_visibility()
        p.grab_set()
        s.focus_force()
        s.icursor("end")
        self._filter(select=self.var.get())
        return "break"

    def close(self):
        if not self.popup:
            return "break"
        p, self.popup = self.popup, None
        p.grab_release()
        p.destroy()
        if self._prev_grab is not None and self._prev_grab.winfo_exists():
            self._prev_grab.grab_set()
        self.display.focus_set()
        return "break"

    # --- filtering & selection ---------------------------------------------
    def _filter(self, select=None):
        text = self.query.get().strip().lower()
        words = text.split()
        if words:
            matches = [i for i, low in enumerate(self._lower) if all(w in low for w in words)]
            matches.sort(key=lambda i: not self._lower[i].startswith(text))  # stable: keeps config order
        else:
            matches = range(len(self.values))
        self.shown = [self.values[i] for i in matches]

        self.listbox.delete(0, "end")
        if self.shown:
            self.listbox.insert("end", *self.shown)
            self._highlight(self.shown.index(select) if select in self.shown else 0)

        total = len(self.values)
        if not words:
            self.count.config(text=f"Pozycji: {total}")
        elif self.shown:
            self.count.config(text=f"Pasujące: {len(self.shown)} z {total}")
        else:
            self.count.config(text="Brak wyników")

    def _highlight(self, i):
        lb = self.listbox
        lb.selection_clear(0, "end")
        lb.selection_set(i)
        lb.activate(i)
        lb.see(i)

    def _move(self, delta):
        if self.shown:
            cur = self.listbox.curselection()
            i = cur[0] + delta if cur else 0
            self._highlight(max(0, min(i, len(self.shown) - 1)))
        return "break"

    def _pick(self):
        cur = self.listbox.curselection()
        if cur:
            self.var.set(self.shown[cur[0]])
            self.close()
        return "break"

    # --- event handlers ----------------------------------------------------
    def _on_type(self, event):
        # Printable key on the closed field: open the popup with that text as the search.
        if event.char and event.char.isprintable() and not event.state & 0x4:  # 0x4 = Control
            return self.open(initial=event.char)

    def _on_list_click(self, event):
        i = self.listbox.nearest(event.y)
        bbox = self.listbox.bbox(i)
        if bbox and bbox[1] <= event.y <= bbox[1] + bbox[3]:  # ignore clicks below the last item
            self._highlight(i)
            self._pick()

    def _on_wheel(self, event):
        notches = event.delta / 120  # Windows: 120 per notch; touchpads send smaller steps
        step = -round(notches * 3) or (-1 if event.delta > 0 else 1)
        self.listbox.yview_scroll(step, "units")
        return "break"

    def _on_press(self, event):
        # While the popup holds the grab, clicks anywhere in the app arrive here; close if outside.
        p = self.popup
        if p and not (p.winfo_rootx() <= event.x_root < p.winfo_rootx() + p.winfo_width()
                      and p.winfo_rooty() <= event.y_root < p.winfo_rooty() + p.winfo_height()):
            self.close()

    def _close_if_focus_left(self):
        # Clicked into another application (or another window took focus).
        if not self.popup:
            return
        try:
            focus = self.popup.focus_get()
        except (KeyError, tk.TclError):
            focus = None
        if focus is None or not str(focus).startswith(str(self.popup)):
            self.close()
