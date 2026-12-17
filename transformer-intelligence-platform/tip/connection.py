"""Check whether a transformer can take a new connection.

This is decision SUPPORT: it flags cases for an engineer, it does not approve
anything. The 80 % planning limit is a placeholder (see config.py).
"""
from __future__ import annotations

from typing import List

from .analysis import AnalysisResult, status_for
from .config import PLANNING_LIMIT_PCT, REVIEW_HIGH_END_PCT
from .estimation import raw_peak_kva


def _added_kva(result: AnalysisResult, tid: str, new: List[tuple]) -> float:
    existing = result.customers.get(tid, [])
    before = raw_peak_kva(existing) or 0.0
    after = raw_peak_kva(existing + new) or 0.0
    return max(0.0, after - before) * result.calibration["factor"]


def check_connection(result: AnalysisResult, transformer_id: str, category: str, monthly_kwh: float, count: int = 1) -> dict:
    row = result.by_id.get(transformer_id)
    if row is None:
        raise KeyError(transformer_id)

    rated = row["rated_kva"]
    out = {
        "transformer_id": transformer_id,
        "source": row["source"],
        "rated_kva": rated,
        "request": {"category": category, "monthly_kwh": monthly_kwh, "count": count},
        "planning_limit_pct": PLANNING_LIMIT_PCT,
        "caveats": [
            "Decision support only: an engineer must approve every connection.",
            "Limits and demand factors are prototype placeholders, not EEU-approved values.",
        ],
    }

    if row["source"] == "UNKNOWN":
        out.update(
            verdict="NEEDS_MEASUREMENT",
            explanation=["The load of this transformer is unknown, so the effect of a new connection cannot be judged. Measure it or complete its customer records first."],
            alternatives=_alternatives(result, row),
        )
        return out

    new = [(category, monthly_kwh)] * count
    added = _added_kva(result, transformer_id, new)
    new_peak = row["peak_kva"] + added
    new_high = (row["high_kva"] + added) if row["source"] == "ESTIMATED" else new_peak
    util = new_peak / rated * 100
    util_high = new_high / rated * 100
    limit_kva = rated * PLANNING_LIMIT_PCT / 100

    # how many more connections of this kind would still fit under the limit
    fits = 0
    for k in range(1, 1001):
        if row["peak_kva"] + _added_kva(result, transformer_id, [(category, monthly_kwh)] * k) > limit_kva:
            break
        fits = k

    if util >= 100:
        verdict = "NOT_RECOMMENDED"
    elif util > PLANNING_LIMIT_PCT or (row["source"] == "ESTIMATED" and util_high >= 100):
        verdict = "ENGINEERING_REVIEW"
    elif row["source"] == "ESTIMATED" and util_high > REVIEW_HIGH_END_PCT:
        verdict = "ENGINEERING_REVIEW"
    else:
        verdict = "LIKELY_OK"

    expl = [
        f"Current peak load: {row['peak_kva']:.0f} kVA of {rated:.0f} kVA ({row['utilization_pct']:.0f} %), {row['source'].lower()}.",
        f"This request adds about {added:.1f} kVA at peak.",
        f"After connection: about {new_peak:.0f} kVA ({util:.0f} %), status {status_for(util)}.",
        f"Spare capacity under the {PLANNING_LIMIT_PCT:.0f} % planning limit: {limit_kva - new_peak:.0f} kVA.",
        f"Counting from today's load, about {fits} connections of this size would fit under the planning limit.",
    ]
    if row["source"] == "ESTIMATED":
        expl.append(f"The load is an ESTIMATE; allowing for its uncertainty the result could be as high as {util_high:.0f} %. Verify by measurement.")

    out.update(
        verdict=verdict,
        current_peak_kva=row["peak_kva"],
        added_kva=added,
        new_peak_kva=new_peak,
        new_utilization_pct=util,
        new_utilization_high_pct=util_high,
        spare_kva_at_limit=limit_kva - new_peak,
        connections_that_fit_before=fits,
        explanation=expl,
        alternatives=_alternatives(result, row) if verdict != "LIKELY_OK" else [],
    )
    return out


def _alternatives(result: AnalysisResult, row: dict) -> List[dict]:
    options = []
    for r in result.rows:
        if r["transformer_id"] == row["transformer_id"] or r["district"] != row["district"]:
            continue
        if r["source"] == "UNKNOWN" or r["utilization_pct"] >= 60:
            continue
        spare = r["rated_kva"] * PLANNING_LIMIT_PCT / 100 - r["peak_kva"]
        options.append({
            "transformer_id": r["transformer_id"],
            "district": r["district"],
            "source": r["source"],
            "utilization_pct": r["utilization_pct"],
            "spare_kva_at_limit": spare,
        })
    options.sort(key=lambda o: o["spare_kva_at_limit"], reverse=True)
    return options[:3]
