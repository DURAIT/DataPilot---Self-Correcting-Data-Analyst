"""Read-only look at an uploaded file.

This is not the analysis. It only reports columns, sheets, and a few
sample rows so the Planner does not have to guess the schema. Arbitrary
Python still goes through the sandbox.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


def inspect_path(path: Path) -> dict[str, object]:
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm", ".xls"}:
        return _inspect_excel(path)
    return _inspect_csv(path)


def _frame_summary(frame: pd.DataFrame) -> dict[str, object]:
    preview = frame.head(3).copy()
    for column in preview.columns:
        if pd.api.types.is_datetime64_any_dtype(preview[column]):
            preview[column] = preview[column].astype(str)
    summary: dict[str, object] = {
        "columns": [str(column) for column in frame.columns],
        "dtypes": {str(column): str(dtype) for column, dtype in frame.dtypes.items()},
        "row_count": int(len(frame)),
        "sample": json.loads(preview.to_json(orient="records")),
    }
    if "order_date" in frame.columns:
        dates = pd.to_datetime(frame["order_date"], errors="coerce")
        if dates.notna().any():
            summary["date_min"] = str(dates.min().date())
            summary["date_max"] = str(dates.max().date())
    return summary


def _inspect_csv(path: Path) -> dict[str, object]:
    frame = pd.read_csv(path)
    summary = _frame_summary(frame)
    summary["kind"] = "csv"
    summary["sheet_names"] = []
    summary["filename"] = path.name
    return summary


def _inspect_excel(path: Path) -> dict[str, object]:
    workbook = pd.ExcelFile(path)
    sheets: dict[str, object] = {}
    for name in workbook.sheet_names:
        frame = workbook.parse(name)
        sheets[name] = _frame_summary(frame)
    analysis_sheet = "Sales" if "Sales" in workbook.sheet_names else workbook.sheet_names[0]
    first = sheets[analysis_sheet]
    return {
        "kind": "xlsx",
        "filename": path.name,
        "sheet_names": list(workbook.sheet_names),
        "analysis_sheet": analysis_sheet,
        "sheets": sheets,
        "columns": first["columns"],
        "dtypes": first["dtypes"],
        "row_count": first["row_count"],
        "sample": first["sample"],
        "date_min": first.get("date_min"),
        "date_max": first.get("date_max"),
    }


def materialize_dataset(source: Path, work: Path) -> dict[str, object]:
    """Copy the upload into the run folder as sales.csv.

    Excel files are also copied as sales.xlsx. The calculation script
    reads sales.csv so it never opens a path outside the sandbox. When
    the workbook has a sheet named Sales, that sheet is the one copied.
    """

    import shutil

    info = inspect_path(source)
    suffix = source.suffix.lower()
    if suffix in {".xlsx", ".xlsm", ".xls"}:
        shutil.copy(source, work / "sales.xlsx")
        workbook = pd.ExcelFile(source)
        sheet = "Sales" if "Sales" in workbook.sheet_names else workbook.sheet_names[0]
        workbook.parse(sheet).to_csv(work / "sales.csv", index=False)
        info["analysis_sheet"] = sheet
    else:
        shutil.copy(source, work / "sales.csv")
    return info
