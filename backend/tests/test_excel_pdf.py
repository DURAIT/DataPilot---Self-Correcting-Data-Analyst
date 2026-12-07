"""Excel workbooks keep every sheet, and the PDF is a single page."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from app.inspect_data import inspect_path, materialize_dataset
from app.pdf_report import write_report
from app.sample_data import write_sample_files


def test_sample_workbook_has_two_sheets(tmp_path: Path):
    csv_path, xlsx_path = write_sample_files(tmp_path)
    info = inspect_path(xlsx_path)
    assert info["sheet_names"] == ["Sales", "Targets"]
    assert "category" in info["columns"]
    assert info["row_count"] > 100
    # The sales sheet is what the sandbox script will read.
    work = tmp_path / "run"
    work.mkdir()
    materialize_dataset(xlsx_path, work)
    copied = pd.read_csv(work / "sales.csv")
    original = pd.read_csv(csv_path)
    assert list(copied.columns) == list(original.columns)
    assert len(copied) == len(original)
    targets = pd.read_excel(work / "sales.xlsx", sheet_name="Targets")
    assert "target_revenue" in targets.columns


def test_pdf_is_one_page(tmp_path: Path):
    chart = tmp_path / "category_drop.png"
    figure, axis = plt.subplots()
    axis.plot([1, 2, 3])
    figure.savefig(chart)
    plt.close(figure)
    target = tmp_path / "report.pdf"
    write_report(
        target,
        "Which category had the biggest revenue drop in September vs August?",
        "Electronics had the biggest drop, and the South caused most of it.",
        [chart, chart],
    )
    payload = target.read_bytes()
    assert payload.startswith(b"%PDF")
    # ReportLab writes a one-page page tree. The answer text is compressed,
    # so the page count is the check that it stayed on a single page.
    assert b"/Count 1" in payload
    assert len(payload) > 1000
