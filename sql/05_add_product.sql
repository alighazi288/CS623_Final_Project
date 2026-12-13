-- Transaction 5: add (p100, cd, 5) in Product and (p100, d2, 50) in Stock.
-- If either INSERT fails, psql turns the COMMIT into a ROLLBACK: neither row is kept.
BEGIN ISOLATION LEVEL SERIALIZABLE;
INSERT INTO product (prodid, pname, price) VALUES ('p100', 'cd', 5);
INSERT INTO stock (prodid, depid, quantity) VALUES ('p100', 'd2', 50);
COMMIT;
