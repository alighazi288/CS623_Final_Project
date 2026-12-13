"""The ACID guarantees: failures leave no trace, conflicts are caught."""

import pytest
from psycopg2 import errors

import db
from db import TransactionAborted, run_transaction
from demos import DEMOS
from transactions import (
    TRANSACTIONS,
    add_depot_with_stock,
    add_product_with_stock,
    delete_depot,
    rename_depot,
)

INITIAL_COUNTS = (3, 3, 8)


def counts(query):
    return tuple(query(f"SELECT count(*) FROM {t}")[0][0] for t in ("product", "depot", "stock"))


# --- Atomicity ----------------------------------------------------------------

def test_crash_between_statements_undoes_the_first(conn, query):
    def crashes(tx):
        add_product_with_stock(tx, "p100", "cd", 5, "d2", 50)
        raise RuntimeError("simulated crash after both inserts, before COMMIT")

    with pytest.raises(RuntimeError):
        run_transaction(conn, crashes)
    assert counts(query) == INITIAL_COUNTS


def test_failing_second_insert_undoes_the_first(conn, query):
    with pytest.raises(errors.ForeignKeyViolation):
        run_transaction(conn, lambda tx: add_depot_with_stock(tx, "d100", "Chicago", 100, "p999", 100))
    assert query("SELECT count(*) FROM depot WHERE depid = 'd100'") == [(0,)]


# --- Consistency --------------------------------------------------------------

@pytest.mark.parametrize("sql, error", [
    ("INSERT INTO stock VALUES ('p999', 'd1', 10)", errors.ForeignKeyViolation),
    ("INSERT INTO stock VALUES ('p1', 'd999', 10)", errors.ForeignKeyViolation),
    ("INSERT INTO product VALUES ('p2', 'radio', 30)", errors.UniqueViolation),
    ("INSERT INTO stock VALUES ('p1', 'd1', 5)", errors.UniqueViolation),
    ("INSERT INTO product VALUES ('p50', 'radio', -1)", errors.CheckViolation),
    ("INSERT INTO depot VALUES ('d50', 'Albany', -1)", errors.CheckViolation),
    ("INSERT INTO product VALUES ('p50', NULL, 1)", errors.NotNullViolation),
])
def test_invalid_changes_are_rejected(conn, query, sql, error):
    with pytest.raises(error):
        run_transaction(conn, lambda tx: tx.execute(sql))
    assert counts(query) == INITIAL_COUNTS


def test_missing_target_aborts_instead_of_silently_doing_nothing(conn, query):
    with pytest.raises(TransactionAborted):
        run_transaction(conn, lambda tx: delete_depot(tx, "d999"))
    assert counts(query) == INITIAL_COUNTS


def test_cascades_leave_no_orphans(conn, query):
    for key in ("1", "4"):
        run_transaction(conn, TRANSACTIONS[key]["body"])
    orphans = query("""
        SELECT count(*) FROM stock s
        WHERE NOT EXISTS (SELECT 1 FROM product p WHERE p.prodid = s.prodid)
           OR NOT EXISTS (SELECT 1 FROM depot d WHERE d.depid = s.depid)""")
    assert orphans == [(0,)]


# --- Isolation ----------------------------------------------------------------

def test_uncommitted_changes_are_invisible_to_other_sessions(conn, query):
    other = db.get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE product SET prodid = 'pp1' WHERE prodid = 'p1'")  # not committed
        with other.cursor() as cur:
            cur.execute("SELECT count(*) FROM stock WHERE prodid = 'pp1'")
            assert cur.fetchone()[0] == 0
        other.commit()
        conn.commit()
        with other.cursor() as cur:
            cur.execute("SELECT count(*) FROM stock WHERE prodid = 'pp1'")
            assert cur.fetchone()[0] == 3
        other.commit()
    finally:
        other.close()


def test_concurrent_conflict_is_detected_and_retried(conn, query):
    other = db.get_connection()
    attempts = []
    try:
        def body(tx):
            attempts.append(1)
            if len(attempts) == 1:
                tx.scalar("SELECT count(*) FROM depot")  # take the snapshot
                run_transaction(other, lambda t: rename_depot(t, "d1", "dd1"))
            delete_depot(tx, "d1")

        # First attempt hits a serialization failure; the retry sees d1 is gone.
        with pytest.raises(TransactionAborted):
            run_transaction(conn, body)
        assert len(attempts) == 2
        assert query("SELECT count(*) FROM stock WHERE depid = 'dd1'") == [(3,)]
    finally:
        other.close()


def test_gives_up_after_max_attempts(conn):
    calls = []

    def always_conflicts(tx):
        calls.append(1)
        raise errors.SerializationFailure("simulated")

    with pytest.raises(errors.SerializationFailure):
        run_transaction(conn, always_conflicts, max_attempts=3)
    assert len(calls) == 3


# --- Durability ---------------------------------------------------------------

def test_committed_data_survives_the_session(conn):
    run_transaction(conn, TRANSACTIONS["5"]["body"])
    conn.close()
    fresh = db.get_connection()
    try:
        with fresh.cursor() as cur:
            cur.execute("SELECT count(*) FROM stock WHERE prodid = 'p100'")
            assert cur.fetchone()[0] == 1
    finally:
        fresh.close()


# --- The live demos all pass their own checks ------------------------------------

@pytest.mark.parametrize("name", list(DEMOS))
def test_demo_checks_all_pass(name):
    result = DEMOS[name]()
    checks = [e for e in result["events"] if e["kind"] == "check"]
    assert checks, "every demo should verify something"
    assert all(e["ok"] for e in checks), [e["text"] for e in checks if not e["ok"]]
