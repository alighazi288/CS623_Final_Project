-- CS 623 Final Project: Product / Depot / Stock schema
--
-- Reactive constraints: the foreign keys in Stock use ON DELETE CASCADE and
-- ON UPDATE CASCADE. Deleting or renaming a product/depot in its parent table
-- is therefore propagated to Stock automatically by PostgreSQL. The
-- transactions never have to touch Stock by hand for deletes and renames.

DROP TABLE IF EXISTS stock;
DROP TABLE IF EXISTS product;
DROP TABLE IF EXISTS depot;

CREATE TABLE product (
    prodid  VARCHAR(10)    PRIMARY KEY,
    pname   VARCHAR(50)    NOT NULL,
    price   NUMERIC(10, 2) NOT NULL CHECK (price >= 0)
);

CREATE TABLE depot (
    depid   VARCHAR(10)    PRIMARY KEY,
    addr    VARCHAR(50)    NOT NULL,
    volume  INTEGER        NOT NULL CHECK (volume >= 0)
);

CREATE TABLE stock (
    prodid   VARCHAR(10) NOT NULL,
    depid    VARCHAR(10) NOT NULL,
    quantity INTEGER     NOT NULL,
    PRIMARY KEY (prodid, depid),
    CONSTRAINT fk_stock_product FOREIGN KEY (prodid)
        REFERENCES product (prodid)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT fk_stock_depot FOREIGN KEY (depid)
        REFERENCES depot (depid)
        ON DELETE CASCADE
        ON UPDATE CASCADE
);

-- Initial instance (from the assignment)
INSERT INTO product (prodid, pname, price) VALUES
    ('p1', 'tape', 2.5),
    ('p2', 'tv',   250),
    ('p3', 'vcr',  80);

INSERT INTO depot (depid, addr, volume) VALUES
    ('d1', 'New York', 9000),
    ('d2', 'Syracuse', 6000),
    ('d4', 'New York', 2000);

INSERT INTO stock (prodid, depid, quantity) VALUES
    ('p1', 'd1', 1000),
    ('p1', 'd2', -100),
    ('p1', 'd4', 1200),
    ('p3', 'd1', 3000),
    ('p3', 'd4', 2000),
    ('p2', 'd4', 1500),
    ('p2', 'd1', -400),
    ('p2', 'd2', 2000);
