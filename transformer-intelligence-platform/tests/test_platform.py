import pytest
from fastapi.testclient import TestClient

from tip import main
from tip.analysis import validate_against_truth
from tip import db
from tip.connection import check_connection


def test_every_transformer_has_exactly_one_source(analysis):
    assert len(analysis.rows) == 100
    sources = {r["source"] for r in analysis.rows}
    assert sources == {"MEASURED", "ESTIMATED", "UNKNOWN"}
    assert sum(r["source"] == "MEASURED" for r in analysis.rows) == 15


def test_measured_rows_have_no_range_and_estimates_do(analysis):
    for r in analysis.rows:
        if r["source"] == "MEASURED":
            assert r["low_kva"] == r["high_kva"] == r["peak_kva"]
        elif r["source"] == "ESTIMATED":
            assert r["low_kva"] < r["peak_kva"] < r["high_kva"]
        else:
            assert r["peak_kva"] is None and r["status"] == "UNKNOWN"


def test_unknown_means_no_customer_records_and_no_meter(analysis):
    for r in analysis.rows:
        if r["source"] == "UNKNOWN":
            assert r["n_customers"] == 0 and not r["is_metered"]


def test_calibration_improves_the_estimate(sim_db, analysis):
    conn = db.connect(sim_db)
    try:
        v = validate_against_truth(conn, analysis)
    finally:
        conn.close()
    assert v["available"]
    assert v["mean_abs_pct_error"] < v["uncalibrated_mean_abs_pct_error"]
    assert v["mean_abs_pct_error"] < 25


def _first(analysis, source):
    return next(r for r in analysis.rows if r["source"] == source)


def test_connection_adds_load(analysis):
    row = _first(analysis, "ESTIMATED")
    out = check_connection(analysis, row["transformer_id"], "RESIDENTIAL", 200, 1)
    assert out["added_kva"] > 0
    assert out["new_peak_kva"] > row["peak_kva"]


def test_huge_request_is_not_recommended(analysis):
    row = _first(analysis, "MEASURED")
    out = check_connection(analysis, row["transformer_id"], "WORKSHOP", 5000, 100)
    assert out["verdict"] == "NOT_RECOMMENDED"


def test_unknown_transformer_needs_measurement(analysis):
    row = _first(analysis, "UNKNOWN")
    out = check_connection(analysis, row["transformer_id"], "RESIDENTIAL", 200, 1)
    assert out["verdict"] == "NEEDS_MEASUREMENT"


def test_lightly_loaded_transformer_accepts_a_small_connection(analysis):
    light = [r for r in analysis.rows if r["source"] != "UNKNOWN" and r["utilization_pct"] < 40 and r["high_utilization_pct"] < 50]
    assert light, "simulation should contain some lightly loaded transformers"
    out = check_connection(analysis, light[0]["transformer_id"], "RESIDENTIAL", 150, 1)
    assert out["verdict"] == "LIKELY_OK"


def test_connection_check_unknown_id_raises(analysis):
    with pytest.raises(KeyError):
        check_connection(analysis, "TR-999", "RESIDENTIAL", 200, 1)


@pytest.fixture()
def client(sim_db):
    main.configure(sim_db)
    return TestClient(main.app)


def test_api_summary_and_list(client):
    s = client.get("/api/summary").json()
    assert s["total"] == 100 and "SIMULATED" in s["data_notice"]
    rows = client.get("/api/transformers").json()
    assert len(rows) == 100
    known = [r["utilization_pct"] for r in rows if r["utilization_pct"] is not None]
    assert known == sorted(known, reverse=True)
    assert rows[-1]["source"] == "UNKNOWN"


def test_api_filter_and_detail(client):
    measured = client.get("/api/transformers", params={"source": "MEASURED"}).json()
    assert len(measured) == 15
    d = client.get(f"/api/transformers/{measured[0]['transformer_id']}").json()
    assert len(d["profile_24h"]) == 24 and len(d["series_7d"]) <= 168
    assert client.get("/api/transformers/NOPE").status_code == 404
    assert client.get("/api/transformers", params={"source": "BAD"}).status_code == 422


def test_api_connection_check_and_validation(client):
    tid = client.get("/api/transformers").json()[10]["transformer_id"]
    r = client.post("/api/connection-check", json={"transformer_id": tid, "category": "RESIDENTIAL", "monthly_kwh": 200, "count": 2})
    assert r.status_code == 200 and r.json()["verdict"] in {"LIKELY_OK", "ENGINEERING_REVIEW", "NOT_RECOMMENDED", "NEEDS_MEASUREMENT"}
    bad = client.post("/api/connection-check", json={"transformer_id": tid, "monthly_kwh": -5})
    assert bad.status_code == 422
    assert client.post("/api/connection-check", json={"transformer_id": "NOPE"}).status_code == 404
    assert client.get("/api/validation").json()["available"] is True
    assert client.get("/api/meter-next").status_code == 200


def test_dashboard_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Transformer Intelligence Platform" in r.text
