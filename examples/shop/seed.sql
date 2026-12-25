-- Demo data. The 'metriglot_cn' login may only see stores in China.
-- On a hosted database, add PASSWORD '...' to both CREATE ROLE lines before running this.
CREATE SCHEMA shop;
CREATE TABLE shop.stores (id int PRIMARY KEY, name text NOT NULL, country text NOT NULL);
CREATE TABLE shop.orders (
  id int PRIMARY KEY,
  store_id int NOT NULL REFERENCES shop.stores,
  ordered_at timestamptz NOT NULL,
  status text NOT NULL,
  amount numeric(12, 2) NOT NULL,
  currency char(3) NOT NULL
);
CREATE TABLE shop.refunds (
  id int PRIMARY KEY,
  store_id int NOT NULL REFERENCES shop.stores,
  refunded_on date NOT NULL,
  amount numeric(12, 2) NOT NULL,
  currency char(3) NOT NULL
);

INSERT INTO shop.stores VALUES (1, '上海店', 'CN'), (2, 'Berlin', 'DE'), (3, '北京店', 'CN');
INSERT INTO shop.orders VALUES
  (1, 1, '2026-01-10 10:00+08', 'paid',      100, 'CNY'),
  (2, 1, '2026-01-31 23:30+00', 'paid',      300, 'CNY'), -- already February in Shanghai
  (3, 1, '2026-02-05 09:00+08', 'cancelled', 999, 'CNY'),
  (4, 2, '2026-01-15 12:00+00', 'paid',       50, 'EUR'),
  (5, 2, '2026-02-20 12:00+00', 'paid',       70, 'EUR'),
  (6, 3, '2026-02-01 08:00+08', 'paid',      200, 'CNY');
INSERT INTO shop.refunds VALUES
  (1, 1, '2026-02-02', 300, 'CNY'),
  (2, 1, '2026-02-03',  50, 'CNY'),
  (3, 2, '2026-02-25',  70, 'EUR');

CREATE ROLE metriglot_cn LOGIN;
CREATE ROLE metriglot_all LOGIN;
GRANT USAGE ON SCHEMA shop TO metriglot_cn, metriglot_all;
GRANT SELECT ON ALL TABLES IN SCHEMA shop TO metriglot_cn, metriglot_all;

ALTER TABLE shop.orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE shop.refunds ENABLE ROW LEVEL SECURITY;
CREATE POLICY all_rows ON shop.orders FOR SELECT TO metriglot_all USING (true);
CREATE POLICY all_rows ON shop.refunds FOR SELECT TO metriglot_all USING (true);
CREATE POLICY cn_only ON shop.orders FOR SELECT TO metriglot_cn
  USING (store_id IN (SELECT id FROM shop.stores WHERE country = 'CN'));
CREATE POLICY cn_only ON shop.refunds FOR SELECT TO metriglot_cn
  USING (store_id IN (SELECT id FROM shop.stores WHERE country = 'CN'));
