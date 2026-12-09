"""Small fixed example log used by several tests (the app itself starts empty)."""

SAMPLE_FIELDS = {"title": "", "period_from": "2026-11-01", "period_to": "2026-11-30", "start_odometer": "45230"}

_OFFICE = "ul. Złota 1, 00-120 Warszawa"
_LODZ = "ul. Piotrkowska 10, 90-001 Łódź"
_PRUSZKOW = "ul. Bohaterów Warszawy 4, 05-800 Pruszków"
SAMPLE_TRIPS = [
    {"date": "2026-11-03", "route_from": _OFFICE, "route_to": _LODZ, "purpose": "Spotkanie z klientem", "length_km": 135.0},
    {"date": "2026-11-03", "route_from": _LODZ, "route_to": _OFFICE, "purpose": "Spotkanie z klientem", "length_km": 136.5},
    {"date": "2026-11-05", "route_from": _OFFICE, "route_to": _PRUSZKOW, "purpose": "Odbiór materiałów", "length_km": 21.0},
]


def sample_table():
    """A fresh copy of the example log: {"fields": ..., "rows": ...}."""
    return {"fields": dict(SAMPLE_FIELDS), "rows": [dict(r) for r in SAMPLE_TRIPS]}
