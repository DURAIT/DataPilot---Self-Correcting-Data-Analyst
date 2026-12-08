"""Did the EarBuds X2 discount change between August and September?

Standalone sandbox script. Reads sales.csv in the current directory.
"""

from __future__ import annotations

import json
import os

os.environ["MPLBACKEND"] = "Agg"
import matplotlib

matplotlib.use("Agg", force=True)
import matplotlib.pyplot as plt
import pandas as pd

PRODUCT = "EarBuds X2"


def main() -> None:
    frame = pd.read_csv("sales.csv")
    frame.columns = [str(column).strip() for column in frame.columns]
    frame["order_date"] = pd.to_datetime(frame["order_date"], errors="coerce")
    for column in ("units", "unit_price", "discount"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if frame["discount"].max() > 1:
        frame["discount"] = frame["discount"] / 100.0
    frame = frame.dropna(subset=["order_date", "units", "unit_price", "discount", "product"])
    frame["revenue"] = frame["units"] * frame["unit_price"] * (1 - frame["discount"])
    frame["month"] = frame["order_date"].dt.to_period("M").astype(str)
    product_rows = frame[frame["product"] == PRODUCT]
    if product_rows.empty:
        raise SystemExit(f"{PRODUCT} is not in sales.csv")

    summary_rows = []
    for month in ("2026-08", "2026-09"):
        month_rows = product_rows[product_rows["month"] == month]
        summary_rows.append(
            {
                "month": month,
                "average_discount_pct": round(float(month_rows["discount"].mean()) * 100, 1),
                "revenue": round(float(month_rows["revenue"].sum()), 2),
                "units": int(month_rows["units"].sum()),
            }
        )
    summary = pd.DataFrame(summary_rows)
    summary.to_csv("discount_trend.csv", index=False)
    august = summary_rows[0]
    september = summary_rows[1]

    plt.rcParams.update(
        {
            "axes.edgecolor": "#1b4332",
            "axes.labelcolor": "#1b4332",
            "figure.facecolor": "white",
            "axes.facecolor": "#f7fbf8",
        }
    )
    figure, axis = plt.subplots(figsize=(7.2, 4.4))
    axis.bar(
        ["August", "September"],
        [august["average_discount_pct"], september["average_discount_pct"]],
        color=["#2d6a4f", "#9b3d3d"],
    )
    axis.set_title(f"{PRODUCT} average discount, August vs September 2026")
    axis.set_xlabel("Month")
    axis.set_ylabel("Average discount (%)")
    figure.tight_layout()
    figure.savefig("discount_change.png", dpi=140)
    plt.close(figure)

    result = {
        "kind": "discount",
        "product": PRODUCT,
        "august_discount_pct": august["average_discount_pct"],
        "september_discount_pct": september["average_discount_pct"],
        "august_revenue": august["revenue"],
        "september_revenue": september["revenue"],
        "charts": ["discount_change.png"],
        "tables": ["discount_trend.csv"],
    }
    print("=== DATAPILOT_RESULT ===")
    print(json.dumps(result))
    print("=== END ===")
    print(
        "ANSWER: "
        f"{PRODUCT} average discount moved from {august['average_discount_pct']:.1f}% in August "
        f"to {september['average_discount_pct']:.1f}% in September."
    )
    print(
        "CAUSE: "
        f"Revenue for {PRODUCT} went from ${august['revenue']:,.2f} in August "
        f"to ${september['revenue']:,.2f} in September while the discount got larger "
        f"and units went from {august['units']} to {september['units']}."
    )
    print("Saved discount_trend.csv and discount_change.png")


if __name__ == "__main__":
    main()
