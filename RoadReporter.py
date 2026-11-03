"""Road Reporter - vehicle mileage log (ewidencja przebiegu pojazdu) with PDF export via ReportLab.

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
import shutil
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

# Folders live next to this script, regardless of the current working directory.
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"        # data tables (one JSON file per table)
CONFIG_DIR = BASE_DIR / "config"    # configuration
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
    ("notes", "Uwagi"),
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

# Written to config/config.json if it doesn't exist: list name -> allowed values.
# The example values are meant to be replaced by the user. Other row or table field
# keys can be added too (e.g. "driver", "registration") to make them dropdowns.
DEFAULT_CONFIG = {
    "places": [
        {"street": "ul. Złota", "number": "1", "apartment": "", "postal_code": "00-120", "city": "Warszawa"},
        {"street": "ul. Piotrkowska", "number": "10", "apartment": "", "postal_code": "90-001", "city": "Łódź"},
        {"street": "ul. Bohaterów Warszawy", "number": "4", "apartment": "", "postal_code": "05-800", "city": "Pruszków"},
    ],
    "purpose": ["Spotkanie z klientem", "Dostawa towaru", "Odbiór materiałów", "Wizyta w urzędzie"],
}

# Parts of a structured address in config.json "places": (key, GUI label).
PLACE_FIELDS = [
    ("street", "Ulica"),
    ("number", "Nr budynku"),
    ("apartment", "Nr lokalu"),
    ("postal_code", "Kod pocztowy"),
    ("city", "Miejscowość"),
]


def place_text(place):
    """One-line address, e.g. "ul. Złota 1/2, 00-120 Warszawa". Plain-text entries pass through.

    Any other keys in the dict (like the "name" older versions stored) are ignored.
    """
    if not isinstance(place, dict):
        return str(place)
    get = lambda k: str(place.get(k) or "").strip()
    street = " ".join(x for x in (get("street"), get("number")) if x)
    if get("apartment"):
        street += f"/{get('apartment')}"
    city = " ".join(x for x in (get("postal_code"), get("city")) if x)
    return ", ".join(x for x in (street, city) if x)


def field_choices(config):
    """Map config lists to fields as display texts: {"places": [...]} feeds both route_from and route_to."""
    texts = {k: [place_text(v) for v in values] for k, values in config.items()}
    choices = {k: v for k, v in texts.items() if k not in CONFIG_KEY.values()}
    for field, list_name in CONFIG_KEY.items():
        if list_name in texts:
            choices[field] = texts[list_name]
    return choices

# Sample table, written to data/road_data.json only if that file doesn't exist.
SAMPLE_FIELDS = {"title": "", "period_from": "2026-11-01", "period_to": "2026-11-30",
                 "start_odometer": "45230", "notes": ""}
_OFFICE, _LODZ, _PRUSZKOW = "ul. Złota 1, 00-120 Warszawa", "ul. Piotrkowska 10, 90-001 Łódź", \
    "ul. Bohaterów Warszawy 4, 05-800 Pruszków"  # = place_text() of DEFAULT_CONFIG["places"]
SAMPLE_TRIPS = [
    {"date": "2026-11-03", "route_from": _OFFICE, "route_to": _LODZ, "purpose": "Spotkanie z klientem", "length_km": 135.0},
    {"date": "2026-11-03", "route_from": _LODZ, "route_to": _OFFICE, "purpose": "Spotkanie z klientem", "length_km": 136.5},
    {"date": "2026-11-05", "route_from": _OFFICE, "route_to": _PRUSZKOW, "purpose": "Odbiór materiałów", "length_km": 21.0},
]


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
        dst = BASE_DIR / src.relative_to(SAMPLES_DIR)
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
    Only the default table is created (with sample data) when missing; any other
    missing file raises FileNotFoundError rather than silently becoming sample data.
    """
    path = Path(path)
    if not path.exists() and path.resolve() == DATA_FILE:
        table = new_table([dict(r) for r in SAMPLE_TRIPS])
        table["fields"].update(SAMPLE_FIELDS)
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
    if (fields.get("notes") or "").strip():
        items.append(("Uwagi", fields["notes"].strip()))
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
# as their content allows without breaking words ("03.11.2026", "Liczba km", "Podpis", trip no. "999").
COL_WIDTHS = [1.0, 2.0, 5.2, 2.4, 1.5, 2.1, 2.3, 1.5]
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
         head("Liczba km"), head("Stan licznika – początek"), head("Imię i nazwisko kierowcy"), head("Podpis")],
        ["", "", head("Trasa – dokąd"), "", "", head("Stan licznika – koniec"), "", ""],
    ]
    for n, (r, (trip_start, trip_end)) in enumerate(zip(rows, readings), first_no):
        data.append([P(n, st["cell_c"]), P(fmt_date_pl(r.get("date", "")), st["date"]),
                     P(r.get("route_from", ""), st["route"]),
                     P(r.get("purpose", ""), st["cell"]), P(fmt_km_pl(r["length_km"]), st["cell_r"]),
                     # a driver stored on the trip (older files) wins over the profile name
                     P(fmt_km_pl(trip_start), st["cell_r"]), P(r.get("driver") or driver, st["cell"]), ""])
        data.append(["", "", P(r.get("route_to", ""), st["route"]), "", "", P(fmt_km_pl(trip_end), st["cell_r"]), "", ""])

    page_km = round(sum(r["length_km"] for r in rows), 3)
    first_summary = len(data)
    for label, km in zip(PAGE_SUMMARY, [page_km, carried, round(page_km + carried, 3)]):
        data.append([P(label, st["total"]), "", "", "", P(fmt_km_pl(km), st["total"]), "", "", ""])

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


def paginate(rows, readings, st, driver, width, first_height, other_height, tail_height):
    """Split trips into pages: (first index, count, km carried over from previous pages) per page.

    A page takes as many trips as fit (at most MAX_TRIPS_PER_PAGE), measuring the real table
    height so long, wrapping texts never overflow. The last page must also fit the signature.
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
        if last and n > 1 and height(n) + tail_height > avail:
            n -= 1  # leave room for the signature: move the last trip to a new page
            last = False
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

    doc = SimpleDocTemplate(filename, pagesize=A4, title=title, leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.5 * cm, bottomMargin=2 * cm,
                            initialFontName=FONT)  # canvas default is Helvetica, which has no Polish letters
    signature = Table([["", P("Podpis podatnika", st["small"])]], colWidths=[11 * cm, 7 * cm])
    signature.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), FONT),
                                   ("LINEABOVE", (1, 0), (1, 0), 0.5, colors.black),
                                   ("ALIGN", (1, 0), (1, 0), "CENTER")]))
    header = [
        P(title, st["title"]),
        P(f"Wygenerowano {date.today():%d.%m.%Y}", st["small"]),
        Spacer(1, 0.4 * cm),
        build_details(fields, profile, start, end, total, st),
        Spacer(1, 0.5 * cm),
    ]
    tail = [Spacer(1, 1.6 * cm), signature]

    # Space available for tables: the page frame (6pt padding each side) minus the header on page 1.
    width, frame_height = doc.width - 12, doc.height - 12
    used = lambda flowables: sum(f.wrap(width, frame_height)[1] + f.getSpaceBefore() + f.getSpaceAfter()
                                 for f in flowables)
    safety = 6  # pt
    pages = paginate(rows, readings, st, driver, width,
                     first_height=frame_height - used(header) - safety,
                     other_height=frame_height - safety, tail_height=used(tail))

    story = list(header)
    for page_no, (first, count, carried) in enumerate(pages):
        if page_no:
            story.append(PageBreak())
        story.append(build_page_table(rows[first:first + count], readings[first:first + count], first + 1,
                                      carried, st, driver))
    story += tail

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont(FONT, 8)
        canvas.drawRightString(A4[0] - 1.5 * cm, 1.2 * cm, f"Strona {doc.page} z {len(pages)}")
        canvas.drawString(1.5 * cm, 1.2 * cm, f"{title} – {profile.get('registration', '')}".rstrip(" –"))
        canvas.restoreState()

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    print(f"Zapisano PDF: {filename}")
    return len(pages)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Tworzy PDF z ewidencją przebiegu pojazdu na podstawie pliku JSON.")
    parser.add_argument("table", nargs="?", default=str(DATA_FILE),
                        help="plik JSON z ewidencją (domyślnie: data/road_data.json)")
    parser.add_argument("-o", "--output", help="plik PDF do zapisania (domyślnie: <nazwa ewidencji>_ewidencja.pdf)")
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
        generate_report(args.output or f"{path.stem}_ewidencja.pdf", table["rows"], table["fields"])
    except (ValueError, RuntimeError) as e:  # e.g. start odometer not set, no font found
        parser.exit(1, f"błąd: {e}\n")
