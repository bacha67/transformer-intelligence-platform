"""Generate a SIMULATED distribution network.

Everything produced here is synthetic. It is shaped like the situation in
EEU's challenge brief (few metered transformers, many unmetered ones, some
customer records missing) but it is NOT EEU data and proves nothing about
EEU's real network.

Run:  python -m tip.generate_data
"""
from __future__ import annotations

import argparse
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from . import db
from .config import (
    CATEGORIES,
    DB_PATH,
    HOURS_PER_MONTH,
    PEAK_PERCENTILE,
    POWER_FACTOR,
)

CAPACITIES = [100, 160, 200, 250, 315, 400, 500]
CAP_WEIGHTS = [0.12, 0.15, 0.20, 0.20, 0.16, 0.10, 0.07]

DISTRICTS = {
    "District-A": (9.012, 38.742),
    "District-B": (9.028, 38.790),
    "District-C": (8.995, 38.765),
    "District-D": (9.040, 38.735),
    "District-E": (8.980, 38.800),
}

START = datetime(2026, 11, 16, 0, 0)  # fixed so results are reproducible
DAYS = 30

CAT_PROBS = [0.86, 0.10, 0.04]  # residential, commercial, workshop
KWH_MEDIAN = {"RESIDENTIAL": 200.0, "COMMERCIAL": 900.0, "WORKSHOP": 2500.0}
KWH_SIGMA = {"RESIDENTIAL": 0.55, "COMMERCIAL": 0.70, "WORKSHOP": 0.80}

# Weekend demand relative to a weekday (Sat/Sun), per category.
WEEKEND = {"RESIDENTIAL": 1.08, "COMMERCIAL": 0.85, "WORKSHOP": 0.60}

_H = np.arange(24, dtype=float)


def _g(h: np.ndarray, mu: float, sigma: float) -> np.ndarray:
    d = np.abs(h - mu)
    d = np.minimum(d, 24 - d)
    return np.exp(-0.5 * (d / sigma) ** 2)


def _norm(p: np.ndarray) -> np.ndarray:
    return p / p.mean()


# Typical shape of a day, average = 1.0
PROFILES = {
    "RESIDENTIAL": _norm(0.45 + 0.55 * _g(_H, 7, 1.5) + 1.5 * _g(_H, 19.5, 2.0) + 0.25 * _g(_H, 12.5, 2.5)),
    "COMMERCIAL": _norm(0.25 + 1.3 * _g(_H, 13, 3.5)),
    "WORKSHOP": _norm(0.2 + 1.4 * _g(_H, 11, 3.0) + 0.6 * _g(_H, 15.5, 2.0)),
}


def _target_utilization(rng: np.random.Generator) -> float:
    """Pick how loaded a transformer should be. A few are overloaded."""
    r = rng.random()
    if r < 0.08:
        return float(rng.uniform(1.00, 1.20))
    if r < 0.20:
        return float(rng.uniform(0.90, 1.00))
    if r < 0.40:
        return float(rng.uniform(0.80, 0.90))
    if r < 0.65:
        return float(rng.uniform(0.60, 0.80))
    return float(rng.uniform(0.25, 0.60))


def _build_customers(rng: np.random.Generator, target_kva: float):
    """Add customers until the expected recorded peak reaches target_kva."""
    exp_cat: Dict[str, np.ndarray] = {c: np.zeros(24) for c in CATEGORIES}
    customers = []
    while len(customers) < 5000:
        cat = str(rng.choice(CATEGORIES, p=CAT_PROBS))
        kwh = float(rng.lognormal(math.log(KWH_MEDIAN[cat]), KWH_SIGMA[cat]))
        exp_cat[cat] += (kwh / HOURS_PER_MONTH) * PROFILES[cat]
        customers.append((cat, round(kwh, 1)))
        total = sum(exp_cat.values())
        if total.max() / POWER_FACTOR >= target_kva and len(customers) >= 8:
            break
    return customers, exp_cat


def generate(
    db_path: Optional[Path] = None,
    seed: int = 42,
    n_transformers: int = 100,
    n_metered: int = 15,
    n_missing_records: int = 6,
) -> dict:
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()

    rng = np.random.default_rng(seed)
    conn = db.connect(path)
    db.init_schema(conn)

    ids = list(range(n_transformers))
    metered = set(int(i) for i in rng.choice(ids, size=n_metered, replace=False))
    rest = [i for i in ids if i not in metered]
    missing = set(int(i) for i in rng.choice(rest, size=n_missing_records, replace=False))

    n_hours = DAYS * 24
    stamps = [START + timedelta(hours=i) for i in range(n_hours)]
    hod = np.array([t.hour for t in stamps])
    weekend = np.array([t.weekday() >= 5 for t in stamps])

    tr_rows, cust_rows, read_rows, truth_rows = [], [], [], []
    cust_counter = 0

    for i in ids:
        tid = f"TR-{i + 1:03d}"
        district = list(DISTRICTS)[i % len(DISTRICTS)]
        lat0, lon0 = DISTRICTS[district]
        rated = float(rng.choice(CAPACITIES, p=CAP_WEIGHTS))

        target_util = _target_utilization(rng)
        unregistered = float(rng.uniform(0.0, 0.15))  # connections EEU has no record of
        # Neighbourhood habits differ from the textbook profile. This makes the
        # simulation DIFFERENT from the estimator's assumptions, so testing the
        # estimator on it is not just testing the model against itself.
        habit = float(rng.lognormal(0.0, 0.12))
        # The busiest hour of a month is higher than the expected busiest hour
        # because of random fluctuation; compensate so targets stay realistic.
        PEAK_NOISE_ALLOWANCE = 1.18
        customers, exp_cat = _build_customers(
            rng, rated * target_util / ((1 + unregistered) * habit * PEAK_NOISE_ALLOWANCE)
        )
        n = len(customers)

        base_w = sum(exp_cat.values())
        base_e = sum(exp_cat[c] * WEEKEND[c] for c in CATEGORIES)
        base = np.where(weekend, base_e[hod], base_w[hod]) / POWER_FACTOR
        day_factor = np.repeat(rng.normal(1.0, 0.03, DAYS), 24)
        noise = rng.lognormal(0.0, 0.05 + 0.2 / math.sqrt(n), n_hours)
        true = base * (1 + unregistered) * habit * day_factor * noise

        truth_rows.append((tid, float(np.percentile(true, PEAK_PERCENTILE))))
        tr_rows.append((
            tid, district, rated, int(rng.integers(2005, 2026)),
            float(lat0 + rng.normal(0, 0.006)), float(lon0 + rng.normal(0, 0.006)),
            1 if i in metered else 0,
        ))

        if i not in missing:
            for cat, kwh in customers:
                cust_counter += 1
                cust_rows.append((f"C-{cust_counter:06d}", tid, cat, kwh))

        if i in metered:
            meas = true * (1 + rng.normal(0, 0.015, n_hours))
            spikes = rng.random(n_hours) < 0.003
            meas = np.where(spikes, meas * 1.6, meas)
            keep = rng.random(n_hours) > 0.02  # ~2 % of readings missing
            for t, v, k in zip(stamps, meas, keep):
                if k:
                    read_rows.append((tid, t.strftime("%Y-%m-%d %H:%M"), round(float(v), 2), "SIMULATED"))

    conn.executemany("INSERT INTO transformers VALUES (?,?,?,?,?,?,?)", tr_rows)
    conn.executemany("INSERT INTO customers VALUES (?,?,?,?)", cust_rows)
    conn.executemany("INSERT INTO meter_readings VALUES (?,?,?,?)", read_rows)
    conn.executemany("INSERT INTO synthetic_truth VALUES (?,?)", truth_rows)
    conn.commit()
    conn.close()

    return {
        "db_path": str(path),
        "transformers": len(tr_rows),
        "metered": len(metered),
        "without_customer_records": len(missing),
        "customers": len(cust_rows),
        "readings": len(read_rows),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate the SIMULATED network database.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--metered", type=int, default=15)
    args = parser.parse_args()
    info = generate(seed=args.seed, n_metered=args.metered)
    print("Simulated dataset created (NOT real EEU data):")
    for key, value in info.items():
        print(f"  {key}: {value}")
