"""SQLite storage. Kept simple so the prototype runs with no installation.

When EEU's real data arrives, only the loading code (generate_data.py ->
an importer) changes. The rest of the platform reads these same tables.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS transformers (
    transformer_id TEXT PRIMARY KEY,
    district       TEXT NOT NULL,
    rated_kva      REAL NOT NULL,
    installed_year INTEGER,
    lat            REAL,
    lon            REAL,
    is_metered     INTEGER NOT NULL DEFAULT 0
);

-- customer-to-transformer records (what EEU says it can provide)
CREATE TABLE IF NOT EXISTS customers (
    customer_id    TEXT PRIMARY KEY,
    transformer_id TEXT NOT NULL REFERENCES transformers(transformer_id),
    category       TEXT NOT NULL,
    monthly_kwh    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_customers_tr ON customers(transformer_id);

-- hourly transformer-meter readings (only ~15 % of transformers here;
-- in the real network it is ~1,000 of 71,610)
CREATE TABLE IF NOT EXISTS meter_readings (
    transformer_id TEXT NOT NULL REFERENCES transformers(transformer_id),
    reading_ts     TEXT NOT NULL,
    load_kva       REAL NOT NULL,
    quality_flag   TEXT NOT NULL DEFAULT 'SIMULATED',
    PRIMARY KEY (transformer_id, reading_ts)
);

-- SIMULATION ONLY: the "true" peak, used to test how good the estimator is.
-- Real EEU data has no such table. Delete it when real data is loaded.
CREATE TABLE IF NOT EXISTS synthetic_truth (
    transformer_id TEXT PRIMARY KEY,
    true_peak_kva  REAL NOT NULL
);
"""


def connect(path: Optional[Path] = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path or DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()
