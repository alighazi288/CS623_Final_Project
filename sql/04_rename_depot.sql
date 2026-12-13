-- Transaction 4: the depot d1 changes its name to dd1 in Depot and Stock.
-- ON UPDATE CASCADE rewrites d1 to dd1 in Stock in the same transaction.
BEGIN ISOLATION LEVEL SERIALIZABLE;
UPDATE depot SET depid = 'dd1' WHERE depid = 'd1';
COMMIT;
