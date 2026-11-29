"""Render a `Resume` to a PDF that matches Anshul's original layout.

The original resume (private/resume/original.pdf) was made with ReportLab in
the Carlito font. This module rebuilds that layout: same fonts, sizes,
colours, margins and spacing, measured from the original. Tailoring only
changes the words in the `Resume` model, so every tailored PDF looks the same.

Usage:
    from jobagent.documents.resume_pdf import render_resume
    render_resume(resume, Path("output/Anshul_Kandari_PM_Google.pdf"))

To change the look, edit `LAYOUT` below and re-run
`uv run pytest tests/test_resume_pdf.py`, which compares the line positions
with the original.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from pathlib import Path

from reportlab.lib.colors import Color
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
)
from reportlab.platypus.flowables import HRFlowable

from jobagent.models import Resume

FONT_DIR = Path(__file__).resolve().parents[3] / "assets" / "fonts"

NAVY = Color(0.121569, 0.227451, 0.372549)  # #1F3A5F: name, headings, rules, link
INK = Color(0.101961, 0.101961, 0.101961)  # #1A1A1A: body text
GREY = Color(0.266667, 0.266667, 0.266667)  # #444444: contact line, italic sub-headings


@dataclass(frozen=True)
class Layout:
    """All measurements in points (1/72 inch), taken from the original PDF."""

    margin_x: float = 60.24  # text edge; the frame adds FRAME_PAD inside this
    margin_top: float = 45.0
    margin_bottom: float = 50.0
    name_size: float = 22
    contact_size: float = 10
    heading_size: float = 12
    company_size: float = 11.5
    body_size: float = 10.5
    bullet_glyph_size: float = 10
    body_leading: float = 13.6
    bullet_indent: float = 12
    rule_width: float = 0.7
    # vertical gaps
    after_name: float = 1.6
    after_contact: float = 14.0
    before_heading: float = 8.0
    heading_to_rule: float = 0.6
    after_rule: float = 5.0
    between_bullets: float = 1.4
    after_company: float = 3.2
    after_role: float = 1.4
    # ReportLab uses the larger of one block's spaceAfter and the next one's spaceBefore
    after_group_heading: float = 1.4
    before_group_heading: float = 3.0
    before_role: float = 3.0
    between_skill_lines: float = 3.0
    # The original starts the 2nd company on page 2. Set to None to let it flow.
    new_page_before_company: int | None = 1


LAYOUT = Layout()
FRAME_PAD = 6  # ReportLab's default frame padding on every side

_FONTS_REGISTERED = False


def _register_fonts() -> None:
    global _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return
    for name in ("Regular", "Bold", "Italic", "BoldItalic"):
        pdfmetrics.registerFont(TTFont(f"Carlito-{name}", str(FONT_DIR / f"Carlito-{name}.ttf")))
    pdfmetrics.registerFontFamily(
        "Carlito",
        normal="Carlito-Regular",
        bold="Carlito-Bold",
        italic="Carlito-Italic",
        boldItalic="Carlito-BoldItalic",
    )
    _FONTS_REGISTERED = True


def _styles(L: Layout) -> dict[str, ParagraphStyle]:
    body = ParagraphStyle(
        "body", fontName="Carlito-Regular", fontSize=L.body_size, leading=L.body_leading, textColor=INK
    )
    return {
        "name": ParagraphStyle(
            "name",
            fontName="Carlito-Bold",
            fontSize=L.name_size,
            leading=L.name_size * 1.2,
            textColor=NAVY,
            alignment=TA_CENTER,
            spaceAfter=L.after_name,
        ),
        "contact": ParagraphStyle(
            "contact",
            fontName="Carlito-Regular",
            fontSize=L.contact_size,
            leading=L.contact_size * 1.2,
            textColor=GREY,
            alignment=TA_CENTER,
            spaceAfter=L.after_contact,
        ),
        "heading": ParagraphStyle(
            "heading",
            fontName="Carlito-Bold",
            fontSize=L.heading_size,
            leading=L.heading_size * 1.2,
            textColor=NAVY,
            spaceBefore=L.before_heading,
            spaceAfter=L.heading_to_rule,
        ),
        "body": body,
        "company": ParagraphStyle(
            "company",
            parent=body,
            fontSize=L.company_size,
            leading=L.company_size * 1.2,
            spaceAfter=L.after_company,
        ),
        "role": ParagraphStyle("role", parent=body, spaceBefore=L.before_role, spaceAfter=L.after_role),
        "group": ParagraphStyle(
            "group",
            parent=body,
            fontName="Carlito-Italic",
            textColor=GREY,
            spaceBefore=L.before_group_heading,
            spaceAfter=L.after_group_heading,
        ),
        "bullet": ParagraphStyle(
            "bullet",
            parent=body,
            leftIndent=L.bullet_indent,
            bulletIndent=0,
            bulletFontName="Carlito-Regular",
            bulletFontSize=L.bullet_glyph_size,
            spaceAfter=L.between_bullets,
        ),
        "skill": ParagraphStyle("skill", parent=body, spaceAfter=L.between_skill_lines),
    }


def _t(text: str) -> str:
    """Escape text for ReportLab's mini-HTML, then allow **bold** markup."""
    out = escape(text, quote=False)
    parts = out.split("**")
    if len(parts) > 1 and len(parts) % 2 == 1:
        out = "".join(f"<b>{p}</b>" if i % 2 else p for i, p in enumerate(parts))
    return out


def _section(title: str, S: dict[str, ParagraphStyle], L: Layout) -> list[Flowable]:
    return [
        Paragraph(_t(title.upper()), S["heading"]),
        HRFlowable(
            width="100%",
            thickness=L.rule_width,
            color=NAVY,
            spaceBefore=0,
            spaceAfter=L.after_rule,
        ),
    ]


def build_story(resume: Resume, L: Layout = LAYOUT) -> list[Flowable]:
    _register_fonts()
    S = _styles(L)
    story: list[Flowable] = []

    story.append(Paragraph(_t(resume.name), S["name"]))
    bits = []
    for c in resume.contact:
        text = _t(c.text)
        if c.accent:
            text = f'<font color="#1F3A5F">{text}</font>'
        if c.url:
            text = f'<a href="{escape(c.url)}">{text}</a>'
        bits.append(text)
    story.append(Paragraph(" · ".join(bits), S["contact"]))

    # Summary
    summary = _section("Professional Summary", S, L)
    summary.append(Paragraph(_t(resume.summary), S["body"]))
    story.append(KeepTogether(summary))

    # Experience: each company is kept together on one page, like the original.
    for i, exp in enumerate(resume.experience):
        block: list[Flowable] = []
        if i == 0:
            block += _section("Experience", S, L)
        if L.new_page_before_company is not None and i == L.new_page_before_company:
            story.append(PageBreak())
        block.append(Paragraph(f"<b>{_t(exp.company)}</b>, {_t(exp.location)}", S["company"]))
        for role in exp.roles:
            block.append(Paragraph(f"<b>{_t(role.title)}</b>, {_t(role.dates)}", S["role"]))
            for group in role.groups:
                if group.heading:
                    block.append(Paragraph(_t(group.heading), S["group"]))
                for b in group.bullets:
                    block.append(Paragraph(_t(b), S["bullet"], bulletText="•"))
        story.append(KeepTogether(block))

    skills = _section("Core Skills", S, L)
    for line in resume.skills:
        skills.append(
            Paragraph(f"<b>{_t(line.label)}:</b> " + " · ".join(_t(x) for x in line.items), S["skill"])
        )
    story.append(KeepTogether(skills))

    edu = _section("Education & Certifications", S, L)
    for e in resume.education:
        text = f"<b>{_t(e.bold)}</b>, {_t(e.rest)}" if e.bold else _t(e.rest)
        edu.append(Paragraph(text, S["bullet"], bulletText="•"))
    story.append(KeepTogether(edu))
    return story


def render_resume(resume: Resume, out_path: Path, L: Layout = LAYOUT) -> Path:
    """Write the PDF and return its path. Creates parent folders."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(out_path),
        pagesize=A4,
        leftMargin=L.margin_x - FRAME_PAD,
        rightMargin=L.margin_x - FRAME_PAD,
        topMargin=L.margin_top,
        bottomMargin=L.margin_bottom,
        title=resume.pdf_title,
        author=resume.name,
        subject=resume.pdf_subject,
    )
    doc.build(build_story(resume, L))
    return out_path


def page_count(pdf_path: Path) -> int:
    """Number of pages in a PDF we rendered (used to keep resumes at 2 pages)."""
    from pypdf import PdfReader

    return len(PdfReader(str(pdf_path)).pages)
