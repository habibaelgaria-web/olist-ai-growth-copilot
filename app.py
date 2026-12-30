from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st


BASE_DIR = Path(__file__).resolve().parent
ORDERS_PATH = BASE_DIR / "olist_clean.parquet"
RFM_PATH = BASE_DIR / "olist_rfm.parquet"
SUMMARY_PATHS = (BASE_DIR / "olist_summary.json", BASE_DIR / "olist_summary.csv", BASE_DIR / "summary.json", BASE_DIR / "summary.csv")
ACCENT = "#9b59b6"


def load_summary_fallback() -> tuple[dict | None, Path | None]:
    for path in SUMMARY_PATHS:
        if not path.is_file():
            continue
        if path.suffix.lower() == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("summary"), dict):
                data = data["summary"]
            if isinstance(data, list) and data and isinstance(data[0], dict):
                data = data[0]
            if not isinstance(data, dict):
                raise ValueError(f"Summary JSON must contain an object or a row object: {path}")
            return data, path

        frame = pd.read_csv(path)
        if frame.empty:
            raise ValueError(f"Summary CSV contains no rows: {path}")
        normalized = {str(column).strip().lower(): column for column in frame.columns}
        key_column = next((normalized[key] for key in ("metric", "name", "key") if key in normalized), None)
        value_column = next((normalized[key] for key in ("value", "amount", "count") if key in normalized), None)
        if key_column is not None and value_column is not None:
            data = dict(zip(frame[key_column].astype(str), frame[value_column]))
        else:
            data = frame.iloc[0].to_dict()
        return data, path
    return None, None

st.set_page_config(page_title="Olist Growth Intelligence", page_icon="📦", layout="wide")
st.markdown(
    """
    <style>
      .stApp { background: #101018; }
      [data-testid="stMetric"] { background: #1b1b28; border: 1px solid #30283b; padding: 16px; border-radius: 12px; }
      .block-container { padding-top: 1.6rem; }
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("📦 Olist Growth Intelligence")
st.caption("Brazilian e-commerce performance, retention, and campaign planning")

with st.sidebar:
    st.header("AI Growth Copilot")
    try:
        api_key = st.secrets.get("GEMINI_API_KEY")
    except FileNotFoundError:
        api_key = None
    api_key = api_key or os.getenv("GEMINI_API_KEY")
    if api_key:
        st.caption("Connected via Secrets")
    else:
        api_key = st.text_input("Gemini API key", type="password", help="Used only for the insight request in this session.")
    st.caption("The AI receives aggregate KPIs and segment summaries, never order-level rows or raw CSVs.")

if not ORDERS_PATH.is_file() or not RFM_PATH.is_file():
    missing_paths = [path for path in (ORDERS_PATH, RFM_PATH) if not path.is_file()]
    try:
        fallback_summary, fallback_path = load_summary_fallback()
    except (OSError, ValueError, pd.errors.ParserError) as exc:
        st.error(f"Could not load the optional summary fallback: {exc}")
        fallback_summary, fallback_path = None, None
    if fallback_summary is not None:
        st.info(f"Loaded pre-aggregated KPIs from `{fallback_path.name}`. Detailed order charts and RFM campaign analysis require both Parquet files.")
        st.json(fallback_summary)
    missing_text = ", ".join(str(path) for path in missing_paths)
    st.error(
        f"Required analytics data is missing: {missing_text}. "
        "Restore the Parquet files or regenerate them with `python 01_sql_prep.py` and `python 02_analysis.py`."
    )
    st.stop()

try:
    orders = pd.read_parquet(ORDERS_PATH)
    rfm = pd.read_parquet(RFM_PATH)
except (OSError, ValueError, ImportError) as exc:
    st.error(f"Could not read the Olist Parquet files: {exc}")
    st.stop()

required_order_columns = {
    "order_id", "customer_unique_id", "revenue", "is_late", "review_score", "order_purchase_timestamp"
}
missing_order_columns = sorted(required_order_columns.difference(orders.columns))
if missing_order_columns:
    st.error(f"`{ORDERS_PATH.name}` is missing required columns: {', '.join(missing_order_columns)}")
    st.stop()
required_rfm_columns = {"customer_unique_id", "segment", "monetary", "recency_days"}
missing_rfm_columns = sorted(required_rfm_columns.difference(rfm.columns))
if missing_rfm_columns:
    st.error(f"`{RFM_PATH.name}` is missing required columns: {', '.join(missing_rfm_columns)}")
    st.stop()

orders["revenue"] = pd.to_numeric(orders["revenue"], errors="coerce").fillna(0)
orders["is_late"] = pd.to_numeric(orders["is_late"], errors="coerce").fillna(0).astype(int)
orders["review_score"] = pd.to_numeric(orders["review_score"], errors="coerce")
orders["order_purchase_timestamp"] = pd.to_datetime(orders["order_purchase_timestamp"], errors="coerce")
orders = orders.drop_duplicates("order_id")
customer_orders = orders.groupby("customer_unique_id")["order_id"].nunique()
late_reviews = orders.loc[orders["is_late"] == 1, "review_score"].mean()
on_time_reviews = orders.loc[orders["is_late"] == 0, "review_score"].mean()
review_gap = late_reviews - on_time_reviews if pd.notna(late_reviews) and pd.notna(on_time_reviews) else None
summary = {
    "total_orders": int(orders["order_id"].nunique()),
    "unique_customers": int(orders["customer_unique_id"].nunique()),
    "late_orders": int(orders["is_late"].sum()),
    "total_revenue_brl": float(orders["revenue"].sum()),
    "aov_brl": float(orders["revenue"].sum() / orders["order_id"].nunique()) if orders["order_id"].nunique() else 0.0,
    "repeat_purchase_rate": float((customer_orders > 1).mean()) if len(customer_orders) else 0.0,
    "late_delivery_rate": float(orders["is_late"].mean()) if len(orders) else 0.0,
    "avg_review_score": float(orders["review_score"].mean()),
    "late_avg_review": float(late_reviews) if pd.notna(late_reviews) else None,
    "on_time_avg_review": float(on_time_reviews) if pd.notna(on_time_reviews) else None,
    "late_review_gap": float(review_gap) if review_gap is not None else None,
}

TEMPLATE = "plotly_dark"
tab_exec, tab_rfm, tab_ai = st.tabs(["Executive Overview", "RFM & Win-Back Simulator", "AI Growth Copilot"])

with tab_exec:
    st.subheader("Executive KPIs")
    metrics = [
        ("Total Orders", f"{summary['total_orders']:,}"),
        ("Unique Customers", f"{summary['unique_customers']:,}"),
        ("Total Revenue", f"R$ {summary['total_revenue_brl']:,.0f}"),
        ("Average Order Value", f"R$ {summary['aov_brl']:,.2f}"),
        ("Repeat Purchase Rate", f"{summary['repeat_purchase_rate']:.2%}"),
        ("Late Delivery Rate", f"{summary['late_delivery_rate']:.2%}"),
        ("Late Orders", f"{summary['late_orders']:,}"),
        ("Average Review", f"{summary['avg_review_score']:.2f} / 5"),
    ]
    for start in range(0, len(metrics), 4):
        columns = st.columns(min(4, len(metrics) - start))
        for column, (label, value) in zip(columns, metrics[start:start + 4]):
            column.metric(label, value)

    st.subheader("Late Delivery Impact on Reviews")
    impact = pd.DataFrame({"Delivery status": ["On time", "Late"], "Average review score": [on_time_reviews, late_reviews]}).dropna()
    if impact.empty:
        st.info("Review scores are not available for both delivery groups.")
    else:
        chart = px.bar(impact, x="Delivery status", y="Average review score", color="Delivery status",
                       color_discrete_map={"On time": "#4e9f8a", "Late": ACCENT},
                       title="Average order review score by delivery status", template=TEMPLATE, range_y=[0, 5])
        chart.update_layout(showlegend=False)
        st.plotly_chart(chart, use_container_width=True)
        if review_gap is not None:
            st.metric("Late vs. on-time review difference", f"{review_gap:+.2f} points", help="Negative values indicate lower average scores for late deliveries.")

with tab_rfm:
    st.subheader("Customer Segments")
    segment_counts = rfm["segment"].value_counts().rename_axis("Segment").reset_index(name="Customers")
    if segment_counts.empty:
        st.info("No customer segments are available.")
    else:
        left, right = st.columns([1, 1])
        with left:
            fig = px.pie(segment_counts, names="Segment", values="Customers", hole=0.55,
                         color_discrete_sequence=[ACCENT, "#6c5ce7", "#3498db", "#1abc9c"], template=TEMPLATE)
            st.plotly_chart(fig, use_container_width=True)
        with right:
            st.dataframe(segment_counts, hide_index=True, use_container_width=True)
    st.divider()
    st.subheader("Two-Track Campaign ROI Simulator")
    campaign_track = st.radio(
        "Choose a campaign track",
        ["Track 1 — Retention Loop", "Track 2 — Service Recovery"],
        horizontal=True,
    )
    if campaign_track == "Track 1 — Retention Loop":
        target_segment = "Recent / Potential"
        target = rfm[rfm["segment"] == target_segment]
        st.caption("Second-order activation: reach warm buyers before day 60 with a targeted second-order incentive.")
        controls = st.columns(2)
        incentive_pct = controls[0].slider("Second-order discount (%)", min_value=0, max_value=50, value=10, key="retention_discount")
        conversion_pct = controls[1].slider("Expected conversion rate (%)", min_value=1, max_value=100, value=8, key="retention_conversion")
    else:
        target_segment = "At-Risk (Delayed 1st Order)"
        target = rfm[rfm["segment"] == target_segment]
        st.caption("Service recovery: send an apology and free-shipping voucher to rebuild trust after a delayed first order.")
        controls = st.columns(2)
        voucher_brl = controls[0].slider("Free-shipping voucher (BRL per buyer)", min_value=0, max_value=100, value=20, key="recovery_voucher")
        conversion_pct = controls[1].slider("Expected recovery rate (%)", min_value=1, max_value=100, value=5, key="recovery_conversion")

    eligible_customers = len(target)
    avg_customer_value = float(target["monetary"].median()) if eligible_customers else 0.0
    expected_buyers = eligible_customers * conversion_pct / 100
    projected_gross = expected_buyers * avg_customer_value
    campaign_cost = projected_gross * incentive_pct / 100 if campaign_track == "Track 1 — Retention Loop" else expected_buyers * voucher_brl
    net_after_incentive = projected_gross - campaign_cost
    roi = net_after_incentive / campaign_cost if campaign_cost > 0 else None
    cost_label = "Discount cost" if campaign_track == "Track 1 — Retention Loop" else "Voucher cost"
    st.caption("Spend is estimated using the target segment's median historical customer spend. Campaign cost includes only the selected discount or voucher, not media or operating costs; this is a planning estimate, not causal ROI.")
    result_cols = st.columns(4)
    result_cols[0].metric("Target segment", target_segment)
    result_cols[1].metric("Eligible customers", f"{eligible_customers:,}")
    result_cols[2].metric("Expected buyers", f"{expected_buyers:,.0f}")
    result_cols[3].metric("Median spend / buyer", f"R$ {avg_customer_value:,.2f}")
    result_cols = st.columns(3)
    result_cols[0].metric("Estimated campaign cost", f"R$ {campaign_cost:,.0f}", help=cost_label)
    result_cols[1].metric("Net revenue after incentive", f"R$ {net_after_incentive:,.0f}")
    result_cols[2].metric("Revenue / campaign cost", f"{roi:.2f}x" if roi is not None else "N/A")

with tab_ai:
    st.subheader("AI-powered Growth Recommendations")
    st.write("Generate actionable growth ideas from aggregate business performance and customer segment data.")
    if st.button("Generate growth insights", type="primary"):
        if not api_key:
            st.error("Enter a Gemini API key in the sidebar to generate recommendations.")
        else:
            segment_summary = rfm.groupby("segment").agg(
                customers=("customer_unique_id", "nunique"),
                median_spend_brl=("monetary", "median"),
                median_recency_days=("recency_days", "median"),
            ).round(2).to_dict(orient="index")
            prompt = (
                "You are a senior e-commerce growth strategist. Use only these aggregate statistics; do not infer unavailable facts. "
                "Do NOT claim that late deliveries (6.77% of orders) are the primary cause of the entire 71.9% hibernating "
                "one-time-buyer base; the data shows an association, not causation. Structure recommendations as two tracks.\n"
                "For EACH track, produce these sections in order: Audience Rationale, Growth Hypothesis, Video Ad Hooks, "
                "Push Notifications, and Email Copy.\n"
                "Track 1 — Retention Loop: target Recent / Potential (19,303 customers). Recommend second-order activation "
                "before day 60 to help warm buyers become Champions / Loyal rather than slide into Hibernating.\n"
                "Track 2 — Service Recovery: target At-Risk - Delayed 1st Order (6,357 customers). Recommend a targeted apology "
                "and free-shipping voucher to rebuild trust following a delayed first order. The review averages are 4.29 on-time "
                "and 2.27 late; report the gap consistently as 4.29 - 2.27 = -2.02 points. Do not round or restate this gap differently.\n"
                "STRICT ANALYTICS/COPY SEPARATION: Keep every statistic and internal analytics term—including customer counts, "
                "median spend, recency thresholds, review scores/gaps, internal RFM segment names (such as Champions, At-Risk, "
                "or Hibernating), and internal timing cutoffs such as day 60—ONLY in Audience Rationale and Growth Hypothesis. "
                "Never include any of those metrics or internal terms in Video Ad Hooks, Push Notifications, or Email Copy. "
                "Customer-facing deliverables must sound natural and ready to send to a real customer; use placeholders such as "
                "[First Name] where appropriate and natural urgency such as 'this week' or 'the next 7 days'. Never expose internal "
                "segment labels, median values, internal day cutoffs, or negative internal review scores (including 2.27) in copy.\n"
                "For each track, provide tailored short-form video ad hooks, push notification copy, and email subject/body with "
                "a clear CTA. Keep recommendations concise, data-backed, and label hypotheses as hypotheses.\n"
                f"Aggregate KPIs: {summary}\nRFM segment aggregates: {segment_summary}"
            )
            try:
                from google import genai

                client = genai.Client(api_key=api_key)
                response = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt)
                if not response.text:
                    st.error("Gemini returned an empty response. Try again or check the API key and model access.")
                else:
                    st.markdown(response.text)
            except Exception as exc:
                st.error(f"Gemini request failed: {exc}")

with st.expander("Campaign Prototype Preview"):
    preview_path = BASE_DIR / "campaigns" / "sample_queue_preview.json"
    try:
        prototype_preview = json.loads(preview_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        st.error(f"Could not load the campaign prototype preview: {exc}")
    else:
        split = prototype_preview["experiment_split"]
        st.caption(
            f"Deterministic experiment split: {split['treatment_percent']}% treatment / "
            f"{split['holdout_percent']}% holdout. Holdout customers are never dispatched."
        )
        st.caption(
            f"{prototype_preview['guardrails']['cooldown_days']}-day cooldown; "
            f"{prototype_preview['guardrails']['suppression']}"
        )
        track_labels = {"track_a": "Track A — Retention Loop", "track_b": "Track B — Service Recovery"}
        for track, label in track_labels.items():
            st.markdown(f"**{label}**")
            st.json(prototype_preview["examples"][track]["treatment_example"]["payload"])
