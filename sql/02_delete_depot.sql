-- Transaction 2: the depot d1 is deleted from Depot and Stock.
-- ON DELETE CASCADE removes d1's Stock rows in the same transaction.
BEGIN ISOLATION LEVEL SERIALIZABLE;
DELETE FROM depot WHERE depid = 'd1';
COMMIT;
