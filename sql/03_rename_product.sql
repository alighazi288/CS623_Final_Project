-- Transaction 3: the product p1 changes its name to pp1 in Product and Stock.
-- ON UPDATE CASCADE rewrites p1 to pp1 in Stock in the same transaction.
BEGIN ISOLATION LEVEL SERIALIZABLE;
UPDATE product SET prodid = 'pp1' WHERE prodid = 'p1';
COMMIT;
