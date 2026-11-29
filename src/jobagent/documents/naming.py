"""File names for tailored documents.

Rule (from Anshul): Anshul_Kandari_PM_{Company}.pdf. A second role at the same
company becomes Anshul_Kandari_PM_{Company}_2.pdf, then _3, and so on.
Cover letters use the same name with `_Cover_Letter` before the number.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable


def company_slug(company: str) -> str:
    """'Goldman Sachs & Co.' -> 'Goldman_Sachs_Co'. Safe on Windows and in URLs."""
    text = unicodedata.normalize("NFKD", company).encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
    return text or "Company"


def document_name(prefix: str, company: str, existing: Iterable[str] = (), kind: str = "") -> str:
    """Pick the next free file name.

    prefix   e.g. "Anshul_Kandari_PM"
    existing names already used (any case), e.g. from the jobs table or Storage
    kind     "" for a resume, "Cover_Letter" for a cover letter
    """
    base = f"{prefix}_{company_slug(company)}" + (f"_{kind}" if kind else "")
    taken = {e.lower() for e in existing}
    name = f"{base}.pdf"
    n = 2
    while name.lower() in taken:
        name = f"{base}_{n}.pdf"
        n += 1
    return name
