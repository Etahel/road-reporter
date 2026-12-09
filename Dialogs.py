"""Modal dialogs: the base class, and the editors for the dropdown lists (addresses, trip purposes)."""

import re
import tkinter as tk
from tkinter import messagebox, ttk

from ewidencja_core import PLACE_FIELDS, place_text
from SearchableSelect import clamp_to_desktop

POSTAL_CODE = re.compile(r"(\d{2})-?(\d{3})")
PL_ALPHABET = "aąbcćdeęfghijklłmnńoópqrsśtuvwxyzźż"


def polish_sort_key(text):
    """Polish alphabetical order (ą after a, ł after l, ...); digits and punctuation first."""
    return [PL_ALPHABET.index(c) if c in PL_ALPHABET else ord(c) - 10_000 for c in text.lower()]


class ModalDialog(tk.Toplevel):
    """Base for modal dialogs: hidden while built, then centred over the parent and given the grab.

    Dialogs can open other dialogs (e.g. the address form from the address list); closing
    the inner one hands the grab back to the outer one.
    """

    def __init__(self, parent, title):
        super().__init__(parent)
        self.withdraw()  # stay hidden until positioned, so it doesn't flash in the corner
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.result = None
        self._prev_grab = None

    def run(self, first_widget):
        """Show the dialog and block until it's closed."""
        self.bind("<Return>", lambda e: self.on_ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.center_on(self.master)
        self.deiconify()
        # Make the dialog the active window right away, so the first click on
        # OK/Cancel isn't swallowed just to give the window focus.
        self.wait_visibility()
        self._prev_grab = self.grab_current()
        self.grab_set()
        self.lift()
        self.focus_force()
        first_widget.focus_set()
        self.wait_window()

    def add_buttons(self, row, columnspan=2, ok_text="OK"):
        buttons = ttk.Frame(self)
        buttons.grid(row=row, column=0, columnspan=columnspan, pady=8)
        ttk.Button(buttons, text=ok_text, command=self.on_ok).pack(side="left", padx=4)
        ttk.Button(buttons, text="Anuluj", command=self.destroy).pack(side="left", padx=4)

    def center_on(self, parent):
        """Place the dialog centred over the parent window, kept on the desktop."""
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 2
        x, y = clamp_to_desktop(self, x, y, w, h)  # all monitors, not just the primary one
        self.geometry(f"+{x}+{y}")

    def destroy(self):
        # Release the grab and hand focus (and the grab, for nested dialogs) back before closing.
        self.grab_release()
        prev = self._prev_grab
        if prev is not None and prev is not self and prev.winfo_exists():
            prev.grab_set()
        self.master.focus_set()
        super().destroy()

    def error(self, message):
        messagebox.showerror("Nieprawidłowe dane", message, parent=self)

    def on_ok(self):
        raise NotImplementedError


class TextValueDialog(ModalDialog):
    """Ask for one non-empty line of text (e.g. a trip purpose). Result: the text."""

    def __init__(self, parent, title, label, value=""):
        super().__init__(parent, title)
        ttk.Label(self, text=label + ":").grid(row=0, column=0, sticky="w", padx=8, pady=(10, 4))
        self.var = tk.StringVar(value=value)
        entry = ttk.Entry(self, textvariable=self.var, width=48)
        entry.grid(row=0, column=1, padx=8, pady=(10, 4))
        self.label = label
        self.add_buttons(1)
        entry.icursor("end")
        self.run(entry)

    def on_ok(self):
        text = " ".join(self.var.get().split())  # trim and collapse inner whitespace
        if not text:
            return self.error(f'Pole "{self.label}" nie może być puste.')
        self.result = text
        self.destroy()


class PlaceDialog(ModalDialog):
    """Address form. Result: dict with the PLACE_FIELDS keys (empty strings for blank fields).

    An old plain-text address (from a hand-edited config) is put into the street field so
    nothing is lost; the user can then split it into the proper fields.
    """

    HINTS = {"name": "np. Biuro, Hurtownia ABC", "street": "np. ul. Złota, al. Jerozolimskie", "postal_code": "NN-NNN"}

    def __init__(self, parent, place=None):
        super().__init__(parent, "Edytuj adres" if place else "Nowy adres")
        if isinstance(place, str):
            ttk.Label(self, text=f"Stary wpis tekstowy: {place}\nRozdziel go na pola poniżej.", foreground="#b35c00",
                      justify="left").grid(row=0, column=0, columnspan=3, sticky="w", padx=8, pady=(8, 0))
            place = {"street": place}
        place = place or {}
        self.vars = {}
        for i, (key, label) in enumerate(PLACE_FIELDS, 1):
            ttk.Label(self, text=label + ":").grid(row=i, column=0, sticky="w", padx=8, pady=3)
            var = tk.StringVar(value=place.get(key, ""))
            width = 10 if key in ("number", "apartment", "postal_code") else 34
            entry = ttk.Entry(self, textvariable=var, width=width)
            entry.grid(row=i, column=1, sticky="w", padx=8, pady=3)
            if key in self.HINTS:
                ttk.Label(self, text=self.HINTS[key], foreground="gray").grid(row=i, column=2, sticky="w", padx=(0, 8))
            var.trace_add("write", lambda *a: self.update_preview())
            self.vars[key] = var
            if i == 1:
                first = entry
        row = len(PLACE_FIELDS) + 1
        ttk.Label(self, text="Podgląd:").grid(row=row, column=0, sticky="w", padx=8, pady=(8, 0))
        self.preview = ttk.Label(self, foreground="#1f5f99")
        self.preview.grid(row=row, column=1, columnspan=2, sticky="w", padx=8, pady=(8, 0))
        self.update_preview()
        self.add_buttons(row + 1, columnspan=3)
        self.run(first)

    def values(self):
        return {key: " ".join(var.get().split()) for key, var in self.vars.items()}

    def update_preview(self):
        self.preview.config(text=place_text(self.values()) or "–")

    def on_ok(self):
        values = self.values()
        if not values["city"]:
            return self.error("Podaj miejscowość.")
        if values["postal_code"]:
            m = POSTAL_CODE.fullmatch(values["postal_code"])
            if not m:
                return self.error("Kod pocztowy powinien mieć format NN-NNN, np. 00-120.")
            values["postal_code"] = f"{m.group(1)}-{m.group(2)}"
        self.result = values
        self.destroy()


class ListManagerDialog(ModalDialog):
    """Manage a list of values: search, add, edit, delete, sort. Result: the new list (or None if cancelled).

    to_text(item)        -> text shown in the list (and stored in trips)
    edit_item(dlg, item) -> new item from an editor dialog, or None; item is None when adding
    usage(text)          -> how many trips in the open log use this value (shown before deleting)
    """

    def __init__(self, parent, title, items, to_text, edit_item, usage=None, noun="pozycję"):
        super().__init__(parent, title)
        self.items = list(items)
        self.to_text, self.edit_item, self.usage, self.noun = to_text, edit_item, usage, noun
        self.shown = []  # indexes into self.items, in display order

        ttk.Label(self, text="Szukaj:").grid(row=0, column=0, sticky="w", padx=8, pady=(8, 4))
        self.query = tk.StringVar()
        self.query.trace_add("write", lambda *a: self.refresh())
        search = ttk.Entry(self, textvariable=self.query, width=50)
        search.grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=(8, 4))
        search.bind("<Return>", lambda e: "break")  # Enter in the search box doesn't close the dialog
        search.bind("<Down>", lambda e: (self.listbox.focus_set(), self.select(0)))

        frame = ttk.Frame(self)
        frame.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=8)
        self.listbox = tk.Listbox(frame, height=16, width=70, exportselection=False, activestyle="none")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.listbox.bind("<Double-1>", lambda e: self.edit())
        self.listbox.bind("<Delete>", lambda e: self.delete())
        self.listbox.bind("<Return>", lambda e: (self.edit(), "break")[1])

        side = ttk.Frame(self)
        side.grid(row=1, column=2, sticky="n", padx=(0, 8))
        for text, cmd in [("Dodaj…", self.add), ("Edytuj…", self.edit), ("Usuń", self.delete), ("Sortuj A–Z", self.sort)]:
            ttk.Button(side, text=text, command=cmd, width=12).pack(fill="x", pady=2)

        self.count = ttk.Label(self, foreground="gray")
        self.count.grid(row=2, column=0, columnspan=3, sticky="w", padx=8, pady=(4, 0))
        self.add_buttons(3, columnspan=3, ok_text="Zapisz")
        self.refresh()
        self.run(search)

    # --- list display ---------------------------------------------------------
    def refresh(self, select_item=None):
        words = self.query.get().lower().split()
        self.shown = [i for i, item in enumerate(self.items)
                      if all(w in self.to_text(item).lower() for w in words)]
        self.listbox.delete(0, "end")
        for i in self.shown:
            self.listbox.insert("end", self.to_text(self.items[i]))
        if select_item is not None and select_item in self.shown:
            self.select(self.shown.index(select_item))
        total = len(self.items)
        self.count.config(text=f"Pozycji: {total}" if not words else f"Pasujące: {len(self.shown)} z {total}")

    def select(self, row):
        if 0 <= row < len(self.shown):
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(row)
            self.listbox.activate(row)
            self.listbox.see(row)

    def selected(self):
        """Index into self.items of the selected row, or None."""
        sel = self.listbox.curselection()
        if not sel:
            messagebox.showinfo("Nic nie zaznaczono", f"Najpierw zaznacz {self.noun} na liście.", parent=self)
            return None
        return self.shown[sel[0]]

    def is_duplicate(self, item, ignore=None):
        text = self.to_text(item).lower()
        return any(self.to_text(other).lower() == text for i, other in enumerate(self.items) if i != ignore)

    # --- actions ----------------------------------------------------------------
    def add(self):
        item = self.edit_item(self, None)
        if item is None:
            return
        if self.is_duplicate(item):
            return self.error(f"Taka pozycja już jest na liście:\n{self.to_text(item)}")
        self.items.append(item)
        self.query.set("")  # make sure the new item is visible
        self.refresh(select_item=len(self.items) - 1)

    def edit(self):
        i = self.selected()
        if i is None:
            return
        item = self.edit_item(self, self.items[i])
        if item is None:
            return
        if self.is_duplicate(item, ignore=i):
            return self.error(f"Taka pozycja już jest na liście:\n{self.to_text(item)}")
        self.items[i] = item
        self.refresh(select_item=i)

    def delete(self):
        i = self.selected()
        if i is None:
            return
        text = self.to_text(self.items[i])
        message = f"Usunąć z listy?\n\n{text}"
        used = self.usage(text) if self.usage else 0
        if used:
            message += (f"\n\nTa wartość jest użyta w otwartej ewidencji ({used}×). Zapisane przejazdy "
                        "pozostaną bez zmian, ale przy ich edycji trzeba będzie wybrać nową wartość.")
        if messagebox.askyesno("Usuń", message, parent=self):
            del self.items[i]
            self.refresh()

    def sort(self):
        self.items.sort(key=lambda item: polish_sort_key(self.to_text(item)))
        self.refresh()

    def on_ok(self):
        self.result = self.items
        self.destroy()
