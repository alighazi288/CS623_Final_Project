# CS 623 Final Project: ACID Transactions on Product / Depot / Stock

The six transactions from the assignment, written in Python on PostgreSQL. Each one
is a real ACID transaction. A web front end shows every transaction running live,
with four demos that each prove one ACID property.

## Quick start

Requires Python 3.10+ and a running PostgreSQL server.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py              # open http://localhost:8623
```

The `cs623_project` database and its tables are created automatically on first run.
Connection settings come from the standard `PGHOST`, `PGPORT`, `PGUSER` and
`PGPASSWORD` variables. Set `DB_NAME` to use a different database.

### Presenter mode

Press **P** (or the *Presenter mode* button) to step through each run with **Space**.
Each run executes for real first. Presenter mode then replays its recorded log one step at
a time, and the tables switch from *Before* to *After* on the last step. Press **?** for all
keyboard shortcuts (`1`–`6` run transactions, `A` `C` `I` `D` run the demos).

## Schema and reactive constraints

```
Product(prodid PK, pname, price)        Depot(depid PK, addr, volume)
            ▲                                      ▲
            │ ON DELETE CASCADE                    │ ON DELETE CASCADE
            │ ON UPDATE CASCADE                    │ ON UPDATE CASCADE
            └──────── Stock(prodid FK, depid FK, quantity)
                      PK = (prodid, depid)
```

The foreign keys in Stock are **reactive**: deleting or renaming a product or depot
touches only its own table, and PostgreSQL makes the same change in Stock within the same
transaction. See [schema.sql](schema.sql).

## The six transactions

| # | Transaction | What the code does |
|---|-------------|--------------------|
| 1 | p1 is deleted from Product and Stock | `DELETE FROM product`, then the cascade removes its 3 Stock rows |
| 2 | d1 is deleted from Depot and Stock | `DELETE FROM depot`, then the cascade removes its 3 Stock rows |
| 3 | p1 is renamed pp1 in Product and Stock | `UPDATE product SET prodid`, then the cascade rewrites Stock |
| 4 | d1 is renamed dd1 in Depot and Stock | `UPDATE depot SET depid`, then the cascade rewrites Stock |
| 5 | Add (p100, cd, 5) and (p100, d2, 50) | two INSERTs, parent row first, both or neither |
| 6 | Add (d100, Chicago, 100) and (p1, d100, 100) | two INSERTs, parent row first, both or neither |

Each transaction also checks its own work before it is allowed to commit. If the target row
doesn't exist, it aborts instead of silently changing nothing. After a cascade, it confirms
Stock was updated. Code: [transactions.py](transactions.py). Plain SQL versions you can run
in psql: [sql/](sql).

## How ACID is enforced

All transactions run through one function, `run_transaction()` in [db.py](db.py):

| Property | Mechanism | Proven by |
|----------|-----------|-----------|
| **Atomicity** | Autocommit off. One `COMMIT` for all statements, `ROLLBACK` on *any* exception (database error, failed check or application crash). | Atomicity demo: a crash between two INSERTs, and an FK error on the second INSERT. Both leave zero trace. |
| **Consistency** | PK, FK, `NOT NULL` and `CHECK` constraints, cascading FKs, and a precondition check in each transaction. | Consistency demo: 4 invalid transactions rejected. No orphan Stock rows after deletes and renames. |
| **Isolation** | Every session runs at `SERIALIZABLE`. Serialization failures and deadlocks are rolled back and **retried automatically** on a fresh snapshot (up to 3 attempts with backoff). | Isolation demo: two live sessions. B can't see A's uncommitted rename. When B tries to delete a depot A has just renamed, PostgreSQL rejects it, B retries and aborts cleanly. |
| **Durability** | Success is reported only after `COMMIT` returns. With `fsync=on` and `synchronous_commit=on`, COMMIT returns only once the change is in the write-ahead log on disk. | Durability demo: shows the settings and the WAL growing at COMMIT. A brand-new session finds the data after the first one disconnects. |

## Project layout

```
app.py              Flask web server + JSON API (the front end)
static/             the page: index.html, app.css, app.js (no build step)
db.py               connections + run_transaction(): the ACID engine
transactions.py     the six assignment transactions
demos.py            runs transactions and the four ACID demos, recording every event
eventlog.py         records BEGIN / SQL / COMMIT / ROLLBACK events for display
main.py             command-line version of everything in the front end
schema.sql          tables, constraints and the initial data
sql/                each transaction as a plain BEGIN ... COMMIT script for psql
tests/              pytest suite (uses a separate cs623_project_test database)
```

## Other ways to run it

```bash
.venv/bin/python main.py run 3            # one transaction in the terminal
.venv/bin/python main.py demo isolation   # one ACID demo in the terminal
.venv/bin/python main.py all              # all six transactions
.venv/bin/python -m pytest                # the test suite (26 tests)
psql -d cs623_project -f sql/05_add_product.sql
```

Each transaction starts from the initial data by default, because some of them conflict
(transaction 6 needs p1, which transaction 1 deletes). In the web page, untick
"Start each from the initial data" to chain them. On the command line, use `--keep`.
