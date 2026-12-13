import os
import sys
from pathlib import Path

# Use a separate database so the tests never touch the demo data.
os.environ.setdefault("DB_NAME", "cs623_project_test")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

import db  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    db.ensure_database()


@pytest.fixture
def conn():
    """A fresh session on freshly reset data."""
    connection = db.get_connection()
    db.reset_database(connection)
    yield connection
    connection.close()


@pytest.fixture
def query(conn):
    """Run a read-only query in its own transaction and return all rows."""
    def run(sql, params=None):
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        conn.commit()
        return rows
    return run
