import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tip import db  # noqa: E402
from tip.analysis import analyze_all  # noqa: E402
from tip.generate_data import generate  # noqa: E402


@pytest.fixture(scope="session")
def sim_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("sim") / "test.db"
    generate(db_path=path, seed=42)
    return path


@pytest.fixture(scope="session")
def analysis(sim_db):
    conn = db.connect(sim_db)
    try:
        return analyze_all(conn)
    finally:
        conn.close()
