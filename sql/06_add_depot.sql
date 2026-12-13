-- Transaction 6: add (d100, Chicago, 100) in Depot and (p1, d100, 100) in Stock.
-- If either INSERT fails, psql turns the COMMIT into a ROLLBACK: neither row is kept.
BEGIN ISOLATION LEVEL SERIALIZABLE;
INSERT INTO depot (depid, addr, volume) VALUES ('d100', 'Chicago', 100);
INSERT INTO stock (prodid, depid, quantity) VALUES ('p1', 'd100', 100);
COMMIT;
