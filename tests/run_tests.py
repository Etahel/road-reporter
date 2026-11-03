"""Run the Road Reporter test suite.

Usage (from the project folder, with the project's virtual environment):
    .road-reporter-venv\\Scripts\\python.exe tests\\run_tests.py            # all tests
    .road-reporter-venv\\Scripts\\python.exe tests\\run_tests.py pages lists # only test_pages.py and test_lists.py
    .road-reporter-venv\\Scripts\\python.exe tests\\run_tests.py -v          # also show every passing check

Each test is a standalone script: python test_x.py <project dir> <temp dir>. They write only
into a fresh temporary folder (never into data/ or config/). Tests that drive the GUI open real
windows for a moment, so don't type or click while they run.

Optional: `pip install pymupdf` enables the checks that read text back from generated PDFs;
without it those checks are skipped (reported as SKIP).
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_DIR = TESTS_DIR.parent


def main(args):
    verbose = "-v" in args
    names = [a for a in args if not a.startswith("-")]
    tests = sorted(TESTS_DIR.glob("test_*.py"))
    if names:
        tests = [t for t in tests if t.stem.removeprefix("test_") in names or t.stem in names]
        if not tests:
            print(f"No tests match {names}. Available: {', '.join(t.stem for t in sorted(TESTS_DIR.glob('test_*.py')))}")
            return 2

    results = []
    with tempfile.TemporaryDirectory(prefix="road-reporter-tests-") as tmp:
        for test in tests:
            work = Path(tmp) / test.stem
            work.mkdir()
            start = time.time()
            proc = subprocess.run([sys.executable, str(test), str(PROJECT_DIR), str(work)],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            lines = proc.stdout.splitlines()
            passed = sum(line.startswith("OK ") for line in lines)
            failed = [line for line in lines if line.startswith("FAIL")]
            skipped = [line for line in lines if line.startswith("SKIP")]
            ok = proc.returncode == 0 and not failed
            results.append(ok)
            status = "PASS" if ok else "FAIL"
            extra = f", {len(skipped)} skipped" if skipped else ""
            print(f"{status}  {test.stem:<18} {passed:>3} checks{extra}  ({time.time() - start:.1f}s)")
            if verbose:
                for line in lines:
                    print(f"        {line}")
            else:
                for line in failed + skipped:
                    print(f"        {line}")
            if not ok and proc.stderr.strip():
                # Python errors (tracebacks); Tk's harmless "invalid command name" noise is filtered out.
                err = [l for l in proc.stderr.splitlines() if "invalid command name" not in l
                       and "while executing" not in l and '("after" script)' not in l and l.strip() != '"']
                for line in err[-15:]:
                    print(f"        {line}")

    print(f"\n{sum(results)}/{len(results)} test files passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
