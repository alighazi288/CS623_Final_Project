"""Each assignment transaction produces exactly the expected database state."""

from db import run_transaction
from transactions import TRANSACTIONS

INITIAL_STOCK = {
    ("p1", "d1", 1000), ("p1", "d2", -100), ("p1", "d4", 1200),
    ("p3", "d1", 3000), ("p3", "d4", 2000),
    ("p2", "d4", 1500), ("p2", "d1", -400), ("p2", "d2", 2000),
}


def run(conn, key):
    run_transaction(conn, TRANSACTIONS[key]["body"])


def stock(query):
    return set(query("SELECT prodid, depid, quantity FROM stock"))


def ids(query, table, column):
    return {r[0] for r in query(f"SELECT {column} FROM {table}")}


def test_initial_state(query):
    assert ids(query, "product", "prodid") == {"p1", "p2", "p3"}
    assert ids(query, "depot", "depid") == {"d1", "d2", "d4"}
    assert stock(query) == INITIAL_STOCK


def test_1_delete_product_p1(conn, query):
    run(conn, "1")
    assert ids(query, "product", "prodid") == {"p2", "p3"}
    assert stock(query) == {r for r in INITIAL_STOCK if r[0] != "p1"}


def test_2_delete_depot_d1(conn, query):
    run(conn, "2")
    assert ids(query, "depot", "depid") == {"d2", "d4"}
    assert stock(query) == {r for r in INITIAL_STOCK if r[1] != "d1"}


def test_3_rename_product_p1_to_pp1(conn, query):
    run(conn, "3")
    assert ids(query, "product", "prodid") == {"pp1", "p2", "p3"}
    assert query("SELECT pname, price::float FROM product WHERE prodid = 'pp1'") == [("tape", 2.5)]
    expected = {("pp1" if p == "p1" else p, d, q) for p, d, q in INITIAL_STOCK}
    assert stock(query) == expected


def test_4_rename_depot_d1_to_dd1(conn, query):
    run(conn, "4")
    assert ids(query, "depot", "depid") == {"dd1", "d2", "d4"}
    expected = {(p, "dd1" if d == "d1" else d, q) for p, d, q in INITIAL_STOCK}
    assert stock(query) == expected


def test_5_add_product_p100(conn, query):
    run(conn, "5")
    assert query("SELECT prodid, pname, price::float FROM product WHERE prodid = 'p100'") == [("p100", "cd", 5.0)]
    assert stock(query) == INITIAL_STOCK | {("p100", "d2", 50)}


def test_6_add_depot_d100(conn, query):
    run(conn, "6")
    assert query("SELECT depid, addr, volume FROM depot WHERE depid = 'd100'") == [("d100", "Chicago", 100)]
    assert stock(query) == INITIAL_STOCK | {("p1", "d100", 100)}
