-- Transaction 1: the product p1 is deleted from Product and Stock.
-- ON DELETE CASCADE removes p1's Stock rows in the same transaction.
BEGIN ISOLATION LEVEL SERIALIZABLE;
DELETE FROM product WHERE prodid = 'p1';
COMMIT;
