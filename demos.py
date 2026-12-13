"""Runs the assignment's transactions, plus one live demo per ACID property.

Every function returns a dict the front end can render:
    {"title", "status", "summary", "events", "before", "after"}
"""

import psycopg2

from db import (
    TransactionAborted,
    Tx,
    fetch_tables,
    get_connection,
    reset_database,
    run_transaction,
)
from eventlog import EventLog
from transactions import (
    TRANSACTIONS,
    add_depot_with_stock,
    add_product_with_stock,
    delete_depot,
    delete_product,
    rename_depot,
    rename_product,
)

# Errors that end a transaction with a rollback (as opposed to a bug).
EXPECTED_FAILURES = (psycopg2.Error, TransactionAborted)


class SimulatedCrash(RuntimeError):
    """Raised on purpose to show that a half-finished transaction is undone."""


def _result(title, status, summary, log, before, after):
    return {
        "title": title,
        "status": status,
        "summary": summary,
        "events": log.events,
        "before": before,
        "after": after,
    }


def _try(conn, body, slog):
    """Run a transaction; return True if it committed, False if rolled back."""
    try:
        run_transaction(conn, body, slog)
        return True
    except EXPECTED_FAILURES:
        return False


def _count(conn, sql, params=None):
    """A one-off read in its own short transaction."""
    with conn.cursor() as cur:
        cur.execute(sql, params)
        value = cur.fetchone()[0]
    conn.commit()
    return value


def _open_tx(conn, slog):
    """Start a transaction by hand and leave it open (for the isolation demo)."""
    cur = conn.cursor()
    cur.execute("SELECT txid_current(), current_setting('transaction_isolation')")
    txid, isolation = cur.fetchone()
    slog.begin(txid, isolation, 1)
    return Tx(cur, slog)


# --------------------------------------------------------------------------
# The six assignment transactions
# --------------------------------------------------------------------------

def run_assignment_transaction(key, reset_first=True):
    spec = TRANSACTIONS[key]
    log = EventLog()
    conn = get_connection()
    try:
        if reset_first:
            reset_database(conn)
        before = fetch_tables(conn)
        log.step(spec["description"])
        committed = _try(conn, spec["body"], log.session("A"))
        after = fetch_tables(conn)
    finally:
        conn.close()

    if committed:
        summary = "Committed. Every change was applied together."
    else:
        summary = "Rolled back. No change was applied."
    return _result(f"Transaction {key}: {spec['title']}",
                   "committed" if committed else "rolled back",
                   summary, log, before, after)


# --------------------------------------------------------------------------
# A: Atomicity
# --------------------------------------------------------------------------

def demo_atomicity():
    log = EventLog()
    conn = get_connection()
    check = get_connection()  # a second session, used only to look from outside
    try:
        reset_database(conn)
        before = fetch_tables(conn)

        # Case 1: the program crashes between the two INSERTs of transaction 5.
        log.step("Transaction 5, but the program crashes between its two INSERTs")

        def crashes_halfway(tx):
            tx.execute("INSERT INTO product (prodid, pname, price) VALUES (%s, %s, %s)",
                       ("p100", "cd", 5))
            seen = tx.scalar("SELECT count(*) FROM product WHERE prodid = 'p100'")
            tx.note(f"Inside the transaction, p100 exists ({seen} row). Now simulating a crash...")
            raise SimulatedCrash("the application crashed before the Stock INSERT")

        try:
            run_transaction(conn, crashes_halfway, log.session("A"))
        except SimulatedCrash:
            pass
        n = _count(check, "SELECT count(*) FROM product WHERE prodid = 'p100'")
        log.check(f"From another session: product p100 rows = {n} (expected 0)", n == 0)

        # Case 2: the database itself rejects the second statement of transaction 6.
        log.step("Transaction 6, but the Stock row points to a product that does not exist (p999)")
        _try(conn, lambda tx: add_depot_with_stock(tx, "d100", "Chicago", 100, "p999", 100),
             log.session("A"))
        n = _count(check, "SELECT count(*) FROM depot WHERE depid = 'd100'")
        log.check(f"From another session: depot d100 rows = {n} (expected 0, the first INSERT was undone too)",
                  n == 0)

        after = fetch_tables(conn)
    finally:
        conn.close()
        check.close()

    return _result("Atomicity: all or nothing", "demo",
                   "Both transactions failed halfway. In both cases the statements that had "
                   "already succeeded were undone, so the tables are unchanged.",
                   log, before, after)


# --------------------------------------------------------------------------
# C: Consistency
# --------------------------------------------------------------------------

def demo_consistency():
    log = EventLog()
    conn = get_connection()
    try:
        reset_database(conn)
        before = fetch_tables(conn)
        s = log.session("A")

        attempts = [
            ("FOREIGN KEY: a Stock row for a product that does not exist",
             lambda tx: tx.execute("INSERT INTO stock VALUES ('p999', 'd1', 10)")),
            ("PRIMARY KEY: a second product with id p2",
             lambda tx: tx.execute("INSERT INTO product VALUES ('p2', 'radio', 30)")),
            ("CHECK: a product with a negative price",
             lambda tx: tx.execute("INSERT INTO product VALUES ('p50', 'radio', -30)")),
            ("Precondition: transaction 1 on a product that does not exist (p999)",
             lambda tx: delete_product(tx, "p999")),
        ]
        rejected = 0
        for label, body in attempts:
            log.step(label)
            if not _try(conn, body, s):
                rejected += 1
        log.check(f"{rejected} of {len(attempts)} invalid transactions were rejected", rejected == len(attempts))

        log.step("Reactive constraints keep Stock consistent: run transactions 1 and 4, then look for orphan rows")
        _try(conn, lambda tx: delete_product(tx, "p1"), s)
        _try(conn, lambda tx: rename_depot(tx, "d1", "dd1"), s)
        orphans = _count(conn, """
            SELECT count(*) FROM stock s
            WHERE NOT EXISTS (SELECT 1 FROM product p WHERE p.prodid = s.prodid)
               OR NOT EXISTS (SELECT 1 FROM depot d WHERE d.depid = s.depid)""")
        log.check(f"Stock rows pointing to a missing product or depot: {orphans} (expected 0)", orphans == 0)

        after = fetch_tables(conn)
    finally:
        conn.close()

    return _result("Consistency: only valid states", "demo",
                   "Every invalid change was refused and rolled back. After a delete and a rename, "
                   "the cascading foreign keys left no orphan rows in Stock.",
                   log, before, after)


# --------------------------------------------------------------------------
# I: Isolation (two real sessions at the same time)
# --------------------------------------------------------------------------

def demo_isolation():
    log = EventLog()
    a = get_connection()
    b = get_connection()
    try:
        reset_database(a)
        before = fetch_tables(a)
        sa, sb = log.session("A"), log.session("B")

        # Part 1: no dirty reads.
        log.step("Session A starts transaction 3 (rename p1 to pp1) and does NOT commit yet")
        tx_a = _open_tx(a, sa)
        rename_product(tx_a, "p1", "pp1")

        log.step("Meanwhile, session B reads Stock")
        tx_b = _open_tx(b, sb)
        seen_p1 = tx_b.scalar("SELECT count(*) FROM stock WHERE prodid = 'p1'")
        seen_pp1 = tx_b.scalar("SELECT count(*) FROM stock WHERE prodid = 'pp1'")
        b.commit()
        sb.commit()
        log.check(f"B sees {seen_p1} rows for p1 and {seen_pp1} for pp1: A's uncommitted change is invisible",
                  seen_p1 == 3 and seen_pp1 == 0)

        log.step("Session A commits")
        a.commit()
        sa.commit()
        seen_pp1 = _count(b, "SELECT count(*) FROM stock WHERE prodid = 'pp1'")
        log.check(f"A new transaction in B now sees {seen_pp1} rows for pp1", seen_pp1 == 3)

        # Part 2: a real conflict between concurrent transactions.
        reset_database(a)
        log.step("Reset. Now session B starts transaction 2 (delete d1) and takes its snapshot")
        attempts = {"n": 0}

        def b_deletes_d1(tx):
            attempts["n"] += 1
            if attempts["n"] == 1:
                tx.scalar("SELECT count(*) FROM depot")  # B's snapshot is now fixed
                log.step("Before B continues, session A runs transaction 4 (rename d1 to dd1) and commits")
                run_transaction(a, lambda t: rename_depot(t, "d1", "dd1"), sa)
                log.step("B continues and tries to delete d1, a row A changed after B's snapshot")
            delete_depot(tx, "d1")

        try:
            run_transaction(b, b_deletes_d1, sb)
        except EXPECTED_FAILURES:
            pass
        dd1 = _count(a, "SELECT count(*) FROM stock WHERE depid = 'dd1'")
        log.check("PostgreSQL detected the conflict and rolled B back. B retried on a fresh snapshot, "
                  "saw that d1 no longer exists, and aborted cleanly", attempts["n"] == 2)
        log.check(f"A's committed rename survived: dd1 still has {dd1} Stock rows", dd1 == 3)

        after = fetch_tables(a)
    finally:
        a.close()
        b.close()

    return _result("Isolation: concurrent sessions", "demo",
                   "B never saw A's uncommitted work. When the two sessions really conflicted, "
                   "SERIALIZABLE isolation stopped B from acting on stale data, and the retry "
                   "kept the database correct.",
                   log, before, after)


# --------------------------------------------------------------------------
# D: Durability
# --------------------------------------------------------------------------

def demo_durability():
    log = EventLog()
    conn = get_connection()
    try:
        reset_database(conn)
        before = fetch_tables(conn)

        log.step("PostgreSQL settings that make COMMIT durable")
        with conn.cursor() as cur:
            for setting in ("fsync", "synchronous_commit", "wal_level"):
                cur.execute(f"SHOW {setting}")
                value = cur.fetchone()[0]
                ok = value != "off"
                log.check(f"{setting} = {value}", ok)
        conn.commit()

        lsn_before = _count(conn, "SELECT pg_current_wal_lsn()::text")
        log.step(f"Write-ahead log position before: {lsn_before}")
        log.step("Session A runs transaction 5 (add p100) and commits")
        run_transaction(conn, TRANSACTIONS["5"]["body"], log.session("A"))
        lsn_after = _count(conn, "SELECT pg_current_wal_lsn()::text")
        written = _count(conn, "SELECT pg_wal_lsn_diff(%s, %s)::bigint", (lsn_after, lsn_before))
        log.check(f"WAL position after COMMIT: {lsn_after} ({written} bytes written to the log on disk)",
                  written > 0)
    finally:
        log.step("Session A disconnects completely")
        conn.close()

    log.step("A brand-new session C connects and looks for p100")
    fresh = get_connection()
    try:
        n = _count(fresh, "SELECT count(*) FROM stock WHERE prodid = 'p100'")
        log.check(f"Session C finds {n} Stock row for p100: the committed data outlived its session", n == 1)
        after = fetch_tables(fresh)
    finally:
        fresh.close()

    return _result("Durability: committed means saved", "demo",
                   "COMMIT returned only after the change was written to the write-ahead log. "
                   "To push it further, quit Postgres.app, start it again and press Refresh: "
                   "p100 will still be there.",
                   log, before, after)


DEMOS = {
    "atomicity": demo_atomicity,
    "consistency": demo_consistency,
    "isolation": demo_isolation,
    "durability": demo_durability,
}
