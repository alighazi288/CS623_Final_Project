"""Web front end for the CS 623 project.

    .venv/bin/python app.py          then open http://localhost:8623

A small Flask JSON API over the same transaction engine the CLI and the tests
use. The page itself lives in static/.
"""

import inspect
import os
import threading

import psycopg2
from flask import Flask, jsonify, request

import db
from demos import DEMOS, run_assignment_transaction
from transactions import TRANSACTIONS

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0

# One run at a time: every run resets and rewrites the same tables, so two
# overlapping clicks must not interleave.
run_lock = threading.Lock()

DEMO_INFO = {
    "atomicity": ("A", "Atomicity", "A crash and a constraint error halfway through: everything is undone."),
    "consistency": ("C", "Consistency", "Keys, CHECKs and cascades refuse every invalid state."),
    "isolation": ("I", "Isolation", "Two live sessions: no dirty reads, and a real conflict resolved."),
    "durability": ("D", "Durability", "COMMIT hits the write-ahead log and outlives the session."),
}


def _call_signature(body):
    args = ", ".join(f"{k}={v!r}" for k, v in body.keywords.items())
    return f"{body.func.__name__}(tx, {args})"


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/meta")
def meta():
    conn = db.get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW server_version")
            version = cur.fetchone()[0].split()[0]
            cur.execute("SHOW transaction_isolation")
            isolation = cur.fetchone()[0]
        conn.commit()
    finally:
        conn.close()

    return jsonify({
        "database": db.DB_NAME,
        "server_version": version,
        "isolation": isolation,
        "transactions": [
            {
                "key": key,
                "title": spec["title"],
                "description": spec["description"],
                "call": _call_signature(spec["body"]),
                "source": inspect.getsource(spec["body"].func),
            }
            for key, spec in TRANSACTIONS.items()
        ],
        "demos": [
            {
                "key": key,
                "letter": DEMO_INFO[key][0],
                "title": DEMO_INFO[key][1],
                "description": DEMO_INFO[key][2],
                "source": inspect.getsource(fn),
            }
            for key, fn in DEMOS.items()
        ],
        "engine_source": inspect.getsource(db.run_transaction),
        "schema_sql": db.SCHEMA_FILE.read_text(),
    })


@app.get("/api/tables")
def tables():
    conn = db.get_connection()
    try:
        return jsonify(db.fetch_tables(conn))
    finally:
        conn.close()


@app.post("/api/reset")
def reset():
    with run_lock:
        conn = db.get_connection()
        try:
            db.reset_database(conn)
            return jsonify(db.fetch_tables(conn))
        finally:
            conn.close()


@app.post("/api/transactions/<key>")
def run_transaction(key):
    if key not in TRANSACTIONS:
        return jsonify({"error": f"unknown transaction {key}"}), 404
    reset_first = bool((request.get_json(silent=True) or {}).get("reset_first", True))
    with run_lock:
        return jsonify(run_assignment_transaction(key, reset_first=reset_first))


@app.post("/api/demos/<name>")
def run_demo(name):
    if name not in DEMOS:
        return jsonify({"error": f"unknown demo {name}"}), 404
    with run_lock:
        return jsonify(DEMOS[name]())


@app.errorhandler(psycopg2.OperationalError)
def database_down(exc):
    return jsonify({"error": f"Cannot reach PostgreSQL: {str(exc).strip()}"}), 503


if __name__ == "__main__":
    db.ensure_database()
    port = int(os.environ.get("PORT", 8623))
    print(f"\n  CS 623 ACID demo running at  http://localhost:{port}\n")
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
