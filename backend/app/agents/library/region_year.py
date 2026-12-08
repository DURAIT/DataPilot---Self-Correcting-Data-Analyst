"""Year revenue by region. Standalone sandbox script. Reads sales.csv."""

from __future__ import annotations

import json
import os

os.environ["MPLBACKEND"] = "Agg"
import matplotlib

matplotlib.use("Agg", force=True)
import matplotlib.pyplot as plt
import pandas as pd


def main() -> None:
    frame = pd.read_csv("sales.csv")
    frame.columns = [str(column).strip() for column in frame.columns]
    for column in ("units", "unit_price", "discount"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if frame["discount"].max() > 1:
        frame["discount"] = frame["discount"] / 100.0
    frame = frame.dropna(subset=["units", "unit_price", "discount", "region"])
    frame["revenue"] = frame["units"] * frame["unit_price"] * (1 - frame["discount"])
    table = (
        frame.groupby("region", as_index=False)["revenue"]
        .sum()
        .sort_values("revenue", ascending=False)
    )
    table["revenue"] = table["revenue"].round(2)
    table.to_csv("region_year.csv", index=False)
    top = table.iloc[0]

    plt.rcParams.update(
        {
            "axes.edgecolor": "#1b4332",
            "axes.labelcolor": "#1b4332",
            "figure.facecolor": "white",
            "axes.facecolor": "#f7fbf8",
        }
    )
    figure, axis = plt.subplots(figsize=(7.2, 4.4))
    axis.bar(table["region"], table["revenue"], color="#1b4332")
    axis.set_title("2026 revenue by region")
    axis.set_xlabel("Region")
    axis.set_ylabel("Revenue (USD)")
    figure.tight_layout()
    figure.savefig("region_year.png", dpi=140)
    plt.close(figure)

    result = {
        "kind": "region_year",
        "top_region": str(top["region"]),
        "top_revenue": float(top["revenue"]),
        "charts": ["region_year.png"],
        "tables": ["region_year.csv"],
    }
    print("=== DATAPILOT_RESULT ===")
    print(json.dumps(result))
    print("=== END ===")
    print(
        "ANSWER: "
        f"{top['region']} had the most revenue in 2026, ${float(top['revenue']):,.2f}."
    )
    print("CAUSE: That total is the sum of units * unit_price * (1 - discount) for every order in the region.")
    print("Saved region_year.csv and region_year.png")


if __name__ == "__main__":
    main()
