from __future__ import annotations

import argparse
from pathlib import Path

import duckdb


REQUIRED_FILES = {
    "orders": "olist_orders_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}
EXCLUDED_DIRS = {".git", ".vs", ".venv", "venv", "__pycache__"}


def find_csv_files(search_root: Path) -> dict[str, Path]:
    csv_by_name: dict[str, list[Path]] = {}
    for path in search_root.rglob("*.csv"):
        if any(part.lower() in EXCLUDED_DIRS for part in path.relative_to(search_root).parts):
            continue
        csv_by_name.setdefault(path.name.lower(), []).append(path)

    found: dict[str, Path] = {}
    missing: list[str] = []
    for table, filename in REQUIRED_FILES.items():
        matches = csv_by_name.get(filename.lower(), [])
        if matches:
            found[table] = min(matches, key=lambda item: (len(item.relative_to(search_root).parts), str(item).lower()))
        else:
            missing.append(filename)

    if missing:
        expected = "\n".join(f"  - {name}" for name in missing)
        raise FileNotFoundError(
            f"Missing required Olist CSV file(s) under {search_root}:\n{expected}\n"
            "Place the original CSVs in this folder or any subfolder, or pass --data-dir."
        )
    return found


def sql_path(path: Path) -> str:
    return str(path.resolve()).replace("'", "''")


def build_dataset(files: dict[str, Path], output_path: Path) -> int:
    csv_relations = {
        table: f"read_csv_auto('{sql_path(path)}', header = true, all_varchar = true)"
        for table, path in files.items()
    }
    query = f"""
        CREATE OR REPLACE TABLE cleaned AS
        WITH orders_raw AS (
            SELECT *,
                try_cast(order_purchase_timestamp AS TIMESTAMP) AS purchased_at,
                try_cast(order_delivered_customer_date AS TIMESTAMP) AS delivered_at,
                try_cast(order_estimated_delivery_date AS TIMESTAMP) AS estimated_at
            FROM {csv_relations['orders']}
        ),
        item_rollup AS (
            SELECT
                oi.order_id,
                sum(try_cast(oi.price AS DOUBLE) + coalesce(try_cast(oi.freight_value AS DOUBLE), 0)) AS revenue,
                count(*) AS item_count,
                string_agg(DISTINCT coalesce(tr.product_category_name_english, p.product_category_name, 'Unknown'), ', ' ORDER BY coalesce(tr.product_category_name_english, p.product_category_name, 'Unknown')) AS product_categories
            FROM {csv_relations['order_items']} oi
            LEFT JOIN {csv_relations['products']} p ON oi.product_id = p.product_id
            LEFT JOIN {csv_relations['category_translation']} tr ON p.product_category_name = tr.product_category_name
            GROUP BY oi.order_id
        ),
        review_rollup AS (
            SELECT order_id, avg(try_cast(review_score AS DOUBLE)) AS review_score
            FROM {csv_relations['order_reviews']}
            GROUP BY order_id
        )
        SELECT
            o.order_id,
            o.customer_id,
            c.customer_unique_id AS customer_unique_id,
            c.customer_city AS customer_city,
            c.customer_state AS customer_state,
            o.purchased_at AS order_purchase_timestamp,
            o.delivered_at AS order_delivered_customer_date,
            o.estimated_at AS order_estimated_delivery_date,
            date_diff('day', CAST(o.estimated_at AS DATE), CAST(o.delivered_at AS DATE)) AS delay_days,
            CASE WHEN date_diff('day', CAST(o.estimated_at AS DATE), CAST(o.delivered_at AS DATE)) > 0 THEN 1 ELSE 0 END AS is_late,
            coalesce(i.revenue, 0) AS revenue,
            coalesce(i.item_count, 0) AS item_count,
            i.product_categories,
            r.review_score
        FROM orders_raw o
        LEFT JOIN {csv_relations['customers']} c ON o.customer_id = c.customer_id
        INNER JOIN item_rollup i ON o.order_id = i.order_id
        LEFT JOIN review_rollup r ON o.order_id = r.order_id
        WHERE lower(o.order_status) = 'delivered'
          AND o.delivered_at IS NOT NULL
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as connection:
        connection.execute(query)
        row_count = connection.execute("SELECT count(*) FROM cleaned").fetchone()[0]
        connection.execute(
            f"COPY cleaned TO '{sql_path(output_path)}' (FORMAT PARQUET, COMPRESSION ZSTD)"
        )
    return row_count


def main() -> None:
    parser = argparse.ArgumentParser(description="Join and clean the Olist CSV tables with DuckDB.")
    parser.add_argument("--data-dir", type=Path, default=Path(__file__).resolve().parent,
                        help="Folder to search recursively for the six required Olist CSV files.")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent / "olist_clean.parquet",
                        help="Output path for the cleaned Parquet dataset.")
    args = parser.parse_args()

    files = find_csv_files(args.data_dir.resolve())
    for table, path in files.items():
        print(f"Using {table}: {path}")
    count = build_dataset(files, args.output.resolve())
    print(f"Saved {count:,} delivered orders to {args.output.resolve()}")


if __name__ == "__main__":
    main()
