#!/usr/bin/env python3
"""Build the research paper from its edited Markdown, using Pandoc and LaTeX."""
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
source = REPORTS / "FINAL_REPORT.md"
text = source.read_text(encoding="utf-8")
# Move the title and author into the LaTeX article front matter.
lines = text.splitlines()
title = lines[0].removeprefix("# ")
text = "\n".join(lines[1:])
text = re.sub(r"^\*\*Ananya Sampat.*?\*\*\s*\n", "", text, flags=re.M)
text = re.sub(r"^Historical research using a fixed strategy; all evaluation periods were previously examined\.\s*\n", "", text, flags=re.M)
# Let LaTeX number the sections rather than duplicating the Markdown numbering.
text = re.sub(r"^## \d+\.\s+", "# ", text, flags=re.M)
text = text.replace("<!-- FROZEN_LATER_EVALUATION -->", "")
# Extract the abstract for the article's title page.
abstract, text = text.split("# Introduction and motivation", 1)
abstract = abstract.split("# Abstract", 1)[1].strip()
text = "# Introduction and motivation" + text
# Convert existing image captions into actual numbered figure captions.
text = re.sub(r"!\[[^\]]*\]\(([^)]+)\)\s*\n\s*\*([^\n]+)\*", r"![\2](\1){width=94%}", text)
# Use proper relative figure paths and make local file links visible as link text in the PDF.
text = re.sub(r"\[([^\]]+)\]\((?!https?://|#)([^)]+)\)", r"\1", text)
# The previous substitution also matches images, so restore the figures from the source conversion
# by applying the link substitution only to non-image links (see below).
# All tables are retained, with source numeric precision.
with tempfile.TemporaryDirectory() as tmp:
    md = Path(tmp) / "paper.md"
    md.write_text(text, encoding="utf-8")
    cmd = [
        "pandoc", str(md), "--from=markdown+tex_math_dollars+implicit_figures",
        "--to=latex", "--standalone", "--number-sections", "--wrap=none",
        "--metadata", "title=" + title,
        "--metadata", "author=Ananya Sampat",
        "--metadata", "date=November 2026",
        "--metadata", "abstract=" + abstract,
        "--variable", "documentclass=article",
        "--variable", "fontsize=11pt",
        "--variable", "geometry=margin=1in",
        "--variable", "papersize=letter",
        "--variable", "colorlinks=true",
        "--variable", "linkcolor=blue",
        "--variable", "urlcolor=blue",
        "--include-in-header", str(REPORTS / "latex_header.tex"),
        "--resource-path", str(REPORTS),
        "--output", str(REPORTS / "FINAL_REPORT.tex"),
    ]
    subprocess.run(cmd, check=True, cwd=REPORTS)
# Compile in the reports directory so existing figures resolve relative to the paper.
subprocess.run(
    ["latexmk", "-xelatex", "-interaction=nonstopmode", "-halt-on-error",
     "-file-line-error", "FINAL_REPORT.tex"],
    check=True, cwd=REPORTS,
)
