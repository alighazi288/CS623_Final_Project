-- Atomicity in plain SQL: the second INSERT violates the foreign key
-- (product p999 does not exist), so the whole transaction is rolled back
-- and depot d200 from the first INSERT is not kept either.
BEGIN ISOLATION LEVEL SERIALIZABLE;
INSERT INTO depot (depid, addr, volume) VALUES ('d200', 'Boston', 100);
INSERT INTO stock (prodid, depid, quantity) VALUES ('p999', 'd200', 10);
COMMIT;  -- psql reports ROLLBACK here

SELECT count(*) AS d200_rows FROM depot WHERE depid = 'd200';  -- 0
