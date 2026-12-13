"""The six transactions from the assignment.

Each function is a transaction *body*: it receives a `Tx` handle and is run by
`db.run_transaction()`, which wraps it in BEGIN ... COMMIT / ROLLBACK.

Deletes and renames only touch the parent table (Product or Depot). The
reactive foreign keys (ON DELETE CASCADE / ON UPDATE CASCADE) carry the change
into Stock inside the same transaction. Each body then checks that the
cascade really did its job before the transaction is allowed to commit.
"""

from functools import partial


# --- 1 & 2: deletes ---------------------------------------------------------

def delete_product(tx, prodid):
    """Delete a product from Product and (by cascade) from Stock."""
    in_stock = tx.scalar("SELECT count(*) FROM stock WHERE prodid = %s", (prodid,))

    deleted = tx.execute("DELETE FROM product WHERE prodid = %s", (prodid,))
    tx.require(deleted == 1, f"product {prodid} does not exist")

    left = tx.scalar("SELECT count(*) FROM stock WHERE prodid = %s", (prodid,))
    tx.require(left == 0, f"cascade failed: {left} stock rows still reference {prodid}")
    tx.note(f"ON DELETE CASCADE removed {in_stock} row(s) of {prodid} from Stock")


def delete_depot(tx, depid):
    """Delete a depot from Depot and (by cascade) from Stock."""
    in_stock = tx.scalar("SELECT count(*) FROM stock WHERE depid = %s", (depid,))

    deleted = tx.execute("DELETE FROM depot WHERE depid = %s", (depid,))
    tx.require(deleted == 1, f"depot {depid} does not exist")

    left = tx.scalar("SELECT count(*) FROM stock WHERE depid = %s", (depid,))
    tx.require(left == 0, f"cascade failed: {left} stock rows still reference {depid}")
    tx.note(f"ON DELETE CASCADE removed {in_stock} row(s) of {depid} from Stock")


# --- 3 & 4: renames ---------------------------------------------------------

def rename_product(tx, old, new):
    """Change a product's id in Product and (by cascade) in Stock."""
    in_stock = tx.scalar("SELECT count(*) FROM stock WHERE prodid = %s", (old,))

    updated = tx.execute("UPDATE product SET prodid = %s WHERE prodid = %s", (new, old))
    tx.require(updated == 1, f"product {old} does not exist")

    moved = tx.scalar("SELECT count(*) FROM stock WHERE prodid = %s", (new,))
    tx.require(moved == in_stock, f"cascade failed: expected {in_stock} rows for {new}, found {moved}")
    tx.note(f"ON UPDATE CASCADE renamed {in_stock} Stock row(s) from {old} to {new}")


def rename_depot(tx, old, new):
    """Change a depot's id in Depot and (by cascade) in Stock."""
    in_stock = tx.scalar("SELECT count(*) FROM stock WHERE depid = %s", (old,))

    updated = tx.execute("UPDATE depot SET depid = %s WHERE depid = %s", (new, old))
    tx.require(updated == 1, f"depot {old} does not exist")

    moved = tx.scalar("SELECT count(*) FROM stock WHERE depid = %s", (new,))
    tx.require(moved == in_stock, f"cascade failed: expected {in_stock} rows for {new}, found {moved}")
    tx.note(f"ON UPDATE CASCADE renamed {in_stock} Stock row(s) from {old} to {new}")


# --- 5 & 6: inserts ---------------------------------------------------------

def add_product_with_stock(tx, prodid, pname, price, depid, quantity):
    """Insert a product and its first stock row, both or neither."""
    # Parent row first, otherwise the Stock insert breaks the foreign key.
    tx.execute(
        "INSERT INTO product (prodid, pname, price) VALUES (%s, %s, %s)",
        (prodid, pname, price),
    )
    tx.execute(
        "INSERT INTO stock (prodid, depid, quantity) VALUES (%s, %s, %s)",
        (prodid, depid, quantity),
    )


def add_depot_with_stock(tx, depid, addr, volume, prodid, quantity):
    """Insert a depot and its first stock row, both or neither."""
    tx.execute(
        "INSERT INTO depot (depid, addr, volume) VALUES (%s, %s, %s)",
        (depid, addr, volume),
    )
    tx.execute(
        "INSERT INTO stock (prodid, depid, quantity) VALUES (%s, %s, %s)",
        (prodid, depid, quantity),
    )


# --- The assignment's list --------------------------------------------------

TRANSACTIONS = {
    "1": {
        "title": "Delete product p1",
        "description": "The product p1 is deleted from Product and Stock.",
        "body": partial(delete_product, prodid="p1"),
    },
    "2": {
        "title": "Delete depot d1",
        "description": "The depot d1 is deleted from Depot and Stock.",
        "body": partial(delete_depot, depid="d1"),
    },
    "3": {
        "title": "Rename p1 to pp1",
        "description": "The product p1 changes its name to pp1 in Product and Stock.",
        "body": partial(rename_product, old="p1", new="pp1"),
    },
    "4": {
        "title": "Rename d1 to dd1",
        "description": "The depot d1 changes its name to dd1 in Depot and Stock.",
        "body": partial(rename_depot, old="d1", new="dd1"),
    },
    "5": {
        "title": "Add product p100",
        "description": "Add (p100, cd, 5) in Product and (p100, d2, 50) in Stock.",
        "body": partial(add_product_with_stock, prodid="p100", pname="cd", price=5,
                        depid="d2", quantity=50),
    },
    "6": {
        "title": "Add depot d100",
        "description": "Add (d100, Chicago, 100) in Depot and (p1, d100, 100) in Stock.",
        "body": partial(add_depot_with_stock, depid="d100", addr="Chicago", volume=100,
                        prodid="p1", quantity=100),
    },
}
