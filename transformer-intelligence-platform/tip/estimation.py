"""Estimate the peak load of a transformer from its customers' consumption.

Idea, in plain words:
  1. Each customer's monthly kWh gives an AVERAGE kW.
  2. A customer's busiest hour is higher than average (PEAK_TO_AVG).
  3. Customers do not all peak at the same moment, so a bigger group's peak is
     smaller per customer (diversity). We model this with 1 + 1/sqrt(n).
  4. Divide by the power factor to go from kW to kVA.
  5. Compare with the ~15 transformers that DO have meters to correct bias
     (calibration) and to learn how wrong we typically are (the +/- band).

All constants are placeholders (see config.py).
"""
from __future__ import annotations

import math
import statistics
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .config import (
    DEFAULT_ESTIMATE_BAND,
    HOURS_PER_MONTH,
    MAX_BAND,
    MIN_BAND,
    MIN_METERED_FOR_CALIBRATION,
    PEAK_TO_AVG,
    POWER_FACTOR,
)

Customer = Tuple[str, float]  # (category, monthly_kwh)


def raw_peak_kva(customers: Sequence[Customer], power_factor: float = POWER_FACTOR) -> Optional[float]:
    """Uncalibrated peak estimate in kVA. None if there are no customers."""
    n = len(customers)
    if n == 0:
        return None
    diversity = 1.0 + 1.0 / math.sqrt(n)
    kw = 0.0
    for category, monthly_kwh in customers:
        ratio = PEAK_TO_AVG.get(category, PEAK_TO_AVG["RESIDENTIAL"])
        kw += (monthly_kwh / HOURS_PER_MONTH) * ratio
    return kw * diversity / power_factor


def percentile(values: Sequence[float], q: float) -> float:
    """Percentile with linear interpolation (same idea as numpy.percentile)."""
    if not values:
        raise ValueError("percentile of empty list")
    data = sorted(values)
    if len(data) == 1:
        return float(data[0])
    pos = (len(data) - 1) * q / 100.0
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(data[lo])
    return float(data[lo] + (data[hi] - data[lo]) * (pos - lo))


def calibration(pairs: Iterable[Tuple[float, float]]) -> Dict[str, object]:
    """pairs = (measured_peak_kva, raw_estimate_kva) for metered transformers.

    Returns the correction factor and the typical relative error (band).
    """
    clean = [(m, r) for m, r in pairs if m > 0 and r and r > 0]
    if len(clean) < MIN_METERED_FOR_CALIBRATION:
        return {
            "factor": 1.0,
            "band": DEFAULT_ESTIMATE_BAND,
            "n_pairs": len(clean),
            "calibrated": False,
        }
    factor = statistics.median(m / r for m, r in clean)
    errors = [abs(factor * r - m) / m for m, r in clean]
    band = min(MAX_BAND, max(MIN_BAND, percentile(errors, 80)))
    return {"factor": factor, "band": band, "n_pairs": len(clean), "calibrated": True}
