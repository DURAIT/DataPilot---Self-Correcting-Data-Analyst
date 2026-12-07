"""One-page PDF of the answer and the charts.

Drawn on a single canvas page so a long answer cannot spill onto page two.
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


def write_report(path: Path, question: str, answer: str, charts: list[Path]) -> None:
    page_width, page_height = letter
    drawing = canvas.Canvas(str(path), pagesize=letter)
    drawing.setFillColorRGB(0.078, 0.239, 0.180)
    drawing.rect(0, page_height - 64, page_width, 64, fill=1, stroke=0)
    drawing.setFillColorRGB(1, 1, 1)
    drawing.setFont("Times-Bold", 20)
    drawing.drawString(36, page_height - 40, "DataPilot analysis")

    drawing.setFillColorRGB(0.08, 0.19, 0.16)
    drawing.setFont("Times-Bold", 12)
    drawing.drawString(36, page_height - 92, "Question")
    drawing.setFont("Times-Roman", 11)
    y = _wrap(drawing, question, 36, page_height - 110, page_width - 72, 14, max_lines=3)

    drawing.setFont("Times-Bold", 12)
    drawing.drawString(36, y - 18, "Answer")
    drawing.setFont("Times-Roman", 11)
    y = _wrap(drawing, answer or "No answer was recorded.", 36, y - 36, page_width - 72, 14, max_lines=6)

    usable = [chart for chart in charts if chart.is_file()][:2]
    if usable:
        top = y - 24
        slot_width = (page_width - 72 - 16) / 2 if len(usable) == 2 else page_width - 72
        height = min(230, top - 48)
        for index, chart in enumerate(usable):
            left = 36 + index * (slot_width + 16)
            drawing.drawImage(
                ImageReader(str(chart)),
                left,
                top - height,
                width=slot_width,
                height=height,
                preserveAspectRatio=True,
                anchor="c",
                mask="auto",
            )
    drawing.setFillColorRGB(0.35, 0.45, 0.4)
    drawing.setFont("Times-Italic", 9)
    drawing.drawString(36, 28, "Numbers come from the sandbox script, not from a guess. Re-run analysis.py to reproduce them.")
    drawing.save()


def _wrap(drawing, text: str, x: float, y: float, width: float, leading: float, max_lines: int) -> float:
    words = text.replace("\n", " ").split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = word if not current else f"{current} {word}"
        if drawing.stringWidth(trial, "Times-Roman", 11) <= width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".") + "..."
    for line in lines:
        drawing.drawString(x, y, line)
        y -= leading
    return y
