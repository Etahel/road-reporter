"""Ewidencja – application window: keep vehicle mileage logs (one file per period) and export them to PDF.

Start the app with ewidencja.pyw. The interface is in Polish.
Requires Tkinter (on Ubuntu: sudo apt install python3-tk).
"""

import json
import os
import re
import sys
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ewidencja_core import (APP_NAME, APP_VERSION, BASE_DIR, USER_DIR,
                          CONFIG_DIR, CONFIG_FILE, CONFIG_KEY, DATA_DIR, DATA_FILE, DEFAULT_CONFIG, DROPDOWN_FIELDS,
                          PROFILE_FIELDS, PROFILE_FILE, ROW_FIELDS, TABLE_FIELDS, field_choices,
                          fmt_km_pl as fmt_km,  # Polish decimal comma everywhere in the UI
                          generate_report, install_samples, load_config, load_profile, load_table,
                          missing_profile_fields,
                          odometer_readings, parse_date, parse_km, pdf_file_name, place_text, plural, save_config,
                          save_data,
                          save_profile, save_table, start_odometer)
from ewidencja_core import new_table as make_table
from Dialogs import ListManagerDialog, ModalDialog, PlaceDialog, TextValueDialog
from SearchableSelect import SearchableSelect

APP_TITLE = "Ewidencja przebiegu pojazdu"

# Editable row fields: (data key, column heading, column width)
_WIDTHS = {"date": 85, "route_from": 190, "route_to": 190, "purpose": 180, "length_km": 80}
COLUMNS = [(key, label, _WIDTHS[key]) for key, label in ROW_FIELDS]
# Calculated, read-only columns in the main table.
NUMBER_COLUMN = ("no", "Lp.", 40)
ODOMETER_COLUMNS = [
    ("odo_start", "Licznik – początek", 115),
    ("odo_end", "Licznik – koniec", 115),
]
NUMERIC_COLUMNS = {"no", "length_km", "odo_start", "odo_end"}
# Fields that are never dropdowns, even if listed in config.json.
NO_DROPDOWN = {"start_odometer", "length_km", "date", "period_from", "period_to"}
# Allowed while typing a kilometre value: digits, optional spaces, one decimal separator.
KM_TYPING = re.compile(r"[\d ]*([.,]\d*)?")
DATE_HINT = "RRRR-MM-DD lub DD.MM.RRRR"

# Remembers the last opened table and the recent-tables list between runs.
STATE_FILE = CONFIG_DIR / "state.json"
MAX_RECENT = 8
JSON_FILETYPES = [("Ewidencje przebiegu (JSON)", "*.json"), ("Wszystkie pliki", "*.*")]

# Dropdown lists the user manages in the app (stored in config/config.json): list key -> how to edit it.
LISTS = {
    "places": {"title": "Adresy", "noun": "adres",
               "edit": lambda parent, item: PlaceDialog(parent, item).result},
    "purpose": {"title": "Cele wyjazdu", "noun": "cel wyjazdu",
                "edit": lambda parent, item: TextValueDialog(parent, "Cel wyjazdu", "Cel wyjazdu", item or "").result},
}
EMPTY_LIST_HINT = "Lista jest pusta – dodaj pozycję przyciskiem „+”"


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            state = json.load(f)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}  # missing or unreadable: just start fresh, it's only convenience data


def save_state(state):
    try:
        save_data(state, STATE_FILE)
    except OSError:
        pass


def km_entry(parent, var, width):
    """Entry that only accepts kilometre values while typing (digits, one '.' or ',')."""
    check = parent.register(lambda text: KM_TYPING.fullmatch(text) is not None)
    return ttk.Entry(parent, textvariable=var, width=width, validate="key", validatecommand=(check, "%P"))


class ProfileDialog(ModalDialog):
    """Edit the user's fixed details (name, company, NIP, car). Result: the new profile dict."""

    def __init__(self, parent, profile):
        super().__init__(parent, "Profil")
        ttk.Label(self, text="Twoje dane – używane w każdej ewidencji i w każdym PDF.", foreground="gray").grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(8, 4))
        self.profile = dict(profile)
        self.vars = {}
        for i, (key, label) in enumerate(PROFILE_FIELDS, 1):
            ttk.Label(self, text=label + ":").grid(row=i, column=0, sticky="w", padx=8, pady=4)
            var = tk.StringVar(value=profile.get(key, ""))
            entry = ttk.Entry(self, textvariable=var, width=40)
            entry.grid(row=i, column=1, padx=8, pady=4, sticky="ew")
            self.vars[key] = var
            if i == 1:
                first = entry
        self.add_buttons(len(PROFILE_FIELDS) + 1)
        self.run(first)

    def on_ok(self):
        values = {key: var.get().strip() for key, var in self.vars.items()}
        nip = values["nip"].replace("-", "").replace(" ", "")
        if nip and not (nip.isdigit() and len(nip) == 10):
            return self.error("NIP powinien mieć 10 cyfr (myślniki i spacje są dozwolone).")
        self.result = {**self.profile, **values}  # keep any extra keys stored in the file
        self.destroy()


class RowDialog(ModalDialog):
    """Modal dialog for adding or editing one trip.

    `defaults` pre-fills a new row (e.g. today's date).
    `add_value(dialog, field)` adds a new entry to a field's list (e.g. a new address) and
    returns (text, updated list of texts), or None if cancelled; it powers the "+" buttons.
    """

    def __init__(self, parent, title, row=None, choices=None, defaults=None, add_value=None):
        super().__init__(parent, title)
        # From/To/Purpose are always dropdowns (even with an empty list: add entries with "+");
        # other fields only when config.json has a non-empty list for them.
        choices = choices or {}
        self.choices = {k: list(v) for k, v in choices.items() if k not in NO_DROPDOWN and v}
        for key in DROPDOWN_FIELDS:
            self.choices[key] = list(choices.get(key, []))
        self.add_value = add_value

        if row is None:
            # New row: only the given defaults; dropdowns start empty so a value is picked on purpose.
            row = {key: (defaults or {}).get(key, "") for key, _, _ in COLUMNS}
        self.vars = {}
        self.widgets = {}  # field key -> input widget
        self.hints = {}    # field key -> "list is empty" hint label
        grid_row = 0
        for i, (key, label, _) in enumerate(COLUMNS):
            ttk.Label(self, text=label + ":").grid(row=grid_row, column=0, sticky="w", padx=8, pady=4)
            value = row.get(key, "")
            var = tk.StringVar(value=fmt_km(value) if key == "length_km" and value != "" else str(value))
            if key in self.choices:
                holder = ttk.Frame(self)
                widget = SearchableSelect(holder, textvariable=var, values=self.choices[key], width=36)
                widget.pack(side="left", fill="x", expand=True)
                if add_value and CONFIG_KEY.get(key, key) in LISTS:
                    ttk.Button(holder, text="+", width=3, takefocus=False,
                               command=lambda k=key: self.add_to_list(k)).pack(side="left", padx=(4, 0))
                holder.grid(row=grid_row, column=1, padx=8, pady=4, sticky="ew")
            elif key == "length_km":
                widget = km_entry(self, var, width=36)
                widget.grid(row=grid_row, column=1, padx=8, pady=4, sticky="ew")
            else:
                widget = ttk.Entry(self, textvariable=var, width=36)
                widget.grid(row=grid_row, column=1, padx=8, pady=4, sticky="ew")
            self.vars[key] = var
            self.widgets[key] = widget
            if i == 0:
                first_entry = widget
            grid_row += 1
            hint = None
            if key == "date":
                hint = DATE_HINT
            elif key in self.choices and not self.choices[key]:
                hint = EMPTY_LIST_HINT if add_value else "Lista jest pusta"
            if hint:
                hint_label = ttk.Label(self, text=hint, foreground="gray")
                hint_label.grid(row=grid_row, column=1, sticky="w", padx=8)
                if key != "date":
                    self.hints[key] = hint_label
                grid_row += 1

        self.add_buttons(grid_row)
        self.run(first_entry)

    def add_to_list(self, key):
        """ "+" button: add a new entry to the field's list, then select it."""
        added = self.add_value(self, key)
        if not added:
            return
        text, values = added
        list_key = CONFIG_KEY.get(key, key)
        for field, widget in self.widgets.items():  # From and To share the address list
            if field in self.choices and CONFIG_KEY.get(field, field) == list_key:
                self.choices[field] = list(values)
                widget.set_values(values)
                if field in self.hints:
                    self.hints.pop(field).grid_remove()
        self.vars[key].set(text)

    def on_ok(self):
        values = {key: var.get().strip() for key, var in self.vars.items()}
        missing = [label for key, label, _ in COLUMNS if not values[key]]
        if missing:
            return self.error("Uzupełnij: " + ", ".join(missing) + ".")
        try:
            values["date"] = parse_date(values["date"]).isoformat()  # stored as YYYY-MM-DD
        except ValueError:
            return self.error(f"Nieprawidłowa data. Użyj formatu {DATE_HINT}.")
        for key, label, _ in COLUMNS:
            # Catches old rows whose value is no longer on the list.
            if key in self.choices and values[key] not in self.choices[key]:
                if not self.choices[key]:
                    return self.error(f'Lista „{label}” jest pusta – dodaj pozycję przyciskiem „+”.')
                return self.error(f'Wybierz wartość pola "{label}" z listy.')
        try:
            distance = parse_km(values["length_km"])
        except ValueError:
            distance = None
        if not distance:  # None (invalid) or 0
            return self.error("Liczba km musi być liczbą większą od 0.")
        values["length_km"] = distance
        self.result = values
        self.destroy()


class RoadReporterApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.geometry("1040x640")
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.app_state = load_state()  # note: Tk already has a .state() method
        self.data_file = None  # the table being edited; None if no table could be opened
        self.rows = []
        self.fields = make_table()["fields"]  # table-level fields (title, period, ...)
        self._save_job = None      # pending delayed save after typing in the details panel
        self._loading_fields = False
        try:
            config = load_config()
        except Exception as e:
            messagebox.showerror("Nie można wczytać konfiguracji",
                                 f"{CONFIG_FILE}\n\n{e}\n\nUżywam ustawień domyślnych.")
            config = {k: list(v) for k, v in DEFAULT_CONFIG.items()}
        self.config_data = config  # raw lists as stored in config.json (addresses are dicts)
        for key in LISTS:
            self.config_data.setdefault(key, [])
        self.choices = field_choices(config)  # field key -> allowed values (display texts)
        try:
            self.profile = load_profile(PROFILE_FILE)
        except Exception as e:
            messagebox.showerror("Nie można wczytać profilu", f"{PROFILE_FILE}\n\n{e}\n\nPopraw plik lub wpisz "
                                 "swoje dane ponownie w Ustawienia > Profil…")
            self.profile = {key: "" for key, _ in PROFILE_FIELDS}

        self.build_menu()

        # Toolbar
        toolbar = ttk.Frame(self, padding=6)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Dodaj przejazd", command=self.add_row).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Edytuj przejazd", command=self.edit_row).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Usuń przejazd", command=self.delete_row).pack(side="left", padx=2)
        # Order matters: each trip starts where the previous one ended.
        ttk.Button(toolbar, text="▲ W górę", command=lambda: self.move_row(-1)).pack(side="left", padx=(12, 2))
        ttk.Button(toolbar, text="▼ W dół", command=lambda: self.move_row(1)).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Sortuj wg daty", command=self.sort_by_date).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Generuj PDF…", command=self.export_pdf).pack(side="right", padx=2)
        ttk.Button(toolbar, text="Otwórz ewidencję…", command=self.open_table_dialog).pack(side="right", padx=2)

        self.build_details_panel()

        # Table
        frame = ttk.Frame(self, padding=(6, 0, 6, 6))
        frame.pack(fill="both", expand=True)
        tree_columns = [NUMBER_COLUMN] + COLUMNS + ODOMETER_COLUMNS
        self.tree = ttk.Treeview(frame, columns=[c[0] for c in tree_columns], show="headings", selectmode="browse")
        for key, label, width in tree_columns:
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, anchor="e" if key in NUMERIC_COLUMNS else "w",
                             stretch=key not in NUMERIC_COLUMNS)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.edit_row())
        self.tree.bind("<Delete>", lambda e: self.delete_row())

        self.status = ttk.Label(self, padding=(6, 2), anchor="w")
        self.status.pack(fill="x")

        # Reopen the table used last time; fall back to the default table.
        last = self.app_state.get("last_file")
        if not (last and self.open_table(last, quiet_if_missing=True)):
            if not last or Path(last).resolve() != DATA_FILE:  # don't report the same broken file twice
                self.open_table(DATA_FILE)
        self.refresh()
        self.show_fields()
        self.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        self.flush_save()  # don't lose the last second of typing in the details panel
        self.destroy()

    # --- table details panel (fields for the whole table) -------------------
    def build_details_panel(self):
        box = ttk.LabelFrame(self, text="Dane ewidencji", padding=(8, 4))
        box.pack(fill="x", padx=6, pady=(0, 6))
        labels = dict(TABLE_FIELDS)
        self.field_vars = {}
        self.field_widgets = []
        # (key, grid row, label column, widget column span); widget goes right of its label
        layout = [("title", 0, 0, 3), ("start_odometer", 0, 4, 1),
                  ("period_from", 1, 0, 1), ("period_to", 1, 2, 1)]
        for key, row, col, span in layout:
            ttk.Label(box, text=labels[key] + ":").grid(row=row, column=col, sticky="w",
                                                        padx=(0 if col == 0 else 12, 4), pady=2)
            var = tk.StringVar()
            if key == "start_odometer":
                widget = km_entry(box, var, width=14)
            elif self.choices.get(key) and key not in NO_DROPDOWN:  # allowed values from config.json
                widget = SearchableSelect(box, textvariable=var, values=self.choices[key], width=20)
            else:
                widget = ttk.Entry(box, textvariable=var, width=20)
            widget.grid(row=row, column=col + 1, columnspan=span, sticky="ew", pady=2)
            var.trace_add("write", lambda *a, k=key: self.on_field_changed(k))
            self.field_vars[key] = var
            self.field_widgets.append(widget)
        ttk.Label(box, text=DATE_HINT, foreground="gray").grid(row=1, column=4, columnspan=2, sticky="w", padx=12)
        for c in (1, 3, 5):
            box.columnconfigure(c, weight=1)

        # Fixed details from config/profile.json (same for every table), shown read-only.
        ttk.Label(box, text="Profil:").grid(row=2, column=0, sticky="w", pady=2)
        profile_row = ttk.Frame(box)
        profile_row.grid(row=2, column=1, columnspan=5, sticky="ew", pady=2)
        self.profile_label = ttk.Label(profile_row, anchor="w")
        self.profile_label.pack(side="left", fill="x", expand=True)
        ttk.Button(profile_row, text="Edytuj profil…", command=self.edit_profile).pack(side="right")
        self.update_profile_label()

    def update_profile_label(self):
        p = self.profile
        parts = [p.get("driver"), p.get("company") and f"{p['company']} (NIP {p.get('nip') or '?'})",
                 p.get("registration") and f"{p['registration']} {p.get('vehicle', '')}".strip()]
        text = "   ·   ".join(x for x in parts if x)
        missing = missing_profile_fields(p)
        if missing:
            text = (text + "   ·   " if text else "") + "⚠ brak: " + ", ".join(missing)
        self.profile_label.config(text=text, foreground="#b35c00" if missing else "")

    def edit_profile(self):
        dlg = ProfileDialog(self, self.profile)
        if dlg.result is None:
            return
        try:
            save_profile(dlg.result, PROFILE_FILE)
        except Exception as e:
            messagebox.showerror("Nie można zapisać profilu", f"{PROFILE_FILE}\n\n{e}")
            return
        self.profile = dlg.result
        self.update_profile_label()

    # --- dropdown lists (addresses, purposes) ---------------------------------
    def save_config_data(self):
        try:
            save_config(self.config_data, CONFIG_FILE)
        except Exception as e:
            messagebox.showerror("Nie można zapisać listy", f"{CONFIG_FILE}\n\n{e}")
        self.choices = field_choices(self.config_data)

    def manage_list(self, key):
        """Settings > Adresy… / Cele wyjazdu…: add, edit, delete entries of a dropdown list."""
        spec = LISTS[key]
        fields = [f for f in DROPDOWN_FIELDS if CONFIG_KEY.get(f, f) == key]
        usage = lambda text: sum(1 for r in self.rows for f in fields if r.get(f) == text)
        dlg = ListManagerDialog(self, spec["title"], self.config_data.get(key, []), place_text, spec["edit"],
                                usage, spec["noun"])
        if dlg.result is not None:
            self.config_data[key] = dlg.result
            self.save_config_data()

    def add_list_value(self, parent, field):
        """The "+" next to a dropdown in the trip dialog. Returns (text, updated texts) or None."""
        key = CONFIG_KEY.get(field, field)
        item = LISTS[key]["edit"](parent, None)
        if item is None:
            return None
        text = place_text(item)
        items = self.config_data.setdefault(key, [])
        if not any(place_text(x).lower() == text.lower() for x in items):  # already there: just select it
            items.append(item)
            self.save_config_data()
        existing = next(t for t in self.choices[field] if t.lower() == text.lower())
        return existing, self.choices[field]

    def show_fields(self):
        """Put the current table's fields into the panel (without triggering saves)."""
        self._loading_fields = True
        try:
            for key, var in self.field_vars.items():
                var.set(self.fields.get(key, ""))
            enabled = self.data_file is not None
            for w in self.field_widgets:
                if isinstance(w, SearchableSelect):
                    w.set_enabled(enabled)
                else:
                    w.configure(state="normal" if enabled else "disabled")
        finally:
            self._loading_fields = False

    def on_field_changed(self, key):
        if self._loading_fields:
            return
        self.fields[key] = self.field_vars[key].get()
        self.schedule_save()
        if key == "start_odometer":
            self.refresh()  # all odometer readings depend on it

    def schedule_save(self):
        # Typing fires on every key; write the file once things go quiet for a moment.
        if self._save_job:
            self.after_cancel(self._save_job)
        self._save_job = self.after(500, self.save)

    def flush_save(self):
        if self._save_job:
            self.save()

    def build_menu(self):
        menubar = tk.Menu(self)
        file_menu = tk.Menu(menubar, tearoff=False)
        file_menu.add_command(label="Nowa ewidencja…", accelerator="Ctrl+N", command=self.new_table)
        file_menu.add_command(label="Otwórz ewidencję…", accelerator="Ctrl+O", command=self.open_table_dialog)
        file_menu.add_command(label="Zapisz ewidencję jako…", accelerator="Ctrl+Shift+S", command=self.save_table_as)
        self.recent_menu = tk.Menu(file_menu, tearoff=False)
        file_menu.add_cascade(label="Ostatnio otwierane", menu=self.recent_menu)
        file_menu.add_separator()
        file_menu.add_command(label="Generuj PDF…", accelerator="Ctrl+P", command=self.export_pdf)
        file_menu.add_command(label="Pokaż folder z danymi", command=self.show_data_folder)
        file_menu.add_separator()
        file_menu.add_command(label="Zakończ", command=self.close)
        menubar.add_cascade(label="Plik", menu=file_menu)
        settings_menu = tk.Menu(menubar, tearoff=False)
        settings_menu.add_command(label="Profil…", command=self.edit_profile)
        settings_menu.add_separator()
        settings_menu.add_command(label="Adresy…", command=lambda: self.manage_list("places"))
        settings_menu.add_command(label="Cele wyjazdu…", command=lambda: self.manage_list("purpose"))
        menubar.add_cascade(label="Ustawienia", menu=settings_menu)
        help_menu = tk.Menu(menubar, tearoff=False)
        help_menu.add_command(label="O programie…", command=self.about)
        menubar.add_cascade(label="Pomoc", menu=help_menu)
        self.config(menu=menubar)
        self.update_recent_menu()

    def show_data_folder(self):
        """Open the folder with the user's logs and settings in Explorer (e.g. to make a backup)."""
        USER_DIR.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(USER_DIR)  # Windows
        except (AttributeError, OSError):
            messagebox.showinfo("Folder z danymi", str(USER_DIR))

    def about(self):
        messagebox.showinfo(
            "O programie",
            f"{APP_NAME}\nWersja {APP_VERSION}\n\n"
            f"Twoje dane (ewidencje, adresy, profil) są zapisane w folderze:\n{USER_DIR}\n\n"
            "Aby zrobić kopię zapasową, skopiuj cały ten folder (Plik > Pokaż folder z danymi).")

        # Shortcuts work in the main window (not inside the row dialog).
        self.bind("<Control-n>", lambda e: self.new_table())
        self.bind("<Control-o>", lambda e: self.open_table_dialog())
        self.bind("<Control-S>", lambda e: self.save_table_as())  # Ctrl+Shift+S
        self.bind("<Control-p>", lambda e: self.export_pdf())

    # --- tables (data files) -------------------------------------------------
    def open_table(self, path, quiet_if_missing=False):
        """Load a table file and make it the current one. Returns True on success."""
        path = Path(path)
        self.flush_save()  # finish writing the current table before switching
        try:
            table = load_table(path)
        except FileNotFoundError:
            self.forget_recent(path)
            if not quiet_if_missing:
                messagebox.showerror("Nie można otworzyć ewidencji", f"Nie znaleziono pliku:\n{path}")
            return False
        except Exception as e:
            messagebox.showerror("Nie można otworzyć ewidencji", f"{path}\n\n{e}")
            return False
        self.rows, self.fields = table["rows"], table["fields"]
        self.data_file = path.resolve()
        self.remember(self.data_file)
        self.refresh()
        self.show_fields()
        return True

    def open_table_dialog(self):
        path = filedialog.askopenfilename(parent=self, title="Otwórz ewidencję", initialdir=self.dialog_dir(),
                                          filetypes=JSON_FILETYPES)
        if path:
            self.open_table(path)

    def new_table(self):
        path = filedialog.asksaveasfilename(parent=self, title="Nowa ewidencja", initialdir=self.dialog_dir(),
                                            initialfile="nowa_ewidencja.json", defaultextension=".json",
                                            filetypes=JSON_FILETYPES)
        if not path:
            return
        try:
            save_table(make_table(), path)
        except Exception as e:
            messagebox.showerror("Nie można utworzyć ewidencji", f"{path}\n\n{e}")
            return
        self.open_table(path)

    def save_table_as(self):
        """Copy the current table to a new file and continue editing the copy."""
        if self.data_file is None:
            return
        path = filedialog.asksaveasfilename(parent=self, title="Zapisz ewidencję jako", initialdir=self.dialog_dir(),
                                            initialfile=f"{self.data_file.stem}_kopia.json",
                                            defaultextension=".json", filetypes=JSON_FILETYPES)
        if not path:
            return
        self.flush_save()
        try:
            save_table({"fields": self.fields, "rows": self.rows}, path)
        except Exception as e:
            messagebox.showerror("Nie można zapisać ewidencji", f"{path}\n\n{e}")
            return
        self.data_file = Path(path).resolve()
        self.remember(self.data_file)
        self.refresh()

    def dialog_dir(self):
        return str(self.data_file.parent if self.data_file else DATA_DIR)

    # --- recent tables -------------------------------------------------------
    def remember(self, path):
        path = str(path)
        recent = [p for p in self.app_state.get("recent", []) if p != path]
        self.app_state["recent"] = [path] + recent[:MAX_RECENT - 1]
        self.app_state["last_file"] = path
        save_state(self.app_state)
        self.update_recent_menu()

    def forget_recent(self, path):
        path = str(Path(path).resolve())
        self.app_state["recent"] = [p for p in self.app_state.get("recent", []) if p != path]
        save_state(self.app_state)
        self.update_recent_menu()

    def update_recent_menu(self):
        menu = self.recent_menu
        menu.delete(0, "end")
        recent = self.app_state.get("recent", [])
        if not recent:
            menu.add_command(label="(brak)", state="disabled")
            return
        for i, p in enumerate(recent, 1):
            p = Path(p)
            menu.add_command(label=f"{i}. {p.name}   ({p.parent})", underline=0,
                             command=lambda p=p: self.open_table(p))
        menu.add_separator()
        menu.add_command(label="Wyczyść listę", command=self.clear_recent)

    def clear_recent(self):
        self.app_state["recent"] = [str(self.data_file)] if self.data_file else []
        save_state(self.app_state)
        self.update_recent_menu()

    # --- helpers -----------------------------------------------------------
    def refresh(self):
        selected = self.tree.selection()
        try:
            start = start_odometer(self.fields)
        except ValueError:
            start = None
            problem = ("stan licznika na początek nie jest liczbą" if str(self.fields.get("start_odometer", "")).strip()
                       else "uzupełnij stan licznika na początek w danych ewidencji")
        readings = odometer_readings(start, self.rows) if start is not None else [None] * len(self.rows)

        self.tree.delete(*self.tree.get_children())
        for i, (r, odo) in enumerate(zip(self.rows, readings)):
            values = [i + 1] + [fmt_km(r["length_km"]) if key == "length_km" else r.get(key, "")
                                for key, _, _ in COLUMNS]
            values += [fmt_km(odo[0]), fmt_km(odo[1])] if odo else ["", ""]
            self.tree.insert("", "end", iid=str(i), values=values)
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])

        if self.data_file is None:
            self.title(APP_TITLE)
            self.status.config(text="Brak otwartej ewidencji. Użyj Plik > Otwórz ewidencję… lub Plik > Nowa ewidencja…")
            return
        self.title(f"{APP_TITLE} – {self.data_file.name}")
        total = sum(r["length_km"] for r in self.rows)
        if start is None:
            odometer = f"⚠ {problem}"
        else:
            odometer = f"licznik {fmt_km(start)} → {fmt_km(readings[-1][1] if readings else start)}"
        n = len(self.rows)
        trips = f"{n} {plural(n, 'przejazd', 'przejazdy', 'przejazdów')}"
        self.status.config(text=f"{trips}, łącznie {fmt_km(total)} km, {odometer}    |    {self.data_file}")

    def save(self):
        if self._save_job:
            self.after_cancel(self._save_job)
            self._save_job = None
        if self.data_file is None:
            return
        try:
            save_table({"fields": self.fields, "rows": self.rows}, self.data_file)
        except Exception as e:
            messagebox.showerror("Nie można zapisać danych", f"{self.data_file}\n\n{e}")

    def require_table(self):
        if self.data_file is None:
            messagebox.showinfo("Brak otwartej ewidencji", "Najpierw otwórz lub utwórz ewidencję (menu Plik).")
            return False
        return True

    def selected_index(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Nic nie zaznaczono", "Najpierw zaznacz przejazd na liście.")
            return None
        return int(sel[0])

    # --- actions -----------------------------------------------------------
    def add_row(self):
        if not self.require_table():
            return
        dlg = RowDialog(self, "Dodaj przejazd", choices=self.choices, defaults={"date": date.today().isoformat()},
                        add_value=self.add_list_value)
        if dlg.result:
            self.rows.append(dlg.result)
            self.save()
            self.refresh()
            self.tree.selection_set(str(len(self.rows) - 1))
            self.tree.see(str(len(self.rows) - 1))

    def edit_row(self):
        if not self.require_table():
            return
        idx = self.selected_index()
        if idx is None:
            return
        dlg = RowDialog(self, "Edytuj przejazd", self.rows[idx], choices=self.choices, add_value=self.add_list_value)
        if dlg.result:
            self.rows[idx] = {**self.rows[idx], **dlg.result}  # keep any extra keys stored in the file
            self.save()
            self.refresh()
            self.tree.selection_set(str(idx))

    def delete_row(self):
        if not self.require_table():
            return
        idx = self.selected_index()
        if idx is None:
            return
        r = self.rows[idx]
        trip = f"przejazd {idx + 1}: {r.get('date', '')}  {r.get('route_from', '')} → {r.get('route_to', '')}"
        if messagebox.askyesno("Usuń przejazd", f"Usunąć {trip}?"):
            del self.rows[idx]
            self.save()
            self.refresh()

    def move_row(self, delta):
        if not self.require_table():
            return
        idx = self.selected_index()
        if idx is None:
            return
        new = idx + delta
        if not 0 <= new < len(self.rows):
            return
        self.rows[idx], self.rows[new] = self.rows[new], self.rows[idx]
        self.save()
        self.tree.selection_set(str(new))  # refresh() keeps the selection
        self.refresh()
        self.tree.see(str(new))

    def sort_by_date(self):
        """Chronological order (stable: trips on the same day keep their order). Bad dates go last."""
        if not self.require_table():
            return

        def key(r):
            try:
                return (0, parse_date(r.get("date")) or date.max)
            except ValueError:
                return (1, date.max)
        new_rows = sorted(self.rows, key=key)
        if new_rows != self.rows:
            self.rows = new_rows
            self.save()
            self.tree.selection_remove(*self.tree.selection())
            self.refresh()

    def export_pdf(self):
        if not self.require_table():
            return
        try:
            start_odometer(self.fields)  # check before asking where to save
        except ValueError as e:
            messagebox.showerror("Nie można wygenerować PDF", str(e))
            return
        missing = missing_profile_fields(self.profile)
        if missing and not messagebox.askyesno(
                "Niepełny profil",
                "W profilu brakuje: " + ", ".join(missing) + ".\n\nTe pola będą puste w PDF. "
                "Wygenerować mimo to?\n\n(Uzupełnisz je w Ustawienia > Profil…)"):
            return
        path = filedialog.asksaveasfilename(
            parent=self, title="Zapisz PDF", defaultextension=".pdf", initialdir=str(USER_DIR),
            initialfile=pdf_file_name(self.fields, self.rows), filetypes=[("Pliki PDF", "*.pdf")])
        if not path:
            return
        try:
            pages = generate_report(path, self.rows, self.fields, self.profile)
            messagebox.showinfo("Gotowe", f"Zapisano PDF ({pages} {plural(pages, 'strona', 'strony', 'stron')}):\n{path}")
        except Exception as e:
            messagebox.showerror("Błąd generowania PDF", str(e))


def selftest_pdf(out):
    """Hidden check for the built exe: write the default log as a PDF to `out`, without a window.
    Exit code 0 = OK. Usage: Ewidencja.exe --selftest-pdf C:\\temp\\test.pdf"""
    try:
        table = load_table(DATA_FILE)
        generate_report(out, table["rows"], table["fields"], load_profile(PROFILE_FILE))
        return 0
    except Exception as e:  # noqa: BLE001 - report anything; this is a diagnostic
        Path(out).with_suffix(".error.txt").write_text(f"{type(e).__name__}: {e}", encoding="utf-8")
        return 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    install_samples()  # first start: begin with the example data from samples/
    if len(argv) == 2 and argv[0] == "--selftest-pdf":
        sys.exit(selftest_pdf(argv[1]))
    app = RoadReporterApp()
    icon = BASE_DIR / "assets" / "ewidencja.ico"
    if icon.exists() and os.name == "nt":
        app.iconbitmap(default=str(icon))  # also used by the dialogs
    app.mainloop()


if __name__ == "__main__":
    main()
