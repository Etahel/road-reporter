"""Ewidencja – core: vehicle mileage log (ewidencja przebiegu pojazdu) data, files, PDF export via ReportLab.

Also a command-line PDF export: python ewidencja_core.py data/road_data.json -o ewidencja.pdf

Data model
  table fields  : taxpayer, vehicle, record period, starting odometer reading, ...
  rows (trips)  : date, route from -> to, purpose, distance, driver
  calculated    : odometer reading at the start/end of every trip (each trip starts
                  where the previous one ended), end-of-period reading, total distance

The user interface and the generated PDF are in Polish (the PDF is the document kept
for the Polish tax office); code and comments are in English.
"""

import json
import math
import os
import re
import shutil
import sys
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

APP_NAME = "Ewidencja przebiegu pojazdu"
APP_VERSION = "1.0.0"
FROZEN = getattr(sys, "frozen", False)  # running as the built Ewidencja.exe (PyInstaller)


def documents_dir():
    """The user's Documents folder (also when Windows moved it, e.g. to OneDrive)."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            from uuid import UUID
            folder_id = UUID("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}")  # FOLDERID_Documents
            guid = (ctypes.c_ubyte * 16).from_buffer_copy(folder_id.bytes_le)
            path = wintypes.LPWSTR()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path)) == 0:
                try:
                    return Path(path.value)
                finally:
                    ctypes.windll.ole32.CoTaskMemFree(path)
        except (OSError, AttributeError, ValueError):
            pass
    return Path.home() / "Documents"


# Program files (samples, optional fonts): next to this script, or inside the built exe.
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
# The user's own files (config/, data/). Running from the source code: the project folder, as before.
# The installed exe can't write into its own folder, so it uses Documents\Ewidencja przebiegu instead,
# which is also easy to find and back up, and untouched by updates. EWIDENCJA_DIR overrides it (testing).
USER_DIR = Path(os.environ.get("EWIDENCJA_DIR") or (documents_dir() / "Ewidencja przebiegu" if FROZEN else BASE_DIR))
DATA_DIR = USER_DIR / "data"        # data tables (one JSON file per table)
CONFIG_DIR = USER_DIR / "config"    # configuration
FONT_DIR = BASE_DIR / "fonts"       # optional: put DejaVuSans.ttf + DejaVuSans-Bold.ttf here
SAMPLES_DIR = BASE_DIR / "samples"  # fictional example config/data, copied on the very first start
DATA_FILE = DATA_DIR / "road_data.json"  # default table, created with sample data if missing
CONFIG_FILE = CONFIG_DIR / "config.json"
PROFILE_FILE = CONFIG_DIR / "profile.json"

# The user's fixed details, the same for every table (single-user app): (key, GUI label).
PROFILE_FIELDS = [
    ("driver", "Imię i nazwisko (kierowca)"),
    ("company", "Firma (podatnik)"),
    ("nip", "NIP"),
    ("registration", "Numer rejestracyjny"),
    ("vehicle", "Marka i model pojazdu"),
]
# Fields stored once per table (not per row): (key, GUI label).
TABLE_FIELDS = [
    ("title", "Tytuł"),
    ("period_from", "Okres od"),
    ("period_to", "Okres do"),
    ("start_odometer", "Stan licznika na początek (km)"),  # car's counter reading before the first trip
]
# Fields of each row (one work trip): (key, GUI label). All are required.
# The driver isn't asked per trip: it's the profile's full name.
ROW_FIELDS = [
    ("date", "Data"),
    ("route_from", "Skąd"),
    ("route_to", "Dokąd"),
    ("purpose", "Cel wyjazdu"),
    ("length_km", "Liczba km"),
]
DEFAULT_TITLE = "Ewidencja przebiegu pojazdu"

# Row fields whose values must be picked from lists in config/config.json.
DROPDOWN_FIELDS = ["route_from", "route_to", "purpose"]
# Config list each field takes its values from, when it isn't the field's own name:
# From and To share one list of addresses.
CONFIG_KEY = {"route_from": "places", "route_to": "places"}

# Written to config/config.json if it doesn't exist: list name -> allowed values. Empty, so a
# fresh install starts clean; the user fills the lists in the app (Ustawienia > Adresy…, Cele wyjazdu…).
# Other row or table field keys can be added too (e.g. "driver", "registration") to make them dropdowns.
DEFAULT_CONFIG = {"places": [], "purpose": []}

# Parts of a structured address in config.json "places": (key, GUI label).
PLACE_FIELDS = [
    ("name", "Nazwa (opcjonalnie)"),
    ("street", "Ulica"),
    ("number", "Nr budynku"),
    ("apartment", "Nr lokalu"),
    ("postal_code", "Kod pocztowy"),
    ("city", "Miejscowość"),
]


def place_text(place):
    """One-line address, name first if given: "Biuro, ul. Złota 1/2, 00-120 Warszawa".
    Plain-text entries pass through."""
    if not isinstance(place, dict):
        return str(place)
    get = lambda k: str(place.get(k) or "").strip()
    street = " ".join(x for x in (get("street"), get("number")) if x)
    if get("apartment"):
        street += f"/{get('apartment')}"
    city = " ".join(x for x in (get("postal_code"), get("city")) if x)
    return ", ".join(x for x in (get("name"), street, city) if x)


def field_choices(config):
    """Map config lists to fields as display texts: {"places": [...]} feeds both route_from and route_to."""
    texts = {k: [place_text(v) for v in values] for k, values in config.items()}
    choices = {k: v for k, v in texts.items() if k not in CONFIG_KEY.values()}
    for field, list_name in CONFIG_KEY.items():
        if list_name in texts:
            choices[field] = texts[list_name]
    return choices


# --- numbers & dates ----------------------------------------------------------
def parse_km(value):
    """Parse a kilometre value typed by a user ("45230", "12,5", "45 230.4").

    Returns None for an empty value; raises ValueError if it isn't a non-negative number.
    """
    text = str(value if value is not None else "").strip().replace(" ", "").replace(",", ".")
    if not text:
        return None
    number = float(text)
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"not a valid number of kilometres: {value!r}")
    return number


def fmt_km(value):
    """Format kilometres: whole numbers without decimals, otherwise one decimal."""
    value = round(value, 1)
    return f"{value:.0f}" if value == int(value) else f"{value:.1f}"


def fmt_km_pl(value):
    """Kilometres the Polish way: decimal comma ("45272,5")."""
    return fmt_km(value).replace(".", ",")


def parse_date(value):
    """Parse "2026-11-03" or "3.11.2026" / "03.11.2026". Returns a date, None if empty; ValueError if invalid."""
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"not a valid date (use YYYY-MM-DD or DD.MM.YYYY): {value!r}")


def fmt_date_pl(value):
    """ISO date -> "03.11.2026"; anything unparsable is shown as it is."""
    try:
        d = parse_date(value)
    except ValueError:
        return str(value)
    return d.strftime("%d.%m.%Y") if d else ""


# --- odometer -------------------------------------------------------------------
def odometer_readings(start, rows):
    """(start, end) counter readings for each trip; each trip starts where the previous one ended."""
    readings = []
    current = start
    for r in rows:
        end = round(current + r["length_km"], 3)  # rounding stops float drift (0.1 + 0.2 ...)
        readings.append((current, end))
        current = end
    return readings


def start_odometer(fields):
    """The table's starting odometer as a number; ValueError with a readable message if missing/invalid."""
    raw = (fields or {}).get("start_odometer", "")
    try:
        value = parse_km(raw)
    except ValueError:
        raise ValueError(f"Stan licznika na początek nie jest prawidłową liczbą: {raw!r}")
    if value is None:
        raise ValueError("Nie podano stanu licznika na początek. Wpisz go w danych ewidencji.")
    return value


def plural(n, one, few, many):
    """Polish plural form: 1 przejazd, 2-4 przejazdy (except 12-14), 5+ przejazdów."""
    if n == 1:
        return one
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return few
    return many


# --- files ----------------------------------------------------------------------
def install_samples():
    """First start (e.g. a fresh clone, where config/ and data/ are git-ignored): copy the
    example files from samples/ into config/ and data/. Only runs while config/config.json
    doesn't exist, and never overwrites a file. Returns the list of copied files."""
    if CONFIG_FILE.exists() or not SAMPLES_DIR.is_dir():
        return []
    copied = []
    for src in sorted(SAMPLES_DIR.rglob("*.json")):
        dst = USER_DIR / src.relative_to(SAMPLES_DIR)
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            copied.append(dst)
    return copied



def load_config(path=CONFIG_FILE):
    """Read the allowed values per field. Creates the file from DEFAULT_CONFIG if missing."""
    path = Path(path)
    if not path.exists():
        save_data(DEFAULT_CONFIG, path)
        return {k: list(v) for k, v in DEFAULT_CONFIG.items()}
    with open(path, encoding="utf-8") as f:
        config = json.load(f)
    if not isinstance(config, dict):
        raise ValueError(f"{path}: oczekiwano obiektu JSON, np. {{\"places\": [\"adres\", ...]}}")
    for key, values in config.items():
        if not isinstance(values, list):  # an empty list is fine: "not filled in yet"
            raise ValueError(f"{path}: \"{key}\" musi być listą dozwolonych wartości")
    # Structured entries (addresses) stay dicts of text; everything else becomes text.
    norm = lambda v: {k: "" if x is None else str(x) for k, x in v.items()} if isinstance(v, dict) else str(v)
    return {key: [norm(v) for v in values] for key, values in config.items()}


def save_config(config, path=CONFIG_FILE):
    save_data(config, path)


def load_profile(path=PROFILE_FILE):
    """The user's fixed details. Creates the file with empty values if missing, so the keys are visible."""
    path = Path(path)
    empty = {key: "" for key, _ in PROFILE_FIELDS}
    if not path.exists():
        save_data(empty, path)
        return empty
    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    if not isinstance(profile, dict):
        raise ValueError(f"{path}: oczekiwano obiektu JSON, np. {{\"driver\": \"...\", \"nip\": \"...\"}}")
    return {**empty, **{k: "" if v is None else str(v) for k, v in profile.items()}}


def save_profile(profile, path=PROFILE_FILE):
    save_data(profile, path)


def missing_profile_fields(profile):
    """Labels of profile fields that are still empty."""
    return [label for key, label in PROFILE_FIELDS if not str(profile.get(key, "")).strip()]


def new_table(rows=None):
    """An in-memory table: {"fields": {key: text}, "rows": [row, ...]}."""
    return {"fields": {key: "" for key, _ in TABLE_FIELDS}, "rows": rows if rows is not None else []}


def load_table(path=DATA_FILE):
    """Read a table file and return {"fields": {...}, "rows": [...]}.

    File format: {"fields": {"title": ..., ...}, "rows": [...]}. An older file that is
    just a list of rows is accepted too (its fields start empty).
    Only the default table is created (empty) when missing; any other missing file
    raises FileNotFoundError rather than silently becoming a new empty log.
    """
    path = Path(path)
    if not path.exists() and path.resolve() == DATA_FILE:
        table = new_table()
        save_table(table, path)
        return table
    with open(path, encoding="utf-8") as f:
        content = json.load(f)
    if isinstance(content, list):  # old format: rows only
        content = {"rows": content}
    if not isinstance(content, dict) or not isinstance(content.get("rows"), list):
        raise ValueError(f"{path}: oczekiwano {{\"fields\": {{...}}, \"rows\": [...]}} lub listy przejazdów")
    fields = content.get("fields")
    if fields is None:
        fields = {}
    if not isinstance(fields, dict):
        raise ValueError(f"{path}: \"fields\" musi być obiektem")
    table = new_table(_validate_rows(content["rows"], path))
    # Keep unknown keys too, so nothing in the file is lost on save.
    table["fields"].update({k: "" if v is None else str(v) for k, v in fields.items()})
    return table


def save_table(table, path=DATA_FILE):
    save_data({"fields": table["fields"], "rows": table["rows"]}, path)


def _validate_rows(rows, path):
    for n, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            raise ValueError(f"{path}: wpis {n} nie jest obiektem")
        if "length_km" not in r:
            raise ValueError(f"{path}: we wpisie {n} brakuje length_km")
        try:
            r["length_km"] = float(r["length_km"])
        except (TypeError, ValueError):
            raise ValueError(f"{path}: wpis {n} ma nieliczbowe length_km: {r['length_km']!r}")
        for key, _ in ROW_FIELDS:  # rows from older versions lack the newer fields
            r.setdefault(key, "")
    return rows


def save_data(data, path=DATA_FILE):
    """Write data to a JSON file (via a temp file, so a crash can't leave it half-written)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


# --- PDF ------------------------------------------------------------------------
# ReportLab's built-in Helvetica can't draw Polish letters (ą ć ę ł ń ś ź ż), so a
# TrueType font is embedded. First pair found wins.
_WINDOWS_FONTS = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
FONT_CANDIDATES = [
    (FONT_DIR / "DejaVuSans.ttf", FONT_DIR / "DejaVuSans-Bold.ttf"),                       # bundled with the app
    (_WINDOWS_FONTS / "arial.ttf", _WINDOWS_FONTS / "arialbd.ttf"),                         # Windows
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
     Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),                         # Debian/Ubuntu
    (Path("/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf"),
     Path("/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf")),                       # Fedora
    (Path("/usr/share/fonts/TTF/DejaVuSans.ttf"), Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf")),  # Arch
    (Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
     Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")),
    (Path("/Library/Fonts/Arial.ttf"), Path("/Library/Fonts/Arial Bold.ttf")),              # macOS
]
FONT, FONT_BOLD = "ReportFont", "ReportFont-Bold"
_font_file = None


def register_fonts():
    """Register the first available Unicode TrueType font pair; returns the regular font's path."""
    global _font_file
    if _font_file:
        return _font_file
    for regular, bold in FONT_CANDIDATES:
        if regular.is_file() and bold.is_file():
            pdfmetrics.registerFont(TTFont(FONT, str(regular)))
            pdfmetrics.registerFont(TTFont(FONT_BOLD, str(bold)))
            # So <b> inside Paragraph text uses the bold file.
            registerFontFamily(FONT, normal=FONT, bold=FONT_BOLD, italic=FONT, boldItalic=FONT_BOLD)
            _font_file = regular
            return regular
    raise RuntimeError("Nie znaleziono czcionki TrueType z polskimi znakami. "
                       f"Umieść pliki DejaVuSans.ttf i DejaVuSans-Bold.ttf w folderze {FONT_DIR} (fonts).")


def pdf_styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("title", parent=base["Title"], fontName=FONT_BOLD, fontSize=16, leading=20),
        "normal": ParagraphStyle("normal", parent=base["Normal"], fontName=FONT, fontSize=9.5, leading=12),
        "small": ParagraphStyle("small", parent=base["Normal"], fontName=FONT, fontSize=8, leading=10,
                                textColor=colors.grey),
        "cell": ParagraphStyle("cell", fontName=FONT, fontSize=8.5, leading=10),
        "cell_r": ParagraphStyle("cell_r", fontName=FONT, fontSize=8.5, leading=10, alignment=TA_RIGHT),
        "cell_c": ParagraphStyle("cell_c", fontName=FONT, fontSize=8.5, leading=10, alignment=TA_CENTER),
        "date": ParagraphStyle("date", fontName=FONT, fontSize=8, leading=10, alignment=TA_CENTER),
        "route": ParagraphStyle("route", fontName=FONT, fontSize=8, leading=9.5),
        "head": ParagraphStyle("head", fontName=FONT_BOLD, fontSize=8, leading=9.5, alignment=TA_CENTER),
        "total": ParagraphStyle("total", fontName=FONT_BOLD, fontSize=8.5, leading=10, alignment=TA_RIGHT),
    }


def P(text, style):
    """Paragraph with user text escaped (&, <, >) and line breaks kept."""
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)


def build_details(fields, profile, start, end, total, st):
    """Header block: profile + table data (always listed, so blanks are visible / can be filled by hand)."""
    period_from, period_to = fmt_date_pl(fields.get("period_from", "")), fmt_date_pl(fields.get("period_to", ""))
    period = f"{period_from} – {period_to}" if period_from or period_to else ""
    items = [
        ("Podatnik", profile.get("company", "")),
        ("NIP", profile.get("nip", "")),
        ("Numer rejestracyjny pojazdu", profile.get("registration", "")),
        ("Marka i model pojazdu", profile.get("vehicle", "")),
        ("Okres prowadzenia ewidencji", period),
        ("Stan licznika na początek okresu", f"{fmt_km_pl(start)} km"),
        ("Stan licznika na koniec okresu", f"{fmt_km_pl(end)} km"),
        ("Liczba km przejechanych w okresie", f"{fmt_km_pl(total)} km"),
    ]
    data = [[Paragraph(f"<b>{escape(label)}:</b>", st["normal"]), P(value, st["normal"])] for label, value in items]
    table = Table(data, colWidths=[6 * cm, 12 * cm], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (0, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("LINEBELOW", (1, 0), (1, -1), 0.25, colors.lightgrey),  # lines to write on if blank
    ]))
    return table


ROUTE_COL = 2  # route column: "from" on top, "to" below
ODO_COL = 5    # odometer column: start reading on top, end reading below
SPLIT_COLS = (ROUTE_COL, ODO_COL)  # columns split horizontally; all others span both rows of a trip
KM_COL = 4     # distance column
# cm, 18 cm in total. Route is wide enough for typical one-line addresses; the others are as narrow
# as their content allows without breaking words ("03.11.2026", "Liczba km", trip no. "999").
COL_WIDTHS = [1.0, 2.0, 6.2, 2.9, 1.5, 2.1, 2.3]
MAX_TRIPS_PER_PAGE = 15  # readability limit; fewer fit when routes/purposes wrap onto several lines
PAGE_SUMMARY = ["Suma km na tej stronie", "Z przeniesienia (poprzednie strony)", "Razem"]


def build_page_table(rows, readings, first_no, carried, st, driver=""):
    """Trips table for one PDF page, ending with three summary rows:
    km on this page, km carried over from previous pages, and their sum.

    Every trip takes two table rows. The route and odometer cells are split horizontally
    (from / to, start reading / end reading); all other columns span both rows. A trip's end
    reading therefore sits right above the next trip's (equal) start reading.
    """
    head = lambda text: P(text, st["head"])
    data = [
        [head("Lp."), head("Data wyjazdu"), head("Trasa – skąd"), head("Cel wyjazdu"),
         head("Liczba km"), head("Stan licznika – początek"), head("Imię i nazwisko kierowcy")],
        ["", "", head("Trasa – dokąd"), "", "", head("Stan licznika – koniec"), ""],
    ]
    for n, (r, (trip_start, trip_end)) in enumerate(zip(rows, readings), first_no):
        data.append([P(n, st["cell_c"]), P(fmt_date_pl(r.get("date", "")), st["date"]),
                     P(r.get("route_from", ""), st["route"]),
                     P(r.get("purpose", ""), st["cell"]), P(fmt_km_pl(r["length_km"]), st["cell_r"]),
                     # a driver stored on the trip (older files) wins over the profile name
                     P(fmt_km_pl(trip_start), st["cell_r"]), P(r.get("driver") or driver, st["cell"])])
        data.append(["", "", P(r.get("route_to", ""), st["route"]), "", "", P(fmt_km_pl(trip_end), st["cell_r"]), ""])

    page_km = round(sum(r["length_km"] for r in rows), 3)
    first_summary = len(data)
    for label, km in zip(PAGE_SUMMARY, [page_km, carried, round(page_km + carried, 3)]):
        data.append([P(label, st["total"]), "", "", "", P(fmt_km_pl(km), st["total"]), "", ""])

    table = Table(data, colWidths=[w * cm for w in COL_WIDTHS])
    commands = [
        ("FONTNAME", (0, 0), (-1, -1), FONT),  # also for empty cells, so Helvetica isn't pulled in
        ("BACKGROUND", (0, 0), (-1, 1), colors.HexColor("#EEEEEE")),
        ("LINEBELOW", (0, 1), (-1, 1), 1.2, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        # summary rows: label across the first four columns, km under "Liczba km"
        ("LINEABOVE", (0, first_summary), (-1, first_summary), 1.2, colors.black),
        ("BACKGROUND", (0, first_summary), (-1, -1), colors.HexColor("#F5F5F5")),
        ("BACKGROUND", (0, len(data) - 1), (-1, -1), colors.HexColor("#E4E4E4")),
    ]
    for top in range(0, first_summary, 2):
        for col in range(len(COL_WIDTHS)):
            if col not in SPLIT_COLS:
                commands.append(("SPAN", (col, top), (col, top + 1)))
        for col in SPLIT_COLS:  # lighter line inside a split cell (from/to, start/end)
            commands.append(("LINEBELOW", (col, top), (col, top), 0.25, colors.grey))
    for row in range(first_summary, len(data)):
        commands.append(("SPAN", (0, row), (KM_COL - 1, row)))
        commands.append(("SPAN", (KM_COL + 1, row), (-1, row)))
    table.setStyle(TableStyle(commands))
    return table


MONTHS_PL = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec",
             "lipiec", "sierpień", "wrzesień", "październik", "listopad", "grudzień"]
BLANK = "………………"  # left in the closing sentence when a value is unknown, to fill in by hand


def closing_month(fields, rows):
    """Month the log ends in: "Okres do", else the latest valid trip date, else None."""
    end = parse_date(fields.get("period_to"))  # already validated by generate_report
    if end:
        return end
    dates = []
    for r in rows:
        try:
            d = parse_date(r.get("date"))
        except ValueError:
            d = None
        if d:
            dates.append(d)
    return max(dates) if dates else None


FORBIDDEN_IN_FILE_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def pdf_file_name(fields, rows=()):
    """Suggested PDF file name, in Polish: the log's title ("Ewidencja przebiegu pojazdu – listopad 2026.pdf").
    Without a title: the default title plus the month and year of the period, when known."""
    title = (fields.get("title") or "").strip()
    if not title:
        try:
            month = closing_month(fields, rows)
        except ValueError:  # invalid "Okres do": no month, just the default title
            month = None
        title = f"{DEFAULT_TITLE} – {MONTHS_PL[month.month - 1]} {month.year}" if month else DEFAULT_TITLE
    name = FORBIDDEN_IN_FILE_NAMES.sub("-", title)  # characters Windows doesn't allow in file names
    name = " ".join(name.split()).strip(" .")[:120].rstrip(" .")  # no trailing dots/spaces, sane length
    return f"{name or DEFAULT_TITLE}.pdf"


def closing_sentence(end_reading, month_date, st):
    """ "Stan licznika … km na koniec miesiąca … roku …" for the page footer."""
    month = MONTHS_PL[month_date.month - 1] if month_date else BLANK
    year = str(month_date.year) if month_date else BLANK
    return Paragraph(f"Stan licznika <b>{fmt_km_pl(end_reading)} km</b> na koniec miesiąca <b>{month}</b> "
                     f"roku <b>{year}</b>", st["normal"])


# Page footer, drawn at the bottom of every page (y positions from the bottom edge of the page):
#   Stan licznika … na koniec miesiąca … roku …            ____________________
#   Nr rej. WX 12345 · Strona 1 z 2                            Podpis podatnika
MARGIN_X = 1.5 * cm
FOOTER_Y = 2.0 * cm           # baseline of the closing sentence; the signature line is level with it
FOOTER_INFO_Y = 1.35 * cm     # small second row: registration + page number (left), signature label (right)
BOTTOM_MARGIN = 3.4 * cm      # keeps the tables clear of the footer (incl. space to sign above the line)
SIGN_WIDTH = 6.5 * cm


def draw_page_footer(canvas, sentence, info):
    """The one page footer: closing sentence, signature line and "Nr rej. … · Strona N z M"."""
    page_w = A4[0]
    canvas.saveState()
    _, h = sentence.wrapOn(canvas, page_w - 2 * MARGIN_X - SIGN_WIDTH - 1 * cm, 2 * cm)
    sentence.drawOn(canvas, MARGIN_X, FOOTER_Y - h + 3)  # one-line paragraph: its baseline lands on FOOTER_Y
    x1, x2 = page_w - MARGIN_X - SIGN_WIDTH, page_w - MARGIN_X
    canvas.setLineWidth(0.5)
    canvas.line(x1, FOOTER_Y, x2, FOOTER_Y)
    canvas.setFont(FONT, 8)
    canvas.setFillColor(colors.grey)
    canvas.drawCentredString((x1 + x2) / 2, FOOTER_INFO_Y, "Podpis podatnika")
    canvas.drawString(MARGIN_X, FOOTER_INFO_Y, info)
    canvas.restoreState()


def paginate(rows, readings, st, driver, width, first_height, other_height):
    """Split trips into pages: (first index, count, km carried over from previous pages) per page.

    A page takes as many trips as fit (at most MAX_TRIPS_PER_PAGE), measuring the real table
    height so long, wrapping texts never overflow.
    """
    pages, i, carried = [], 0, 0.0

    def height(n):
        t = build_page_table(rows[i:i + n], readings[i:i + n], i + 1, carried, st, driver)
        return t.wrap(width, 10 ** 6)[1]

    while True:
        avail = other_height if pages else first_height
        n = 0
        while i + n < len(rows) and n < MAX_TRIPS_PER_PAGE and height(n + 1) <= avail:
            n += 1
        if n == 0 and i < len(rows):
            n = 1  # a single trip taller than a page: let ReportLab split it rather than loop forever
        last = i + n >= len(rows)
        pages.append((i, n, carried))
        carried = round(carried + sum(r["length_km"] for r in rows[i:i + n]), 3)
        i += n
        if last:
            return pages


def generate_report(filename="road_report.pdf", rows=None, fields=None, profile=None):
    if rows is None:
        table = load_table()
        rows, fields = table["rows"], table["fields"]
    fields = fields or {}
    if profile is None:
        profile = load_profile(PROFILE_FILE)
    # Validate everything before creating the PDF file.
    start = start_odometer(fields)
    for key in ("period_from", "period_to"):
        try:
            parse_date(fields.get(key))
        except ValueError:
            raise ValueError(f'Pole "{dict(TABLE_FIELDS)[key]}" nie zawiera prawidłowej daty: {fields.get(key)!r}')
    p_from, p_to = parse_date(fields.get("period_from")), parse_date(fields.get("period_to"))
    if p_from and p_to and p_from > p_to:
        raise ValueError('Data "Okres od" jest późniejsza niż "Okres do".')
    register_fonts()

    readings = odometer_readings(start, rows)
    end = readings[-1][1] if readings else start
    total = sum(r["length_km"] for r in rows)
    title = (fields.get("title") or "").strip() or DEFAULT_TITLE
    driver = profile.get("driver", "")
    st = pdf_styles()

    doc = SimpleDocTemplate(filename, pagesize=A4, title=title, leftMargin=MARGIN_X, rightMargin=MARGIN_X,
                            topMargin=1.5 * cm, bottomMargin=BOTTOM_MARGIN,
                            initialFontName=FONT)  # canvas default is Helvetica, which has no Polish letters
    header = [
        P(title, st["title"]),
        P(f"Wygenerowano {date.today():%d.%m.%Y}", st["small"]),
        Spacer(1, 0.4 * cm),
        build_details(fields, profile, start, end, total, st),
        Spacer(1, 0.5 * cm),
    ]
    # Space available for tables: the page frame (6pt padding each side) minus the header on page 1.
    width, frame_height = doc.width - 12, doc.height - 12
    used = lambda flowables: sum(f.wrap(width, frame_height)[1] + f.getSpaceBefore() + f.getSpaceAfter()
                                 for f in flowables)
    safety = 6  # pt
    pages = paginate(rows, readings, st, driver, width,
                     first_height=frame_height - used(header) - safety, other_height=frame_height - safety)

    story = list(header)
    for page_no, (first, count, carried) in enumerate(pages):
        if page_no:
            story.append(PageBreak())
        story.append(build_page_table(rows[first:first + count], readings[first:first + count], first + 1,
                                      carried, st, driver))

    month = closing_month(fields, rows)
    registration = (profile.get("registration") or "").strip()

    def on_page(canvas, doc):
        page = f"Strona {doc.page} z {len(pages)}"
        info = f"Nr rej. {registration} · {page}" if registration else page
        # A fresh Paragraph per page: drawing it twice from one object is not supported.
        draw_page_footer(canvas, closing_sentence(end, month, st), info)

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    print(f"Zapisano PDF: {filename}")
    return len(pages)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Tworzy PDF z ewidencją przebiegu pojazdu na podstawie pliku JSON.")
    parser.add_argument("table", nargs="?", default=str(DATA_FILE),
                        help="plik JSON z ewidencją (domyślnie: data/road_data.json)")
    parser.add_argument("-o", "--output", help="plik PDF do zapisania (domyślnie: tytuł ewidencji, np. \"Ewidencja przebiegu pojazdu – listopad 2026.pdf\")")
    args = parser.parse_args()
    install_samples()
    path = Path(args.table)
    try:
        table = load_table(path)
    except FileNotFoundError:
        parser.exit(1, f"błąd: nie znaleziono ewidencji: {path}\n")
    except ValueError as e:  # includes invalid JSON
        parser.exit(1, f"błąd: nie można odczytać {path}: {e}\n")
    try:
        generate_report(args.output or pdf_file_name(table["fields"], table["rows"]), table["rows"], table["fields"])
    except (ValueError, RuntimeError) as e:  # e.g. start odometer not set, no font found
        parser.exit(1, f"błąd: {e}\n")
