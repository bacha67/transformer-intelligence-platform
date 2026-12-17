"""Turn raw records into one clear row per transformer.

Every transformer gets exactly one SOURCE:
  MEASURED   - from a transformer meter (strongest)
  ESTIMATED  - calculated from customer records, shown with a +/- range
  UNKNOWN    - not enough information; we say so instead of guessing

The dashboard must never present an ESTIMATED value as MEASURED.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .config import (
    MIN_READINGS_FOR_HIGH_CONFIDENCE,
    OVERLOAD_STATUS,
    PEAK_PERCENTILE,
    RISK_BANDS,
)
from .estimation import calibration, percentile, raw_peak_kva


def status_for(utilization_pct: float) -> str:
    for upper, name in RISK_BANDS:
        if utilization_pct < upper:
            return name
    return OVERLOAD_STATUS


@dataclass
class AnalysisResult:
    rows: List[dict]
    by_id: Dict[str, dict]
    calibration: dict
    customers: Dict[str, List[Tuple[str, float]]] = field(default_factory=dict)


def _action(row: dict) -> str:
    src, status = row["source"], row["status"]
    if src == "UNKNOWN":
        return "Load unknown. Customer records are missing or incomplete: survey the customers or measure the transformer."
    if src == "MEASURED":
        if status == OVERLOAD_STATUS:
            return "Measured overload. Check phase balance, move load to a neighbouring transformer, plan an upgrade."
        if status == "CRITICAL":
            return "Measured near limit. Rebalance load and hold new connections until reviewed."
        if status == "HIGH":
            return "High measured loading. Review before approving new connections."
        return "No action needed. Keep monitoring."
    # ESTIMATED
    if row["high_utilization_pct"] >= 100:
        return "Possible overload (estimate). Verify first: field measurement or install a transformer meter."
    if row["high_utilization_pct"] >= 90:
        return "Estimate is close to the limit. Measure it to confirm before approving new connections."
    return "Estimated load looks acceptable. Re-estimate when customers are added."


def analyze_all(conn: sqlite3.Connection) -> AnalysisResult:
    transformers = conn.execute("SELECT * FROM transformers ORDER BY transformer_id").fetchall()

    customers: Dict[str, List[Tuple[str, float]]] = defaultdict(list)
    for r in conn.execute("SELECT transformer_id, category, monthly_kwh FROM customers"):
        customers[r["transformer_id"]].append((r["category"], r["monthly_kwh"]))

    readings: Dict[str, List[float]] = defaultdict(list)
    for r in conn.execute("SELECT transformer_id, load_kva FROM meter_readings"):
        readings[r["transformer_id"]].append(r["load_kva"])

    # 1. measured peaks
    measured_peak: Dict[str, float] = {}
    for tid, values in readings.items():
        if values:
            measured_peak[tid] = percentile(values, PEAK_PERCENTILE)

    # 2. raw estimates and calibration against metered transformers
    raw: Dict[str, Optional[float]] = {t["transformer_id"]: raw_peak_kva(customers.get(t["transformer_id"], [])) for t in transformers}
    pairs = [(measured_peak[tid], raw[tid]) for tid in measured_peak if raw.get(tid)]
    calib = calibration(pairs)
    factor, band = calib["factor"], calib["band"]

    rows: List[dict] = []
    for t in transformers:
        tid, rated = t["transformer_id"], float(t["rated_kva"])
        n_cust = len(customers.get(tid, []))
        n_reads = len(readings.get(tid, []))
        row = {
            "transformer_id": tid,
            "district": t["district"],
            "rated_kva": rated,
            "installed_year": t["installed_year"],
            "lat": t["lat"],
            "lon": t["lon"],
            "is_metered": bool(t["is_metered"]),
            "n_customers": n_cust,
            "n_readings": n_reads,
            "raw_estimate_kva": raw[tid],
        }
        if tid in measured_peak:
            peak = measured_peak[tid]
            row.update(
                source="MEASURED", peak_kva=peak, low_kva=peak, high_kva=peak,
                confidence="HIGH" if n_reads >= MIN_READINGS_FOR_HIGH_CONFIDENCE else "MEDIUM",
            )
        elif raw[tid]:
            est = raw[tid] * factor
            conf = "MEDIUM" if (calib["calibrated"] and n_cust >= 10) else "LOW"
            row.update(
                source="ESTIMATED", peak_kva=est, low_kva=est * (1 - band), high_kva=est * (1 + band),
                confidence=conf,
            )
        else:
            row.update(source="UNKNOWN", peak_kva=None, low_kva=None, high_kva=None, confidence="NONE")

        if row["peak_kva"] is not None:
            row["utilization_pct"] = row["peak_kva"] / rated * 100
            row["high_utilization_pct"] = row["high_kva"] / rated * 100
            row["status"] = status_for(row["utilization_pct"])
            row["possible_overload"] = row["source"] == "ESTIMATED" and row["high_utilization_pct"] >= 100
        else:
            row["utilization_pct"] = None
            row["high_utilization_pct"] = None
            row["status"] = "UNKNOWN"
            row["possible_overload"] = False
        row["action"] = _action(row)
        rows.append(row)

    return AnalysisResult(rows=rows, by_id={r["transformer_id"]: r for r in rows}, calibration=calib, customers=dict(customers))


def validate_against_truth(conn: sqlite3.Connection, result: AnalysisResult) -> dict:
    """SIMULATION ONLY. Compare estimates with the known true peak."""
    truth = {r["transformer_id"]: r["true_peak_kva"] for r in conn.execute("SELECT * FROM synthetic_truth")}
    est = [r for r in result.rows if r["source"] == "ESTIMATED" and r["transformer_id"] in truth]
    if not est:
        return {"available": False}

    abs_err, pct_err, raw_pct_err, inside = [], [], [], 0
    for r in est:
        t = truth[r["transformer_id"]]
        abs_err.append(abs(r["peak_kva"] - t))
        pct_err.append(abs(r["peak_kva"] - t) / t * 100)
        if r["raw_estimate_kva"]:
            raw_pct_err.append(abs(r["raw_estimate_kva"] - t) / t * 100)
        if r["low_kva"] <= t <= r["high_kva"]:
            inside += 1

    true_over = {r["transformer_id"] for r in est if truth[r["transformer_id"]] >= r["rated_kva"]}
    flagged = {r["transformer_id"] for r in est if r["high_utilization_pct"] >= 100}
    verify = {r["transformer_id"] for r in est if r["high_utilization_pct"] >= 90}
    caught = true_over & flagged
    return {
        "available": True,
        "n_estimated": len(est),
        "mean_abs_error_kva": sum(abs_err) / len(abs_err),
        "mean_abs_pct_error": sum(pct_err) / len(pct_err),
        "uncalibrated_mean_abs_pct_error": (sum(raw_pct_err) / len(raw_pct_err)) if raw_pct_err else None,
        "share_inside_band_pct": inside / len(est) * 100,
        "true_overloads": len(true_over),
        "overloads_flagged": len(caught),
        "flagged_total": len(flagged),
        "false_alarms": len(flagged - true_over),
        "verify_list_size": len(verify),
        "overloads_in_verify_list": len(true_over & verify),
        "note": "Simulated data only, and the simulator is partly built on the same ideas as the estimator, so real accuracy will be worse. With only a few true overloads these counts are small-sample. Measure on EEU's data during the immersion.",
    }
