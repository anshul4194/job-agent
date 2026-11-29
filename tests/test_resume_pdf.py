"""The rendered master resume must match the original PDF line for line.

Compares every text line's position (x, top) and text with private/resume/original.pdf.
Skipped when the private files aren't present (e.g. on a fresh clone).
"""

from pathlib import Path

import pytest

from jobagent.config import MASTER_RESUME_PATH, ORIGINAL_RESUME_PDF
from jobagent.documents.resume_pdf import page_count, render_resume
from jobagent.profile_store import load_master_resume

pdfplumber = pytest.importorskip("pdfplumber")
needs_private = pytest.mark.skipif(
    not (MASTER_RESUME_PATH.exists() and ORIGINAL_RESUME_PDF.exists()), reason="private resume files missing"
)


def _lines(path: Path) -> list[tuple[int, float, float, str]]:
    out = []
    for pn, page in enumerate(pdfplumber.open(path).pages):
        rows: dict[float, list] = {}
        for c in page.chars:
            if c["text"] != "•":
                rows.setdefault(round(c["top"], 1), []).append(c)
        for top in sorted(rows):
            cs = sorted(rows[top], key=lambda c: c["x0"])
            out.append((pn, top, round(cs[0]["x0"], 1), "".join(c["text"] for c in cs)))
    return out


@needs_private
def test_master_matches_original(tmp_path):
    pdf = render_resume(load_master_resume(), tmp_path / "master.pdf")
    assert page_count(pdf) == 2
    ours, theirs = _lines(pdf), _lines(ORIGINAL_RESUME_PDF)
    assert len(ours) == len(theirs)
    for a, b in zip(ours, theirs, strict=True):
        assert a[0] == b[0], f"page differs: {a} vs {b}"
        assert a[3] == b[3], f"text or line break differs: {a[3]!r} vs {b[3]!r}"
        assert abs(a[1] - b[1]) <= 0.5 and abs(a[2] - b[2]) <= 0.5, f"position differs: {a} vs {b}"


def test_example_resume_renders(tmp_path):
    from jobagent.models import Resume
    from jobagent.profile_store import read_yaml

    root = Path(__file__).resolve().parents[1]
    resume = Resume(**read_yaml(root / "examples" / "master_resume.example.yaml"))
    pdf = render_resume(resume, tmp_path / "x.pdf")
    assert page_count(pdf) == 2


def test_bold_markup_and_escaping(tmp_path):
    from jobagent.documents.resume_pdf import _t

    assert _t("Grew **EPC** 5% & more <fast>") == "Grew <b>EPC</b> 5% &amp; more &lt;fast&gt;"
    assert _t("odd ** count") == "odd ** count"
