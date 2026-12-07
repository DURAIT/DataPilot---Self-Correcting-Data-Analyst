"""Build the sample sales file used by the spec.

Columns match section 3.5: order_date, region, category, product, units,
unit_price, discount. August and September are written from a fixed table
so Electronics is the biggest drop and the South region causes most of it.
Other months are smaller filler rows so the file looks like a full year.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

# (month, region, category, product, unit_price, discount, order_count, units)
# Discount is a fraction: 0.10 means 10 percent off.
AUGUST_SEPTEMBER: list[tuple[int, str, str, str, float, float, int, int]] = [
    # Electronics in August is healthy, especially in the South.
    (8, "South", "Electronics", "4K Monitor", 299.0, 0.05, 25, 2),
    (8, "South", "Electronics", "EarBuds X2", 79.0, 0.10, 40, 2),
    (8, "South", "Electronics", "Smart Speaker", 129.0, 0.00, 15, 1),
    (8, "South", "Electronics", "USB-C Hub", 45.0, 0.05, 20, 2),
    (8, "North", "Electronics", "4K Monitor", 299.0, 0.05, 10, 2),
    (8, "North", "Electronics", "EarBuds X2", 79.0, 0.10, 15, 2),
    (8, "North", "Electronics", "Smart Speaker", 129.0, 0.00, 8, 1),
    (8, "North", "Electronics", "USB-C Hub", 45.0, 0.05, 10, 2),
    (8, "East", "Electronics", "4K Monitor", 299.0, 0.05, 8, 2),
    (8, "East", "Electronics", "EarBuds X2", 79.0, 0.10, 10, 1),
    (8, "East", "Electronics", "Smart Speaker", 129.0, 0.00, 5, 1),
    (8, "East", "Electronics", "USB-C Hub", 45.0, 0.05, 8, 1),
    (8, "West", "Electronics", "4K Monitor", 299.0, 0.05, 6, 2),
    (8, "West", "Electronics", "EarBuds X2", 79.0, 0.10, 8, 1),
    (8, "West", "Electronics", "Smart Speaker", 129.0, 0.00, 4, 1),
    (8, "West", "Electronics", "USB-C Hub", 45.0, 0.05, 6, 1),
    # September: the South electronics business falls off a cliff.
    # EarBuds X2 discount also rises from 10% to 25% (the follow-up question).
    (9, "South", "Electronics", "4K Monitor", 299.0, 0.05, 4, 1),
    (9, "South", "Electronics", "EarBuds X2", 79.0, 0.25, 8, 1),
    (9, "South", "Electronics", "Smart Speaker", 129.0, 0.00, 3, 1),
    (9, "South", "Electronics", "USB-C Hub", 45.0, 0.05, 5, 1),
    (9, "North", "Electronics", "4K Monitor", 299.0, 0.05, 8, 2),
    (9, "North", "Electronics", "EarBuds X2", 79.0, 0.25, 12, 2),
    (9, "North", "Electronics", "Smart Speaker", 129.0, 0.00, 7, 1),
    (9, "North", "Electronics", "USB-C Hub", 45.0, 0.05, 8, 2),
    (9, "East", "Electronics", "4K Monitor", 299.0, 0.05, 7, 2),
    (9, "East", "Electronics", "EarBuds X2", 79.0, 0.25, 9, 1),
    (9, "East", "Electronics", "Smart Speaker", 129.0, 0.00, 5, 1),
    (9, "East", "Electronics", "USB-C Hub", 45.0, 0.05, 7, 1),
    (9, "West", "Electronics", "4K Monitor", 299.0, 0.05, 6, 2),
    (9, "West", "Electronics", "EarBuds X2", 79.0, 0.25, 8, 1),
    (9, "West", "Electronics", "Smart Speaker", 129.0, 0.00, 4, 1),
    (9, "West", "Electronics", "USB-C Hub", 45.0, 0.05, 6, 1),
    # Other categories stay roughly flat, so they cannot win the "biggest drop".
    (8, "North", "Home", "Desk Lamp", 42.0, 0.00, 20, 1),
    (8, "South", "Home", "Coffee Maker", 89.0, 0.05, 12, 1),
    (8, "East", "Home", "Throw Blanket", 35.0, 0.00, 18, 1),
    (8, "West", "Home", "Desk Lamp", 42.0, 0.00, 10, 1),
    (9, "North", "Home", "Desk Lamp", 42.0, 0.00, 22, 1),
    (9, "South", "Home", "Coffee Maker", 89.0, 0.05, 14, 1),
    (9, "East", "Home", "Throw Blanket", 35.0, 0.00, 16, 1),
    (9, "West", "Home", "Desk Lamp", 42.0, 0.00, 11, 1),
    (8, "North", "Apparel", "Running Shoes", 110.0, 0.10, 10, 1),
    (8, "South", "Apparel", "Rain Jacket", 95.0, 0.05, 8, 1),
    (8, "East", "Apparel", "Cotton Tee", 25.0, 0.00, 30, 2),
    (8, "West", "Apparel", "Running Shoes", 110.0, 0.10, 6, 1),
    (9, "North", "Apparel", "Running Shoes", 110.0, 0.10, 11, 1),
    (9, "South", "Apparel", "Rain Jacket", 95.0, 0.05, 9, 1),
    (9, "East", "Apparel", "Cotton Tee", 25.0, 0.00, 28, 2),
    (9, "West", "Apparel", "Running Shoes", 110.0, 0.10, 7, 1),
    (8, "North", "Grocery", "Olive Oil", 18.0, 0.00, 25, 2),
    (8, "South", "Grocery", "Granola", 8.5, 0.00, 40, 3),
    (8, "East", "Grocery", "Sparkling Water", 6.0, 0.00, 30, 4),
    (8, "West", "Grocery", "Olive Oil", 18.0, 0.00, 15, 2),
    (9, "North", "Grocery", "Olive Oil", 18.0, 0.00, 24, 2),
    (9, "South", "Grocery", "Granola", 8.5, 0.00, 36, 3),
    (9, "East", "Grocery", "Sparkling Water", 6.0, 0.00, 28, 4),
    (9, "West", "Grocery", "Olive Oil", 18.0, 0.00, 14, 2),
]

FILLER = [
    ("Electronics", [("USB-C Hub", 45.0), ("Smart Speaker", 129.0), ("EarBuds X2", 79.0)]),
    ("Home", [("Desk Lamp", 42.0), ("Throw Blanket", 35.0), ("Coffee Maker", 89.0)]),
    ("Apparel", [("Cotton Tee", 25.0), ("Rain Jacket", 95.0), ("Running Shoes", 110.0)]),
    ("Grocery", [("Olive Oil", 18.0), ("Granola", 8.5), ("Sparkling Water", 6.0)]),
]
REGIONS = ["North", "South", "East", "West"]


def _expand(specs: list[tuple[int, str, str, str, float, float, int, int]]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for month, region, category, product, price, discount, count, units in specs:
        for index in range(count):
            day = 1 + (index % 27)
            rows.append(
                {
                    "order_date": f"2026-{month:02d}-{day:02d}",
                    "region": region,
                    "category": category,
                    "product": product,
                    "units": units,
                    "unit_price": price,
                    "discount": discount,
                }
            )
    return rows


def _filler_rows() -> list[dict[str, object]]:
    """Quiet sales for every month except August and September."""

    rows: list[dict[str, object]] = []
    cursor = 0
    for month in range(1, 13):
        if month in (8, 9):
            continue
        for region_index, region in enumerate(REGIONS):
            for category, products in FILLER:
                product, price = products[(month + region_index) % len(products)]
                cursor += 1
                rows.append(
                    {
                        "order_date": f"2026-{month:02d}-{(cursor % 27) + 1:02d}",
                        "region": region,
                        "category": category,
                        "product": product,
                        "units": 1 + (cursor % 3),
                        "unit_price": price,
                        "discount": 0.05 if cursor % 4 == 0 else 0.0,
                    }
                )
    return rows


def build_sales_frame() -> pd.DataFrame:
    rows = _expand(AUGUST_SEPTEMBER) + _filler_rows()
    frame = pd.DataFrame(rows)
    frame["order_date"] = pd.to_datetime(frame["order_date"])
    frame = frame.sort_values(["order_date", "region", "category", "product"]).reset_index(drop=True)
    frame["order_date"] = frame["order_date"].dt.strftime("%Y-%m-%d")
    return frame


def build_targets_frame() -> pd.DataFrame:
    """A second Excel sheet. The sales question does not need it.

    It exists so multi-sheet workbooks have something real to inspect.
    """

    rows = []
    for month in ("2026-08", "2026-09"):
        for category, target in (
            ("Electronics", 40000),
            ("Home", 8000),
            ("Apparel", 7000),
            ("Grocery", 5000),
        ):
            rows.append({"category": category, "month": month, "target_revenue": target})
    return pd.DataFrame(rows)


def write_sample_files(directory: Path) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    frame = build_sales_frame()
    csv_path = directory / "sales_2026.csv"
    xlsx_path = directory / "sales_2026.xlsx"
    frame.to_csv(csv_path, index=False)
    with pd.ExcelWriter(xlsx_path) as writer:
        frame.to_excel(writer, sheet_name="Sales", index=False)
        build_targets_frame().to_excel(writer, sheet_name="Targets", index=False)
    return csv_path, xlsx_path


if __name__ == "__main__":
    from app.config import get_settings

    settings = get_settings()
    csv_path, xlsx_path = write_sample_files(settings.data_path)
    print(f"Wrote {csv_path}")
    print(f"Wrote {xlsx_path}")
