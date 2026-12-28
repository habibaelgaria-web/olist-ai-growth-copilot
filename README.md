# Olist Growth Intelligence

A Streamlit dashboard for exploring Olist delivered-order performance and customer RFM segments. The repository includes the existing analysis scripts and the two Parquet outputs used by the app. Raw CSV source data is not included.

## Setup

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

To regenerate the Parquet files, place the six required Olist source files in this folder or a subfolder (`olist_orders_dataset.csv`, `olist_customers_dataset.csv`, `olist_order_items_dataset.csv`, `olist_order_reviews_dataset.csv`, `olist_products_dataset.csv`, and `product_category_name_translation.csv`), then run:

```bash
python 01_sql_prep.py
python 02_analysis.py
```

The CSV files are excluded by `.gitignore`. The optional Gemini insight feature reads its API key from the app's password field; do not commit keys or secrets.

## Verified Olist metrics

Computed from the included delivered-order and RFM Parquet data:

| Metric | Result |
|---|---:|
| Unique customers | 93,350 |
| Delivered orders | 96,470 |
| Repeat purchase rate | 3.00% |
| Late deliveries | 6.77% (6,534 orders) |
| Average review rating | 4.16 / 5 |
| Late-minus-on-time review difference | -2.02 points (2.27 vs. 4.29) |
