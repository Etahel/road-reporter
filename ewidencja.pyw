"""Ewidencja przebiegu pojazdu – start the application.

Double-click this file (or run: python ewidencja.pyw). The .pyw extension makes Windows start it
without a console window.

A double-click runs it with the system Python, which usually doesn't have the app's libraries
(ReportLab). In that case it restarts itself with the Python from the project's virtual
environment (.road-reporter-venv), or shows a readable error if there is none.
"""

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VENV_PYTHONW = HERE / ".road-reporter-venv" / ("Scripts/pythonw.exe" if os.name == "nt" else "bin/python")


def fail(message):
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Ewidencja przebiegu pojazdu", message)
        root.destroy()
    except Exception:
        print(message, file=sys.stderr)
    sys.exit(1)


try:
    import reportlab  # noqa: F401  (the PDF library: only present in the right Python)
except ImportError:
    running_venv = Path(sys.executable).resolve().parent.parent == VENV_PYTHONW.resolve().parent.parent
    if VENV_PYTHONW.exists() and not running_venv:
        subprocess.Popen([str(VENV_PYTHONW), str(Path(__file__).resolve())], cwd=str(HERE))
        sys.exit(0)
    fail("Brakuje biblioteki ReportLab potrzebnej do tworzenia PDF.\n\n"
         f"Zainstaluj ją poleceniem:\n{VENV_PYTHONW} -m pip install -r requirements.txt")

sys.path.insert(0, str(HERE))  # find the app modules wherever it's started from
from ewidencja_gui import main  # noqa: E402

main()
