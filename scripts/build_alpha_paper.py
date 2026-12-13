"""Render the aggregate paper, including its LaTeX displays, without licensed inputs."""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

import reportlab
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Image, Paragraph, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "reports/alpha/RESEARCH_PAPER.md"
TARGET = SOURCE.with_suffix(".pdf")
WIDTH, HEIGHT = letter
MARGIN = 48
COLUMN = WIDTH - 2 * MARGIN
TOP = HEIGHT - 66
BOTTOM = 60
INK = colors.HexColor("#122A41")
TEAL = colors.HexColor("#006D63")
MUTED = colors.HexColor("#455E72")
PALE = colors.HexColor("#D3DFE6")
LT = colors.HexColor("#F0F5F8")


def fonts():
    root = Path(reportlab.__file__).parent / "fonts"
    for label, file in [
        ("Vera", "Vera"),
        ("VeraBold", "VeraBd"),
        ("VeraItalic", "VeraIt"),
        ("VeraBoldItalic", "VeraBI"),
    ]:
        pdfmetrics.registerFont(TTFont(label, root / (file + ".ttf")))
    pdfmetrics.registerFontFamily(
        "Vera", normal="Vera", bold="VeraBold", italic="VeraItalic", boldItalic="VeraBoldItalic"
    )


def clean(text):
    text = text.replace("–", "-").replace("−", "-").replace("—", "-").replace("‑", "-")
    return text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')


def inline(s):
    def link(match):
        label, uri = match.groups()
        if uri.startswith("https://"):
            return f'<a href="{uri}" color="#005F79"><u>{label}</u></a>'
        return f'<font color="#005F79">{label}</font>'

    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, escape(clean(s)))
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    return s


def paragraph(body, font, size, leading, color):
    style = ParagraphStyle(
        "paper",
        fontName=font,
        fontSize=size,
        leading=leading,
        textColor=color,
        spaceAfter=0,
        spaceBefore=0,
        splitLongWords=False,
    )
    return Paragraph(body, style)


def table(content, scale):
    cells = [
        [clean(c.strip()) for c in line.strip("|").split("|")]
        for line in content.splitlines()
        if not line.startswith("| ---")
    ]
    n = len(cells[0])
    if not all(len(row) == n for row in cells):
        raise ValueError("Column mismatch")
    size = 9.1 * scale
    while True:
        widths = [
            max(
                pdfmetrics.stringWidth(row[j], "VeraBold" if i == 0 else "Vera", size)
                for i, row in enumerate(cells)
            )
            + 13
            for j in range(n)
        ]
        if sum(widths) <= COLUMN:
            break
        size -= 0.15
        if size < 7.2:
            raise ValueError("Table is too wide")
    extra = (COLUMN - sum(widths)) / n
    tab = Table(cells, colWidths=[a + extra for a in widths])
    tab.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Vera", size),
                ("FONT", (0, 0), (-1, 0), "VeraBold", size),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("BACKGROUND", (0, 0), (-1, 0), INK),
                ("TEXTCOLOR", (0, 1), (-1, -1), INK),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [LT, colors.white]),
                ("LINEBELOW", (0, -1), (-1, -1), 0.6, PALE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4.5 * scale),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5 * scale),
            ]
        )
    )
    return tab


def equations(text, folder, python):
    eqs = [m.strip() for m in re.findall(r"^\$\$\n(.*?)\n\$\$", text, re.MULTILINE | re.DOTALL)]
    paths = [folder / f"math{i}.png" for i in range(len(eqs))]
    # Run one process, so the report and the research environment can use distinct interpreters.
    code = """
from matplotlib.mathtext import math_to_image
from matplotlib.font_manager import FontProperties
from matplotlib import rc_context
import sys
with rc_context({"mathtext.fontset":"stix"}):
    for expr,path in zip(sys.argv[1::2],sys.argv[2::2],strict=True):
        math_to_image("$"+" ".join(expr.splitlines())+"$",path,format="png",prop=FontProperties(size=13.5),
                      dpi=360,color="#122A41")
"""
    args = [v for pair in zip(eqs, paths, strict=True) for v in pair]
    subprocess.run([python, "-c", code, *args], cwd=ROOT, check=True)
    return dict(zip(eqs, paths, strict=True))


def image_flow(path, limit, height):
    with PILImage.open(path) as img:
        w, h = img.size
    scale = min(limit / w, height / h)
    return Image(str(path), width=w * scale, height=h * scale)


def layout(blocks, math, scale):
    lines = []
    used = 0
    for block in blocks:
        gap = 9 * scale if lines else 0
        if block.startswith("# "):
            title = inline(block[2:]).replace("pay for institutional", "pay for<br/>institutional")
            obj = paragraph(title, "VeraBold", 23.8, 28, INK)
        elif block.startswith("## "):
            obj = paragraph(inline(block[3:]), "VeraBold", 17.2, 21.5, INK)
        elif block.startswith("### "):
            obj = paragraph(inline(block[4:]), "VeraBold", 11.3, 14, TEAL)
            gap = 12 * scale
        elif block.startswith("**"):
            obj = paragraph(inline(block.strip("*")), "Vera", 12.5, 16.5, TEAL)
        elif block.startswith("Exploratory research"):
            obj = paragraph(inline(block), "Vera", 9.4, 12, MUTED)
            gap = 5
        elif block.startswith("$$"):
            path = math[block[2:-2].strip()]
            with PILImage.open(path) as img:
                obj = image_flow(path, COLUMN - 12, img.height / 5 * scale)
        elif block.startswith("|"):
            obj = table(block, scale)
        elif block.startswith("*"):
            obj = paragraph(
                inline(block.strip("*")), "VeraItalic", 8.5 * scale, 11.6 * scale, MUTED
            )
            gap = 5.2 * scale
        elif block.startswith("!["):
            path = SOURCE.parent / re.search(r"\]\(([^)]+)\)", block)[1]
            obj = image_flow(path, COLUMN, 315 * scale)
        else:
            obj = paragraph(inline(block), "Times-Roman", 11.9 * scale, 15.5 * scale, INK)
        width, height = obj.wrap(COLUMN, HEIGHT)
        used += gap + height
        lines.append((obj, width, height, gap))
    return used, lines


def paper(python):
    fonts()
    text = SOURCE.read_text()
    pages = [s.strip() for s in text.split("<!-- page -->")]
    tmp = ROOT / "results/alpha/private"
    tmp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tmp) as d:
        folder = Path(d)
        math = equations(text, folder, python)
        path = folder / "paper.pdf"
        canvas = Canvas(str(path), pagesize=letter, invariant=1, pageCompression=1)
        canvas.setTitle(text.splitlines()[0].lstrip("# "))
        canvas.setAuthor("NVDA intraday research")
        canvas.setSubject("Exploratory signal selection and institutional execution")
        for i, chunk in enumerate(pages, 1):
            blocks = chunk.split("\n\n")
            for point in range(103, 78, -1):
                used, lines = layout(blocks, math, point / 100)
                if used <= TOP - BOTTOM:
                    break
            else:
                raise ValueError(f"Content overflow on page {i}")
            title = clean(blocks[0].lstrip("# "))
            canvas.bookmarkPage(f"p{i}")
            canvas.addOutlineEntry(title, f"p{i}", level=0)
            canvas.setFillColor(TEAL)
            canvas.setFont("VeraBold", 8.5)
            canvas.drawString(MARGIN, HEIGHT - 35, "NVDA    /    INTRADAY RESEARCH")
            canvas.setFillColor(MUTED)
            canvas.setFont("Vera", 8.5)
            canvas.drawRightString(
                WIDTH - MARGIN, HEIGHT - 35, "ALPHA DISCOVERY     /     12 DEC 2026"
            )
            canvas.setStrokeColor(PALE)
            canvas.line(MARGIN, HEIGHT - 45, WIDTH - MARGIN, HEIGHT - 45)
            canvas.line(MARGIN, 46, WIDTH - MARGIN, 46)
            canvas.drawString(MARGIN, 30, "Previously examined history    /    Simulated execution")
            canvas.drawRightString(WIDTH - MARGIN, 30, f"{i:02}    /    {len(pages):02}")
            y = TOP
            extra = min(3.2, (TOP - BOTTOM - used) / max(1, len(lines) - 1))
            for obj, w, h, gap in lines:
                y -= h + gap + (extra if gap else 0)
                obj.drawOn(canvas, MARGIN + (COLUMN - w) / 2, y)
            print(f"Page {i:2}   body {11.9 * point / 100:4.1f} pt   end {y:5.1f} pt")
            if y < BOTTOM - 0.01:
                raise ValueError("Unexpected footer overlap")
            canvas.showPage()
        canvas.save()
        data = path.read_bytes()
        if not TARGET.exists() or TARGET.read_bytes() != data:
            path.replace(TARGET)
        print(f"{TARGET.name} SHA256 {hashlib.sha256(data).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--math-python", default=sys.executable)
    paper(parser.parse_args().math_python)
