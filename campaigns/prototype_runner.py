#!/usr/bin/env python3
"""Build guarded campaign eligibility queues and a synthetic, sanitized preview.

The committed parquet files are historical analytics, not send-ready customer
records. The runner keeps identifiers in memory and writes only synthetic
examples to the preview JSON. For live queue work, supply an external JSON
suppression file with ``suppressed_customer_ids`` and ``last_contacted_at``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RFM = ROOT / "olist_rfm.parquet"
DEFAULT_PREVIEW = Path(__file__).resolve().parent / "sample_queue_preview.json"
COOLDOWN_DAYS = 30
RECENT_DAYS = 90

ALIASES = {
    "customer_id": ("customer_unique_id", "customer_id", "customerid"),
    "frequency": ("frequency", "order_count", "orders_count", "purchase_count"),
    "recency_days": ("recency_days", "recency", "days_since_last_order"),
    "first_order_late": ("first_order_late", "first_order_delayed", "first_delivery_late"),
}
REQUIRED = set(ALIASES)


def _normalized_name(name: Any) -> str:
    return "".join(character for character in str(name).lower() if character.isalnum())


def normalize_columns(frame: pd.DataFrame) -> pd.DataFrame | None:
    """Map known column aliases; return None if the schema cannot support both tracks."""
    normalized = {_normalized_name(column): column for column in frame.columns}
    rename: dict[Any, str] = {}
    for target, aliases in ALIASES.items():
        source = next((normalized[_normalized_name(alias)] for alias in aliases
                       if _normalized_name(alias) in normalized), None)
        if source is None:
            return None
        rename[source] = target
    result = frame.rename(columns=rename)
    if result["customer_id"].isna().all():
        return None
    return result


def synthetic_examples() -> pd.DataFrame:
    """Documented safe fallback used when the parquet file/schema is unavailable."""
    rows = [
        ("synthetic-a-recent", 1, 21, 0),
        ("synthetic-a-cooldown", 1, 42, 0),
        ("synthetic-a-repeat", 2, 14, 0),
        ("synthetic-b-delayed", 1, 38, 1),
        ("synthetic-b-cooldown", 2, 61, 1),
        ("synthetic-b-on-time", 1, 12, 0),
    ]
    return pd.DataFrame(rows, columns=["customer_id", "frequency", "recency_days", "first_order_late"])


def load_rfm(path: Path) -> tuple[pd.DataFrame, bool]:
    try:
        frame = pd.read_parquet(path)
    except (OSError, ValueError, ImportError) as exc:
        print(f"Warning: could not read {path} ({exc}); using documented synthetic examples.", file=sys.stderr)
        return synthetic_examples(), True

    normalized = normalize_columns(frame)
    if normalized is None:
        print("Warning: RFM columns do not support both campaign rules; using documented synthetic examples.",
              file=sys.stderr)
        return synthetic_examples(), True
    return normalized, False


def load_guardrail_file(path: Path | None) -> tuple[set[str], dict[str, date]]:
    if path is None:
        return set(), {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Guardrail JSON must be an object.")
    suppressed = data.get("suppressed_customer_ids", [])
    contacted = data.get("last_contacted_at", {})
    if not isinstance(suppressed, list) or not isinstance(contacted, dict):
        raise ValueError("Guardrail JSON requires a list 'suppressed_customer_ids' and an object 'last_contacted_at'.")

    last_contacted: dict[str, date] = {}
    for customer_id, raw_date in contacted.items():
        last_contacted[str(customer_id)] = date.fromisoformat(str(raw_date)[:10])
    return {str(customer_id) for customer_id in suppressed}, last_contacted


def holdout_assignment(customer_ids: list[str], track: str) -> dict[str, str]:
    ranked = sorted(
        customer_ids,
        key=lambda customer_id: hashlib.sha256(
            f"olist-campaign-v1:{track}:{customer_id}".encode("utf-8")
        ).digest(),
    )
    holdout_count = len(ranked) // 5
    holdout_ids = set(ranked[:holdout_count])
    return {
        customer_id: "holdout" if customer_id in holdout_ids else "treatment"
        for customer_id in customer_ids
    }


def customer_payload(track: str) -> dict[str, Any]:
    if track == "track_a":
        return {
            "email": {
                "subject": "A little something for your next favorite find",
                "body": "Hi [First Name], thanks for shopping with us. We picked a few more favorites we think you’ll love. Enjoy [Offer] on your next order this week. Browse the collection: [Shop Link].",
            },
            "push": {
                "title": "Your next favorite is waiting",
                "body": "Enjoy [Offer] on your next order this week. Take a look: [Shop Link]",
            },
            "coupon": {"type": "second_order_discount", "code": "SECONDORDER10", "discount_percent": 10,
                       "expires_in_days": 7},
        }
    return {
        "email": {
            "subject": "We’re sorry your delivery was delayed",
            "body": "Hi [First Name], your recent delivery took longer than expected, and we’re sorry for the inconvenience. Please accept [Free-Shipping Voucher] for a future order: [Voucher Link].",
        },
        "push": {
            "title": "We’re sorry we kept you waiting",
            "body": "Please accept a free-shipping voucher for your next order: [Voucher Link]",
        },
        "voucher": {"type": "free_shipping", "code": "SERVICE-RECOVERY", "expires_in_days": 7},
    }


def make_queues(
    rfm: pd.DataFrame,
    suppressed_ids: set[str],
    last_contacted: dict[str, date],
    as_of: date,
    cooldown_days: int,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, int]]]:
    queues: dict[str, list[dict[str, Any]]] = {"track_a": [], "track_b": []}
    counts = {
        track: {"candidates": 0, "eligible": 0, "suppressed_opt_out": 0, "suppressed_cooldown": 0,
                "suppressed_missing_id": 0, "suppressed_other_track": 0}
        for track in queues
    }
    provisional: dict[str, list[dict[str, Any]]] = {"track_a": [], "track_b": []}
    assigned_ids: set[str] = set()
    for _, row in rfm.iterrows():
        customer_id = str(row["customer_id"]).strip() if pd.notna(row["customer_id"]) else ""
        try:
            frequency = int(row["frequency"])
            recency = float(row["recency_days"])
            first_late = int(row["first_order_late"])
        except (TypeError, ValueError, OverflowError):
            continue

        candidates = []
        if frequency == 1 and 0 <= recency <= RECENT_DAYS:
            candidates.append("track_a")
        if first_late == 1:
            candidates.append("track_b")

        for track in ("track_b", "track_a"):
            if track not in candidates:
                continue
            counts[track]["candidates"] += 1
            if not customer_id:
                counts[track]["suppressed_missing_id"] += 1
                continue
            if customer_id in assigned_ids:
                counts[track]["suppressed_other_track"] += 1
                continue
            if customer_id in suppressed_ids:
                counts[track]["suppressed_opt_out"] += 1
                continue
            contacted = last_contacted.get(customer_id)
            if contacted is not None and as_of - contacted < timedelta(days=cooldown_days):
                counts[track]["suppressed_cooldown"] += 1
                continue
            counts[track]["eligible"] += 1
            assigned_ids.add(customer_id)
            provisional[track].append({
                "customer_id": customer_id,
                "payload": customer_payload(track),
            })
    for track in queues:
        groups = holdout_assignment(
            [item["customer_id"] for item in provisional[track]],
            track,
        )
        queues[track] = [
            {**item, "experiment_group": groups[item["customer_id"]]}
            for item in provisional[track]
        ]
    return queues, counts


def preview_artifact(as_of: date, cooldown_days: int) -> dict[str, Any]:
    """Create stable preview examples from synthetic IDs, never parquet IDs."""
    # Add enough synthetic examples to demonstrate the deterministic 80/20 split.
    rows = []
    for track in ("track_a", "track_b"):
        for index in range(1, 11):
            rows.append((f"preview-{track}-{index:02d}", 1 if track == "track_a" else 2, 30,
                         int(track == "track_b")))
    examples = pd.DataFrame(rows, columns=["customer_id", "frequency", "recency_days", "first_order_late"])
    queues, counts = make_queues(examples, set(), {}, as_of, cooldown_days)
    sample_payloads: dict[str, dict[str, Any]] = {}
    for track, items in queues.items():
        treatment = next(item for item in items if item["experiment_group"] == "treatment")
        holdout = next(item for item in items if item["experiment_group"] == "holdout")
        sample_payloads[track] = {
            "treatment_example": {"experiment_group": "treatment", "payload": treatment["payload"]},
            "holdout_example": {"experiment_group": "holdout", "dispatch": False},
            "synthetic_split_check": {
                "synthetic_candidates": counts[track]["candidates"],
                "treatment": sum(item["experiment_group"] == "treatment" for item in items),
                "holdout": sum(item["experiment_group"] == "holdout" for item in items),
            },
        }
        assert holdout["experiment_group"] == "holdout"
    return {
        "notice": "Synthetic examples only. No customer identifiers or real contact data are included.",
        "experiment_split": {"treatment_percent": 80, "holdout_percent": 20, "assignment": "stable SHA-256 bucket per track"},
        "guardrails": {
            "cooldown_days": cooldown_days,
            "suppression": "opt-outs and recent contacts are excluded before experiment assignment",
            "holdout_dispatch": "never send email or push to holdout",
        },
        "examples": sample_payloads,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rfm", type=Path, default=DEFAULT_RFM)
    parser.add_argument("--guardrails", type=Path,
                        help="External JSON with suppressed_customer_ids and last_contacted_at; never commit live data.")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today(),
                        help="ISO date used for deterministic cooldown evaluation (default: today).")
    parser.add_argument("--cooldown-days", type=int, default=COOLDOWN_DAYS)
    parser.add_argument("--preview-output", type=Path, default=DEFAULT_PREVIEW)
    parser.add_argument("--queue-output", type=Path,
                        help="Optional external JSON path for queues containing customer IDs; keep outside git.")
    args = parser.parse_args()
    if args.cooldown_days < 0:
        parser.error("--cooldown-days must be non-negative")

    suppressed_ids, last_contacted = load_guardrail_file(args.guardrails)
    rfm, synthetic_fallback = load_rfm(args.rfm)
    queues, counts = make_queues(rfm, suppressed_ids, last_contacted, args.as_of, args.cooldown_days)
    print(f"Input mode: {'synthetic fallback' if synthetic_fallback else 'parquet snapshot'}")
    for track in ("track_a", "track_b"):
        print(f"{track}: {counts[track]}")
        print(f"  treatment={sum(item['experiment_group'] == 'treatment' for item in queues[track])}, "
              f"holdout={sum(item['experiment_group'] == 'holdout' for item in queues[track])}")
    if args.queue_output is not None:
        args.queue_output.parent.mkdir(parents=True, exist_ok=True)
        private_queues = {
            track: [
                {**item, "dispatch": item["experiment_group"] == "treatment"}
                for item in items
            ]
            for track, items in queues.items()
        }
        args.queue_output.write_text(
            json.dumps({"counts": counts, "queues": private_queues}, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"Customer-ID queues written to {args.queue_output}; keep this file outside git.")

    args.preview_output.parent.mkdir(parents=True, exist_ok=True)
    args.preview_output.write_text(
        json.dumps(preview_artifact(args.as_of, args.cooldown_days), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Synthetic sanitized preview written to {args.preview_output}")


if __name__ == "__main__":
    main()
