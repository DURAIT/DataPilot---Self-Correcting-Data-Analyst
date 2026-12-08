"""Compare September revenue with August and find what caused the drop.

Run this file inside the sandbox folder. It reads sales.csv from the
current directory and writes charts, tables, and a short answer.
Revenue = units * unit_price * (1 - discount).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ["MPLBACKEND"] = "Agg"
import matplotlib

matplotlib.use("Agg", force=True)
import matplotlib.pyplot as plt
import pandas as pd


def main() -> None:
    frame = pd.read_csv("sales.csv")
    frame.columns = [str(column).strip() for column in frame.columns]
    frame["order_date"] = pd.to_datetime(frame["order_date"], errors="coerce")
    for column in ("units", "unit_price", "discount"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    # Some spreadsheets store 10 for "10 percent" instead of 0.10.
    if frame["discount"].max() > 1:
        frame["discount"] = frame["discount"] / 100.0
    frame = frame.dropna(subset=["order_date", "units", "unit_price", "discount", "category", "region"])
    frame["revenue"] = frame["units"] * frame["unit_price"] * (1 - frame["discount"])
    frame["month"] = frame["order_date"].dt.to_period("M").astype(str)

    august = frame[frame["month"] == "2026-08"]
    september = frame[frame["month"] == "2026-09"]
    categories = sorted(set(august["category"]).union(set(september["category"])))
    category_rows = []
    for category in categories:
        august_revenue = float(august.loc[august["category"] == category, "revenue"].sum())
        september_revenue = float(september.loc[september["category"] == category, "revenue"].sum())
        category_rows.append(
            {
                "category": category,
                "august_revenue": round(august_revenue, 2),
                "september_revenue": round(september_revenue, 2),
                "drop": round(august_revenue - september_revenue, 2),
            }
        )
    category_table = pd.DataFrame(category_rows).sort_values("drop", ascending=False)
    category_table.to_csv("category_trend.csv", index=False)
    winner = category_table.iloc[0]
    category = str(winner["category"])

    focus_august = august[august["category"] == category]
    focus_september = september[september["category"] == category]
    regions = sorted(set(focus_august["region"]).union(set(focus_september["region"])))
    region_rows = []
    for region in regions:
        august_revenue = float(focus_august.loc[focus_august["region"] == region, "revenue"].sum())
        september_revenue = float(focus_september.loc[focus_september["region"] == region, "revenue"].sum())
        region_rows.append(
            {
                "region": region,
                "august_revenue": round(august_revenue, 2),
                "september_revenue": round(september_revenue, 2),
                "drop": round(august_revenue - september_revenue, 2),
            }
        )
    region_table = pd.DataFrame(region_rows).sort_values("drop", ascending=False)
    region_table.to_csv("region_breakdown.csv", index=False)
    cause = region_table.iloc[0]

    _style_charts()
    figure, axis = plt.subplots(figsize=(8, 4.6))
    colors = ["#9b3d3d" if name == category else "#2d6a4f" for name in category_table["category"]]
    axis.bar(category_table["category"], category_table["drop"], color=colors)
    axis.set_title("Revenue change by category, August to September 2026")
    axis.set_xlabel("Category")
    axis.set_ylabel("Drop in revenue (USD)")
    axis.axhline(0, color="#1b4332", linewidth=0.8)
    figure.tight_layout()
    figure.savefig("category_drop.png", dpi=140)
    plt.close(figure)

    figure, axis = plt.subplots(figsize=(8, 4.6))
    axis.bar(region_table["region"], region_table["drop"], color="#1b4332")
    axis.set_title(f"{category}: revenue drop by region, August to September 2026")
    axis.set_xlabel("Region")
    axis.set_ylabel("Drop in revenue (USD)")
    axis.axhline(0, color="#40916c", linewidth=0.8)
    figure.tight_layout()
    figure.savefig("region_contribution.png", dpi=140)
    plt.close(figure)

    august_revenue = float(winner["august_revenue"])
    september_revenue = float(winner["september_revenue"])
    drop_amount = float(winner["drop"])
    drop_pct = (drop_amount / august_revenue * 100) if august_revenue else 0.0
    region_drop = float(cause["drop"])
    share = (region_drop / drop_amount * 100) if drop_amount else 0.0
    result = {
        "kind": "category_drop",
        "biggest_drop_category": category,
        "august_revenue": round(august_revenue, 2),
        "september_revenue": round(september_revenue, 2),
        "drop_amount": round(drop_amount, 2),
        "drop_pct": round(drop_pct, 1),
        "region": str(cause["region"]),
        "region_drop_amount": round(region_drop, 2),
        "region_share_pct": round(share, 1),
        "charts": ["category_drop.png", "region_contribution.png"],
        "tables": ["category_trend.csv", "region_breakdown.csv"],
    }
    print("=== DATAPILOT_RESULT ===")
    print(json.dumps(result))
    print("=== END ===")
    print(
        "ANSWER: "
        f"{category} had the biggest drop, revenue fell from ${august_revenue:,.2f} in August "
        f"to ${september_revenue:,.2f} in September (down {drop_pct:.1f}%, ${drop_amount:,.2f})."
    )
    print(
        "CAUSE: "
        f"{cause['region']} caused most of it, a drop of ${region_drop:,.2f} "
        f"({share:.1f}% of the category drop)."
    )
    print("Saved category_trend.csv, region_breakdown.csv, category_drop.png, region_contribution.png")


def _style_charts() -> None:
    plt.rcParams.update(
        {
            "font.size": 11,
            "axes.titlesize": 13,
            "axes.edgecolor": "#1b4332",
            "axes.labelcolor": "#1b4332",
            "xtick.color": "#1b4332",
            "ytick.color": "#1b4332",
            "figure.facecolor": "white",
            "axes.facecolor": "#f7fbf8",
        }
    )


if __name__ == "__main__":
    main()
