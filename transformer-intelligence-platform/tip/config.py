"""Settings engineers can tune.

IMPORTANT: every number in this file is a PROTOTYPE PLACEHOLDER.
None of them are EEU-approved operating limits. They must be agreed with
EEU engineers during the immersion and replaced with real values.
"""
from __future__ import annotations

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "tip.db"
STATIC_DIR = BASE_DIR / "static"

# ---------------------------------------------------------------- risk bands
# (upper bound in % of rated kVA, exclusive, status name)
RISK_BANDS = [
    (60.0, "NORMAL"),
    (80.0, "MODERATE"),
    (90.0, "HIGH"),
    (100.0, "CRITICAL"),
]
OVERLOAD_STATUS = "OVERLOAD"  # 100 % or more

# A new connection should keep the transformer under this loading.
PLANNING_LIMIT_PCT = 80.0
# For ESTIMATED loads we also look at the upper end of the uncertainty band.
REVIEW_HIGH_END_PCT = 90.0

# ------------------------------------------------------- estimation settings
POWER_FACTOR = 0.90          # kW -> kVA conversion
HOURS_PER_MONTH = 730.0      # to turn monthly kWh into an average kW

# How much higher a customer group's busiest hour is than its average hour.
# Placeholder values, calibrated against metered transformers at run time.
PEAK_TO_AVG = {
    "RESIDENTIAL": 2.0,
    "COMMERCIAL": 1.6,
    "WORKSHOP": 1.8,
}
CATEGORIES = list(PEAK_TO_AVG.keys())

MIN_METERED_FOR_CALIBRATION = 5   # need at least this many metered pairs
DEFAULT_ESTIMATE_BAND = 0.35      # +/-35 % when we cannot calibrate
MIN_BAND = 0.10
MAX_BAND = 0.50

# Peak load = this percentile of the hourly readings (robust to spikes).
PEAK_PERCENTILE = 99.0
MIN_READINGS_FOR_HIGH_CONFIDENCE = 24 * 7
