from __future__ import annotations

import argparse
import math
from pathlib import Path

import pandas as pd


def score_series(values: pd.Series, reverse: bool = False) -> pd.Series:
    scores = (values.rank(method="first", pct=True) * 5).apply(math.ceil).clip(1, 5).astype(int)
    return 6 - scores if reverse else scores


def analyze(input_path: Path, output_path: Path) -> pd.DataFrame:
    if not input_path.is_file():
        raise FileNotFoundError(f"Cleaned dataset not found: {input_path}. Run 01_sql_prep.py first.")
    df = pd.read_parquet(input_path)
    if df.empty:
        raise ValueError(f"The cleaned dataset is empty: {input_path}")

    df["revenue"] = pd.to_numeric(df["revenue"], errors="coerce").fillna(0)
    df["is_late"] = pd.to_numeric(df["is_late"], errors="coerce").fillna(0).astype(int)
    df["review_score"] = pd.to_numeric(df["review_score"], errors="coerce")
    df["order_purchase_timestamp"] = pd.to_datetime(df["order_purchase_timestamp"], errors="coerce")
    df["order_delivered_customer_date"] = pd.to_datetime(df["order_delivered_customer_date"], errors="coerce")
    df = df.dropna(subset=["customer_unique_id", "order_purchase_timestamp"])
    if df.empty:
        raise ValueError("No rows have both a customer ID and a valid purchase timestamp.")

    total_orders = df["order_id"].nunique()
    customer_orders = df.groupby("customer_unique_id")["order_id"].nunique()
    unique_customers = int(customer_orders.size)
    total_revenue = float(df.drop_duplicates("order_id")["revenue"].sum())
    aov = total_revenue / total_orders if total_orders else 0.0
    repeat_rate = float((customer_orders > 1).mean()) if unique_customers else 0.0
    late_rate = float(df.drop_duplicates("order_id")["is_late"].mean()) if total_orders else 0.0
    average_review = float(df["review_score"].mean())
    late_reviews = df.loc[df["is_late"] == 1, "review_score"].mean()
    on_time_reviews = df.loc[df["is_late"] == 0, "review_score"].mean()
    review_gap = float(late_reviews - on_time_reviews) if pd.notna(late_reviews) and pd.notna(on_time_reviews) else float("nan")

    kpis = [
        ("Total Orders", f"{total_orders:,}"),
        ("Unique Customers", f"{unique_customers:,}"),
        ("Total Revenue (BRL)", f"R$ {total_revenue:,.2f}"),
        ("Average Order Value (BRL)", f"R$ {aov:,.2f}"),
        ("Repeat Purchase Rate", f"{repeat_rate:.1%}"),
        ("Late Delivery Rate", f"{late_rate:.1%}"),
        ("Average Review Score", f"{average_review:.2f} / 5"),
    ]
    print("\nOLIST PERFORMANCE KPIs")
    for label, value in kpis:
        print(f"{label}: {value}")
    late_text = f"{review_gap:+.2f} points (late {late_reviews:.2f} vs on-time {on_time_reviews:.2f})" if pd.notna(review_gap) else "Not enough reviewed orders in both groups"
    print(f"Late-delivery review impact: {late_text}")

    reference_date = df["order_purchase_timestamp"].max().normalize()
    customer = df.sort_values("order_purchase_timestamp").groupby("customer_unique_id").agg(
        first_order_date=("order_purchase_timestamp", "min"),
        last_order_date=("order_purchase_timestamp", "max"),
        frequency=("order_id", "nunique"),
        monetary=("revenue", "sum"),
        first_order_late=("is_late", "first"),
    )
    customer["recency_days"] = (reference_date - customer["last_order_date"].dt.normalize()).dt.days.clip(lower=0)
    customer["recency_score"] = score_series(customer["recency_days"], reverse=True)
    customer["frequency_score"] = score_series(customer["frequency"])
    customer["monetary_score"] = score_series(customer["monetary"])
    customer["rfm_score"] = customer[["recency_score", "frequency_score", "monetary_score"]].astype(str).agg("".join, axis=1)

    customer["segment"] = "Recent / Potential"
    customer.loc[(customer["frequency"] == 1) & (customer["recency_days"] > 90), "segment"] = "Hibernating (1-Time Buyer)"
    customer.loc[(customer["frequency"] >= 2) & (customer["recency_days"] <= 90), "segment"] = "Champions / Loyal"
    customer.loc[customer["first_order_late"] == 1, "segment"] = "At-Risk (Delayed 1st Order)"

    output = customer.reset_index()[[
        "customer_unique_id", "first_order_date", "last_order_date", "recency_days",
        "frequency", "monetary", "recency_score", "frequency_score", "monetary_score",
        "rfm_score", "first_order_late", "segment",
    ]]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output.to_parquet(output_path, index=False)
    print(f"\nRFM segments saved to {output_path.resolve()}")
    print(output["segment"].value_counts().to_string())
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Calculate Olist KPIs and customer RFM segments.")
    parser.add_argument("--input", type=Path, default=Path(__file__).resolve().parent / "olist_clean.parquet")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent / "olist_rfm.parquet")
    args = parser.parse_args()
    analyze(args.input.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
