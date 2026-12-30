# Olist Growth Campaign Prototype — Product Requirements

## Problem

Only **3.00%** of customers repeat-purchase in the delivered-order snapshot. **6.77% of deliveries (6,534 orders)** were late, and late orders averaged **2.27 / 5** reviews versus **4.29 / 5** for on-time orders, a **-2.02-point** gap. This is an observed association, not causal proof that delivery delays caused lower ratings or churn.

## Two-track target strategy

Audience counts are verified from the committed `olist_rfm.parquet` and `olist_clean.parquet` snapshot; they are historical planning counts, not live audience sizes.

| Track | Eligibility | Snapshot audience |
| --- | --- | ---: |
| **A — Retention Loop** | One delivered order (`frequency == 1`) and recent (`recency_days <= 90`); eligible for a second-order incentive. | **17,898** |
| **B — Service Recovery** | First delivered order was late (`first_order_late == 1`); eligible for a free-shipping voucher. | **6,357** |

The raw audiences overlap: 655 customers match both criteria. The runner gives Track B priority, so its suppression-aware Track A queue has 17,243 candidates before opt-out/cooldown exclusions.

## Product decisions and trade-offs

- Use targeted second-order incentives and service-recovery vouchers rather than blanket discounting; this focuses spend but depends on usable audience and suppression data.
- Keep internal RFM attributes and performance metrics out of customer-facing copy. Use human-readable, empathetic messages and validate every generated payload before dispatch.
- Treat the historical parquet audience as a prototype snapshot. Production activation requires current consent, contactability, order, and campaign-history data.

## Success metrics and guardrails

- Measure incremental repeat conversion and review-score recovery against a randomized **80% treatment / 20% holdout** split; report results by track and avoid attributing causality without a valid experiment.
- Track net revenue after incentives and campaign cost. Set finance-approved margin and per-customer cost caps before launch.
- Suppress opt-outs, invalid/uncontactable profiles, customers with a recent campaign contact, and anyone inside the configured cooldown window. Honor channel consent and legal requirements.
- Assign a customer to at most one track per run; prioritize service recovery when audiences overlap.
- Holdouts receive no campaign dispatch. Keep assignment deterministic for reproducibility and log assignment, suppression reason, delivery, conversion, cost, and review outcomes.

## Assumptions and limitations

Historical spend is a planning proxy and excludes media, fulfillment, voucher redemption uncertainty, and operating costs. The dataset does not provide current consent, contact details, margin, or full campaign history; prototype queues must not be used for production sends without those checks.
