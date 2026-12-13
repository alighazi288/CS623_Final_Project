"""Connection handling and the transaction engine.

Every transaction in this project goes through `run_transaction()`. That one
function is where the ACID guarantees are enforced:

  Atomicity   Autocommit is OFF. All statements in a transaction are committed
              together by one COMMIT, or undone together by ROLLBACK on any
              error: database error, failed business check, or a crash in our
              own code.

  Consistency The schema enforces PRIMARY KEY, FOREIGN KEY, NOT NULL and CHECK
              constraints. The foreign keys are *reactive* (ON DELETE CASCADE /
              ON UPDATE CASCADE), so Stock always follows Product and Depot.
              On top of that, each transaction checks its own preconditions
              (for example "p1 must exist") and aborts if one fails.

  Isolation   Every session runs at SERIALIZABLE, PostgreSQL's strictest level:
              the result is the same as if transactions ran one at a time.
              When PostgreSQL detects a conflict with a concurrent transaction
              it raises a serialization failure; we roll back and retry the
              whole transaction from the start on a fresh snapshot.

  Durability  We only report success after COMMIT returns. PostgreSQL returns
              from COMMIT only once the change is flushed to the write-ahead
              log (WAL) on disk (fsync=on, synchronous_commit=on), so it
              survives a crash or a server restart.
"""

import os
import time
from pathlib import Path

import psycopg2
from psycopg2 import errors, extensions

DB_NAME = os.environ.get("DB_NAME", "cs623_project")
SCHEMA_FILE = Path(__file__).with_name("schema.sql")

# Errors that mean "a concurrent transaction got in the way, try again".
RETRYABLE_ERRORS = (errors.SerializationFailure, errors.DeadlockDetected)
MAX_ATTEMPTS = 3


class TransactionAborted(Exception):
    """A transaction's own precondition failed; it was rolled back."""


# --------------------------------------------------------------------------
# Connections
# --------------------------------------------------------------------------

def _connect(dbname):
    # Host, port, user and password come from the standard libpq environment
    # variables (PGHOST, PGPORT, PGUSER, PGPASSWORD) when they are set.
    return psycopg2.connect(dbname=dbname)


def ensure_database():
    """Create the project database (and its tables) if they do not exist yet."""
    conn = _connect("postgres")
    conn.autocommit = True  # CREATE DATABASE cannot run inside a transaction
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,))
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{DB_NAME}"')
    finally:
        conn.close()

    conn = get_connection()
    try:
        if not tables_exist(conn):
            reset_database(conn)
    finally:
        conn.close()


def get_connection():
    """A new session: SERIALIZABLE isolation, autocommit off."""
    conn = _connect(DB_NAME)
    conn.set_session(
        isolation_level=extensions.ISOLATION_LEVEL_SERIALIZABLE,
        autocommit=False,
    )
    return conn


def reset_database(conn):
    """Drop and recreate the tables with the assignment's initial data."""
    with conn.cursor() as cur:
        cur.execute(SCHEMA_FILE.read_text())
    conn.commit()


def tables_exist(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('stock') IS NOT NULL")
        exists = cur.fetchone()[0]
    conn.commit()
    return exists


TABLE_QUERIES = {
    "product": "SELECT prodid, pname, price FROM product ORDER BY prodid",
    "depot": "SELECT depid, addr, volume FROM depot ORDER BY depid",
    "stock": "SELECT prodid, depid, quantity FROM stock ORDER BY prodid, depid",
}


def fetch_tables(conn):
    """Read all three tables in one (read-only) transaction.

    Returns {table: {"columns": [...], "rows": [[...], ...]}} with every value
    as a string, ready for display or JSON.
    """
    data = {}
    with conn.cursor() as cur:
        for name, sql in TABLE_QUERIES.items():
            cur.execute(sql)
            data[name] = {
                "columns": [d[0] for d in cur.description],
                "rows": [[_fmt(v) for v in row] for row in cur.fetchall()],
            }
    conn.commit()
    return data


def _fmt(value):
    # Show 2.50 as 2.5 and 250.00 as 250, like the assignment's tables.
    if hasattr(value, "normalize"):
        value = value.normalize()
        return format(value, "f")
    return str(value)


# --------------------------------------------------------------------------
# The transaction engine
# --------------------------------------------------------------------------

class NullLog:
    """Logger that records nothing (used by the tests)."""

    def begin(self, txid, isolation, attempt): pass
    def sql(self, statement, rowcount, result=None): pass
    def note(self, message): pass
    def commit(self): pass
    def rollback(self, exc, will_retry): pass


class Tx:
    """The handle a transaction body uses to talk to the database.

    It wraps a cursor so every statement is logged, and adds `require()` for
    precondition checks that abort the whole transaction.
    """

    def __init__(self, cursor, log):
        self._cur = cursor
        self._log = log

    def execute(self, sql, params=None):
        """Run a statement and return the number of rows it affected."""
        self._run(sql, params)
        self._log.sql(self._cur.query.decode(), self._cur.rowcount)
        return self._cur.rowcount

    def scalar(self, sql, params=None):
        """Run a query that returns a single value."""
        self._run(sql, params)
        value = self._cur.fetchone()[0]
        self._log.sql(self._cur.query.decode(), self._cur.rowcount, result=value)
        return value

    def _run(self, sql, params):
        try:
            self._cur.execute(sql, params)
        except Exception:
            # Log the statement that failed (rowcount None) before re-raising.
            self._log.sql(self._cur.mogrify(sql, params).decode(), None)
            raise

    def require(self, condition, message):
        """Abort (and roll back) the transaction unless `condition` holds."""
        if not condition:
            raise TransactionAborted(message)

    def note(self, message):
        self._log.note(message)


def run_transaction(conn, body, log=None, max_attempts=MAX_ATTEMPTS):
    """Run `body(tx)` as one ACID transaction on `conn`.

    COMMIT if the body finishes; ROLLBACK if anything raises. Serialization
    failures and deadlocks are retried up to `max_attempts` times. Each retry
    starts again from the beginning with a fresh snapshot. Returns whatever
    `body` returns.
    """
    log = log or NullLog()
    for attempt in range(1, max_attempts + 1):
        cur = conn.cursor()
        try:
            # psycopg2 sends BEGIN implicitly before the first statement.
            cur.execute(
                "SELECT txid_current(), current_setting('transaction_isolation')"
            )
            txid, isolation = cur.fetchone()
            log.begin(txid, isolation, attempt)

            result = body(Tx(cur, log))

            conn.commit()
            log.commit()
            return result
        except RETRYABLE_ERRORS as exc:
            conn.rollback()
            will_retry = attempt < max_attempts
            log.rollback(exc, will_retry)
            if not will_retry:
                raise
            time.sleep(0.05 * 2 ** attempt)  # brief backoff before retrying
        except BaseException as exc:
            conn.rollback()
            log.rollback(exc, False)
            raise
        finally:
            cur.close()
