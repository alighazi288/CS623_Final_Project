"""Command-line version of the demo (the web front end is app.py).

    python main.py show              print the three tables
    python main.py reset             restore the assignment's initial data
    python main.py run 3             run transaction 3 (from the initial data)
    python main.py run 3 --keep      run it on the current data instead
    python main.py all               run transactions 1-6, each from the initial data
    python main.py demo isolation    run an ACID demo (atomicity, consistency,
                                     isolation, durability)
"""

import argparse
import sys

import psycopg2

import db
from demos import DEMOS, run_assignment_transaction
from transactions import TRANSACTIONS



def print_tables(tables, before=None):
    for name, table in tables.items():
        old = {tuple(r) for r in before[name]["rows"]} if before else None
        rows = [tuple(r) for r in table["rows"]]
        removed = sorted(old - set(rows)) if old is not None else []
        cells = [table["columns"]] + rows + removed
        widths = [max(len(str(row[i])) for row in cells) for i in range(len(table["columns"]))]

        def line(values, mark=" "):
            return f"  {mark} " + "  ".join(str(v).ljust(w) for v, w in zip(values, widths))

        print(f"\n  {name.upper()}")
        print(line(table["columns"]))
        for row in rows:
            print(line(row, "+" if old is not None and row not in old else " "))
        for row in removed:
            print(line(row, "-"))


def print_result(result):
    print("\n" + "=" * 78)
    print(result["title"])
    print("=" * 78)
    for e in result["events"]:
        who = f"[{e['session']}] " if e["session"] else ""
        if e["kind"] == "step":
            print(f"\n* {e['text']}")
        elif e["kind"] == "check":
            print(f"  {'PASS' if e['ok'] else 'FAIL'}  {e['text']}")
        elif e["kind"] == "sql":
            if e["rowcount"] is None:
                outcome = "failed"
            elif e.get("result") is not None:
                outcome = f"-> {e['result']}"
            else:
                outcome = f"{e['rowcount']} row(s)"
            print(f"  {who}    {e['text']}   ({outcome})")
        elif e["kind"] == "note":
            print(f"  {who}    -> {e['text']}")
        else:  # begin / commit / rollback: the text already starts with the keyword
            print(f"  {who}{e['text']}")
    print(f"\nResult: {result['summary']}")
    print("\nTables after (+ added, - removed):")
    print_tables(result["after"], before=result["before"])


def main():
    parser = argparse.ArgumentParser(description="CS 623 Product/Depot/Stock ACID transactions")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show", help="print the tables")
    sub.add_parser("reset", help="restore the initial data")
    run_p = sub.add_parser("run", help="run one assignment transaction")
    run_p.add_argument("which", choices=list(TRANSACTIONS))
    run_p.add_argument("--keep", action="store_true", help="run on the current data, no reset")
    sub.add_parser("all", help="run transactions 1-6")
    demo_p = sub.add_parser("demo", help="run an ACID demo")
    demo_p.add_argument("which", choices=list(DEMOS))
    args = parser.parse_args()

    try:
        db.ensure_database()
    except psycopg2.OperationalError as exc:
        sys.exit(f"Could not connect to PostgreSQL: {exc}")

    if args.command in ("show", "reset"):
        conn = db.get_connection()
        try:
            if args.command == "reset":
                db.reset_database(conn)
                print("Tables reset to the initial data.")
            print_tables(db.fetch_tables(conn))
        finally:
            conn.close()
    elif args.command == "run":
        print_result(run_assignment_transaction(args.which, reset_first=not args.keep))
    elif args.command == "all":
        for key in TRANSACTIONS:
            print_result(run_assignment_transaction(key))
    elif args.command == "demo":
        print_result(DEMOS[args.which]())


if __name__ == "__main__":
    main()
