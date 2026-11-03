# Road Reporter – ewidencja przebiegu pojazdu

A small desktop app (Python + Tkinter) for keeping a Polish vehicle mileage log
(*ewidencja przebiegu pojazdu*) and exporting it to PDF for tax purposes.
The interface and the generated PDF are in Polish; the code is in English.

## Features

- One log ("ewidencja") per JSON file – e.g. one per month; open, create, copy, recent list.
- Trips: date, from / to, purpose, distance. Odometer readings are calculated: each trip
  starts where the previous one ended, beginning with the log's starting odometer.
- Addresses and trip purposes are picked from searchable lists managed in the app
  (*Ustawienia > Adresy… / Cele wyjazdu…*, or the **+** button in the trip dialog).
- Your fixed details (name, company, NIP, registration, vehicle) are stored once in a profile.
- PDF: Polish layout, at most 15 trips per page, per-page totals (*Suma km na tej stronie*,
  *Z przeniesienia*, *Razem*), split cells for route (from/to) and odometer (start/end),
  embedded TrueType font for Polish characters, signature line.

## Setup

Requires Python 3 with Tkinter (on Ubuntu: `sudo apt install python3-tk`).

```
python -m venv .road-reporter-venv
.road-reporter-venv\Scripts\python.exe -m pip install -r requirements.txt     # Windows
.road-reporter-venv/bin/python -m pip install -r requirements.txt             # Linux/macOS
```

## Running

```
.road-reporter-venv\Scripts\python.exe RoadReporterGUI.py
```

On the first start the fictional example data from `samples/` is copied into `config/` and
`data/`, so you can try everything right away. Then replace it with your own details in
*Ustawienia > Profil…* and *Ustawienia > Adresy…*, and start a real log with *Plik > Nowa ewidencja…*.

Command-line PDF export: `python RoadReporter.py data\road_data.json -o ewidencja.pdf`

## Files

| Path | Contents |
|---|---|
| `RoadReporterGUI.py` | the application window |
| `RoadReporter.py` | data model, file handling, PDF generation, command-line export |
| `Dialogs.py` | dialogs: address form, list manager, … |
| `SearchableSelect.py` | searchable dropdown for long lists |
| `samples/` | fictional example config and logs (copied on first start) |
| `config/` | your lists (`config.json`), profile (`profile.json`), app state – **not in git** |
| `data/` | your logs – **not in git** |
| `tests/` | test suite |

`config/` and `data/` are git-ignored on purpose: they hold personal data (name, NIP,
plates, addresses, trips).

## Tests

```
.road-reporter-venv\Scripts\python.exe tests\run_tests.py          # all tests
.road-reporter-venv\Scripts\python.exe tests\run_tests.py pages     # selected tests
```

GUI tests open windows for a moment – don't click while they run. Optional:
`pip install -r requirements-dev.txt` (PyMuPDF) enables the checks that read text back from
generated PDFs; without it they are skipped.

## Note

The PDF layout follows the usual contents of a mileage log for VAT purposes in Poland.
Check the current requirements with your accountant before relying on it.
