CREATE ROLE replicator WITH REPLICATION LOGIN PASSWORD 'lab6-replica-password';
CREATE ROLE catalog_app LOGIN PASSWORD 'lab6-app-password';
CREATE ROLE catalog_monitor LOGIN PASSWORD 'lab6-monitor-password';
GRANT pg_monitor TO catalog_monitor;

CREATE TABLE products (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL,
    price numeric(10,2) NOT NULL CHECK (price >= 0),
    created_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO products (name, price) VALUES
    ('Монитор', 12990), ('SSD 1 ТБ', 6590), ('Клавиатура', 2490);

GRANT SELECT, INSERT ON products TO catalog_app;
GRANT USAGE, SELECT ON SEQUENCE products_id_seq TO catalog_app;
GRANT SELECT ON products TO catalog_monitor;
