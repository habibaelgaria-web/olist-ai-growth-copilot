# Olist AI Growth Copilot

An interactive e-commerce analytics app that turns Olist order history into business KPIs, customer segments, and practical campaign scenarios. Built with Streamlit, DuckDB, pandas, and Plotly, it brings executive reporting and customer-growth planning into one dashboard.

## What it helps answer

- How are order volume, revenue, repeat purchases, and delivery performance trending across the dataset?
- How does late delivery relate to customer review scores?
- Which customer groups could be prioritized for retention or service-recovery campaigns?
- How do campaign assumptions change estimated cost and revenue?

## Dashboard

### Executive overview

The overview surfaces core business metrics, then compares review scores for on-time and late deliveries. In the included dataset snapshot, late orders average **2.27 / 5** versus **4.29 / 5** for on-time orders, a **-2.02-point** difference. This is an observed association, not evidence that delivery delays alone caused the difference.

### RFM segmentation and campaign simulator

Customers are grouped using recency, frequency, and monetary value. The dashboard includes two adjustable planning scenarios:

- **Retention loop:** model a second-order discount for recent, one-time buyers.
- **Service recovery:** model a free-shipping voucher for customers whose first order was delayed.

Change the expected conversion and incentive assumptions to see eligible audience size, expected buyers, estimated campaign cost, net revenue after incentives, and revenue-to-cost ratio. These are planning estimates based on historical segment spend; they are not causal ROI forecasts and exclude media and operating costs.

### AI growth copilot

Optionally generate two-track recommendations with Gemini. The request uses aggregate KPIs and segment summaries, not order-level rows or raw source files. Customer-facing copy is separated from internal analytics details.

For Streamlit Community Cloud, add the key in the app's **Settings → Secrets**:

```toml
GEMINI_API_KEY = "your-gemini-api-key"
```

The app loads `GEMINI_API_KEY` from Streamlit Secrets first, then from the environment. When either is configured, the dashboard shows a **Connected via Secrets** status and does not display the key. If neither is configured, you can optionally enter a key in the sidebar for the current session. For local runs, set the `GEMINI_API_KEY` environment variable or use an untracked `.streamlit/secrets.toml`; never commit that file or `.env`.

## Snapshot metrics

Metrics below are computed from the included delivered-order and RFM Parquet files.

| Metric | Result |
| --- | ---: |
| Delivered orders | 96,470 |
| Unique customers | 93,350 |
| Repeat purchase rate | 3.00% |
| Late deliveries | 6.77% (6,534 orders) |
| Average review rating | 4.16 / 5 |
| On-time vs. late average review | 4.29 vs. 2.27 |
| Late-minus-on-time review gap | -2.02 points |

## Dashboard Preview

<table>
  <tr>
    <td align="center"><strong>Executive Overview</strong><br><img src="./assets/executive-overview.png" alt="Executive Overview dashboard with KPIs and delivery review chart" width="100%"></td>
    <td align="center"><strong>Review Impact</strong><br><img src="./assets/review-impact.png" alt="Average review scores by delivery status" width="100%"></td>
  </tr>
  <tr>
    <td align="center"><strong>RFM &amp; Campaign Simulator</strong><br><img src="./assets/campaign-simulator.png" alt="Campaign simulator with segment, incentive, and revenue estimates" width="100%"></td>
    <td align="center"><strong>AI Growth Copilot — Retention</strong><br><img src="./assets/ai-growth-copilot-retention.png" alt="AI Growth Copilot retention recommendations" width="100%"></td>
  </tr>
  <tr>
    <td align="center"><strong>AI Growth Copilot — Service Recovery</strong><br><img src="./assets/ai-growth-copilot-service-recovery.png" alt="AI Growth Copilot service recovery recommendations" width="100%"></td>
    <td></td>
  </tr>
</table>

## Product, Growth, Marketing & Prototype

- [Product requirements (PRD)](./PRD.md) — problem, audiences, decisions, metrics, and guardrails.
- [Campaign brief](./campaigns/campaign_brief.md) — launch-ready copy and channel specs for both tracks.
- [Prototype runner](./campaigns/prototype_runner.py) — guarded eligibility queues and a synthetic sanitized preview. Run with `python campaigns/prototype_runner.py`; optional live suppression/cooldown history is supplied as an external JSON file with `--guardrails`, shaped like `{"suppressed_customer_ids": ["..."], "last_contacted_at": {"...": "YYYY-MM-DD"}}`. Add `--queue-output /path/outside/repo/queues.json` to explicitly export customer-ID queues; keep that file private and out of git.
- [n8n workflow template](./campaigns/n8n_workflow_template.json) — inactive workflow blueprint with provider endpoints left as placeholders.

The prototype starts with **17,898** recent one-time buyers for Track A and **6,357** customers whose first delivered order was delayed for Track B in the current snapshot. The audiences overlap by 655 customers; after service-recovery priority, Track A has **17,243** candidates before opt-out/cooldown exclusions. These are historical audience estimates, not production-ready contact lists. The runner then uses a deterministic 80/20 treatment/holdout split. Suppression and consent data must be current before dispatch. If parquet columns are unavailable or differ from supported aliases, the runner warns and uses documented synthetic examples instead.

## Data pipeline

The pipeline uses six Olist source CSVs: orders, customers, order items, order reviews, products, and product-category translations.

1. `01_sql_prep.py` locates those files, joins and aggregates them with DuckDB, filters to delivered orders, and writes `olist_clean.parquet`.
2. `02_analysis.py` calculates order KPIs and customer RFM features, then writes `olist_rfm.parquet`.
3. `app.py` reads both Parquet outputs and renders the interactive dashboard.

The source CSVs are not included. The two Parquet outputs are included so the dashboard can be explored without rebuilding the pipeline.

## Run locally

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

To rebuild the data outputs, place the six CSVs in the repository or a subfolder, then run:

```bash
python 01_sql_prep.py
python 02_analysis.py
```

Alternatively, pass a source folder to the preparation script:

```bash
python 01_sql_prep.py --data-dir /path/to/olist-csvs
```

## Tech stack

Python · Streamlit · DuckDB · pandas · PyArrow · Plotly · Gemini API (optional)

## Project files

| File | Purpose |
| --- | --- |
| `app.py` | Dashboard, campaign simulator, and optional AI recommendations |
| `01_sql_prep.py` | Source CSV preparation and delivered-order dataset generation |
| `02_analysis.py` | KPI calculation and RFM segmentation |
| `olist_clean.parquet` | Prepared delivered-order dataset |
| `olist_rfm.parquet` | Customer-level RFM features and segments |
