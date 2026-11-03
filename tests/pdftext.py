"""Read text back from generated PDFs, for tests. Optional: needs PyMuPDF (pip install pymupdf).

Without it, the tests skip only the checks that look inside PDFs (and print SKIP).
"""

try:
    import pymupdf
except ImportError:
    pymupdf = None

AVAILABLE = pymupdf is not None
SKIP_MESSAGE = "SKIP PDF content checks: PyMuPDF not installed (pip install pymupdf)"


def pages(path):
    """Text of every page."""
    with pymupdf.open(str(path)) as doc:
        return [page.get_text() for page in doc]


def first_page(path):
    return pages(path)[0]


def fonts(path):
    """Names of the fonts embedded on the first page."""
    with pymupdf.open(str(path)) as doc:
        return [f[3] for f in doc[0].get_fonts()]
