"""Build the Windows program and its installer.

    .road-reporter-venv\\Scripts\\python.exe packaging\\build.py

1. PyInstaller -> build\\dist\\Ewidencja\\Ewidencja.exe (Python and all libraries included, NO sample data)
2. Self-tests of the built exe (in temporary folders, never the real Documents):
   - it generates a PDF (from a copy of samples/ made just for the test)
   - a fresh start creates only empty files: no addresses, purposes, profile or trips
3. Inno Setup  -> build\\installer\\Ewidencja-instalator-<version>.exe  (the file to hand over)

Needs: pip install -r requirements-dev.txt (PyInstaller) and Inno Setup 6 (winget install JRSoftware.InnoSetup).
The version comes from APP_VERSION in ewidencja_core.py – raise it before building an update.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"


def app_version():
    text = (ROOT / "ewidencja_core.py").read_text(encoding="utf-8")
    return re.search(r'^APP_VERSION = "([^"]+)"', text, re.M).group(1)


def find_iscc():
    candidates = [shutil.which("ISCC"),
                  Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
                  Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6" / "ISCC.exe",
                  Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6" / "ISCC.exe"]
    for c in candidates:
        if c and Path(c).is_file():
            return str(c)
    sys.exit("Inno Setup 6 not found. Install it: winget install JRSoftware.InnoSetup")


def run(cmd):
    print("\n>", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, cwd=ROOT)


def main():
    version = app_version()
    print(f"Building Ewidencja {version}")
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
         "--name", "Ewidencja",
         "--icon", ROOT / "assets" / "ewidencja.ico",
         "--add-data", f"{ROOT / 'assets'}{os.pathsep}assets",  # no samples/: a fresh install starts empty
         "--distpath", BUILD / "dist", "--workpath", BUILD / "work", "--specpath", BUILD,
         ROOT / "ewidencja.pyw"])
    exe = BUILD / "dist" / "Ewidencja" / "Ewidencja.exe"
    if list((BUILD / "dist" / "Ewidencja").rglob("samples")):
        sys.exit("Build check FAILED: sample data ended up in the program folder.")

    selftest_pdf(exe)
    selftest_fresh_start(exe)

    run([find_iscc(), f"/DAppVersion={version}", ROOT / "packaging" / "ewidencja.iss"])
    installer = BUILD / "installer" / f"Ewidencja-instalator-{version}.exe"
    print(f"\nDone. Installer to hand over: {installer}  ({installer.stat().st_size / 2**20:.1f} MB)")


def selftest_pdf(exe):
    """The frozen program must produce a PDF. Its data folder gets a copy of samples/ just for this."""
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / "data"
        shutil.copytree(ROOT / "samples", data)
        pdf = Path(tmp) / "selftest.pdf"
        result = subprocess.run([str(exe), "--selftest-pdf", str(pdf)],
                                env={**os.environ, "EWIDENCJA_DIR": str(data)}, timeout=120)
        error = pdf.with_suffix(".error.txt")
        if result.returncode != 0 or not pdf.is_file() or pdf.stat().st_size < 2000:
            sys.exit("Self-test FAILED: the built exe could not create a PDF. "
                     + (error.read_text(encoding="utf-8") if error.exists() else f"exit code {result.returncode}"))
        print(f"\nSelf-test OK: the built exe created a {pdf.stat().st_size // 1024} kB PDF")


def selftest_fresh_start(exe):
    """Start the frozen program on an empty data folder (like a new user) and check what it creates."""
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / "data"
        proc = subprocess.Popen([str(exe)], env={**os.environ, "EWIDENCJA_DIR": str(data)})
        expected = [data / "config" / "config.json", data / "config" / "profile.json", data / "data" / "road_data.json"]
        try:
            deadline = time.time() + 60
            while time.time() < deadline and not all(p.exists() for p in expected):
                time.sleep(0.5)
            time.sleep(1)  # let the writes finish
        finally:
            proc.kill()
            proc.wait()
        missing = [p.name for p in expected if not p.exists()]
        if missing:
            sys.exit(f"Fresh-start self-test FAILED: the program didn't create {missing}")
        config = json.loads(expected[0].read_text(encoding="utf-8"))
        profile = json.loads(expected[1].read_text(encoding="utf-8"))
        log = json.loads(expected[2].read_text(encoding="utf-8"))
        problems = []
        if any(config.get(k) for k in config):
            problems.append(f"lists not empty: {config}")
        if any(profile.values()):
            problems.append(f"profile not empty: {profile}")
        if log.get("rows") or any(log.get("fields", {}).values()):
            problems.append("default log not empty")
        if problems:
            sys.exit("Fresh-start self-test FAILED: " + "; ".join(problems))
        print("Self-test OK: a fresh start creates an empty profile, empty address/purpose lists and an empty log")


if __name__ == "__main__":
    main()
