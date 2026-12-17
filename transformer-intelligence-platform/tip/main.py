"""FastAPI backend + dashboard server.

Run:  uvicorn tip.main:app --reload
Docs: http://127.0.0.1:8000/docs   Dashboard: http://127.0.0.1:8000/
"""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from typing import Literal

from . import db
from .analysis import AnalysisResult, analyze_all, validate_against_truth
from .config import DB_PATH, PLANNING_LIMIT_PCT, RISK_BANDS, STATIC_DIR
from .connection import check_connection
from .generate_data import generate

app = FastAPI(title="Transformer Intelligence Platform (prototype)", version="0.1.0")

_state = {"db_path": DB_PATH, "result": None}

DATA_NOTICE = "SIMULATED DATA. Not EEU operational records. All thresholds are prototype placeholders."


def configure(db_path: Path) -> None:
    """Point the app at another database (used by tests) and reset the cache."""
    _state["db_path"] = Path(db_path)
    _state["result"] = None


def _result() -> AnalysisResult:
    if _state["result"] is None:
        path = Path(_state["db_path"])
        if not path.exists():
            generate(db_path=path)
        conn = db.connect(path)
        try:
            _state["result"] = analyze_all(conn)
        finally:
            conn.close()
    return _state["result"]


@app.get("/api/summary")
def summary():
    res = _result()
    rows = res.rows
    src = Counter(r["source"] for r in rows)
    status = Counter(r["status"] for r in rows)
    utils = [r["utilization_pct"] for r in rows if r["utilization_pct"] is not None]
    return {
        "data_notice": DATA_NOTICE,
        "total": len(rows),
        "by_source": dict(src),
        "by_status": dict(status),
        "possible_overloads_in_estimates": sum(1 for r in rows if r["possible_overload"]),
        "average_utilization_pct": sum(utils) / len(utils) if utils else None,
        "calibration": res.calibration,
        "risk_bands": [{"below_pct": b, "status": s} for b, s in RISK_BANDS],
        "planning_limit_pct": PLANNING_LIMIT_PCT,
    }


@app.get("/api/transformers")
def list_transformers(
    district: Optional[str] = None,
    source: Optional[str] = Query(None, pattern="^(MEASURED|ESTIMATED|UNKNOWN)$"),
    status: Optional[str] = None,
):
    rows = _result().rows
    if district:
        rows = [r for r in rows if r["district"] == district]
    if source:
        rows = [r for r in rows if r["source"] == source]
    if status:
        rows = [r for r in rows if r["status"] == status]
    # most loaded first; unknown at the end
    return sorted(rows, key=lambda r: (r["utilization_pct"] is None, -(r["utilization_pct"] or 0)))


@app.get("/api/transformers/{transformer_id}")
def transformer_detail(transformer_id: str):
    res = _result()
    row = res.by_id.get(transformer_id)
    if row is None:
        raise HTTPException(404, "Unknown transformer")
    detail = dict(row)

    cats = Counter(c for c, _ in res.customers.get(transformer_id, []))
    detail["customers_by_category"] = dict(cats)

    conn = db.connect(Path(_state["db_path"]))
    try:
        rd = conn.execute(
            "SELECT reading_ts, load_kva FROM meter_readings WHERE transformer_id=? ORDER BY reading_ts",
            (transformer_id,),
        ).fetchall()
    finally:
        conn.close()
    if rd:
        by_hour = defaultdict(list)
        for r in rd:
            by_hour[int(r["reading_ts"][11:13])].append(r["load_kva"])
        detail["profile_24h"] = [sum(by_hour[h]) / len(by_hour[h]) if by_hour[h] else None for h in range(24)]
        detail["series_7d"] = [{"t": r["reading_ts"], "kva": r["load_kva"]} for r in rd[-168:]]
    else:
        detail["profile_24h"] = None
        detail["series_7d"] = None
    return detail


class ConnectionRequest(BaseModel):
    transformer_id: str
    category: Literal["RESIDENTIAL", "COMMERCIAL", "WORKSHOP"] = "RESIDENTIAL"
    monthly_kwh: float = Field(200, gt=0, le=100000)
    count: int = Field(1, ge=1, le=1000)


@app.post("/api/connection-check")
def connection_check(req: ConnectionRequest):
    try:
        return check_connection(_result(), req.transformer_id, req.category, req.monthly_kwh, req.count)
    except KeyError:
        raise HTTPException(404, "Unknown transformer")


@app.get("/api/meter-next")
def meter_next(limit: int = Query(10, ge=1, le=100)):
    """Unmetered transformers whose estimate is highest: measure these first."""
    rows = [r for r in _result().rows if r["source"] == "ESTIMATED"]
    rows.sort(key=lambda r: -r["high_utilization_pct"])
    return rows[:limit]


@app.get("/api/validation")
def validation():
    conn = db.connect(Path(_state["db_path"]))
    try:
        return validate_against_truth(conn, _result())
    finally:
        conn.close()


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)
