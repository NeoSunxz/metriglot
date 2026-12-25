-- One year of made-up sales for a small international retailer. Always produces the same rows.
-- The 'metriglot_cn' login may only see stores in China.
CREATE SCHEMA shop;
CREATE TABLE shop.stores (
  id int PRIMARY KEY, name text NOT NULL, country text NOT NULL, currency char(3) NOT NULL
);
CREATE TABLE shop.products (
  id int PRIMARY KEY, name text NOT NULL, category text NOT NULL, price_cny int NOT NULL
);
CREATE TABLE shop.orders (
  id int PRIMARY KEY,
  store_id int NOT NULL REFERENCES shop.stores,
  product_id int NOT NULL REFERENCES shop.products,
  ordered_at timestamptz NOT NULL,
  status text NOT NULL,
  quantity int NOT NULL,
  amount numeric(12, 2) NOT NULL,
  currency char(3) NOT NULL
);
CREATE TABLE shop.refunds (
  id int PRIMARY KEY,
  store_id int NOT NULL REFERENCES shop.stores,
  product_id int NOT NULL REFERENCES shop.products,
  refunded_on date NOT NULL,
  amount numeric(12, 2) NOT NULL,
  currency char(3) NOT NULL
);
CREATE TABLE shop.visits (
  id int PRIMARY KEY,
  store_id int NOT NULL REFERENCES shop.stores,
  visited_on date NOT NULL,
  visitors int NOT NULL
);

INSERT INTO shop.stores VALUES
  (1, '上海静安店', 'CN', 'CNY'), (2, '北京朝阳店', 'CN', 'CNY'), (3, '深圳南山店', 'CN', 'CNY'),
  (4, '天猫旗舰店', 'CN', 'CNY'), (5, 'Berlin Mitte', 'DE', 'EUR'), (6, 'München', 'DE', 'EUR'),
  (7, 'Paris Marais', 'FR', 'EUR'), (8, '渋谷店', 'JP', 'JPY');
INSERT INTO shop.products VALUES
  (1, 'Trail Jacket', 'Clothing', 899), (2, 'Merino Sweater', 'Clothing', 599),
  (3, 'Cotton T-shirt', 'Clothing', 129), (4, 'Running Shoes', 'Shoes', 699),
  (5, 'Hiking Boots', 'Shoes', 1099), (6, 'Canvas Sneakers', 'Shoes', 329),
  (7, 'Day Backpack', 'Bags', 459), (8, 'Travel Duffel', 'Bags', 799),
  (9, 'Water Bottle', 'Accessories', 149), (10, 'Wool Socks', 'Accessories', 79);

-- A repeatable stand-in for random(): a number from 0 to 1 for each row and purpose.
CREATE FUNCTION shop.pick(n int, purpose text) RETURNS float8 LANGUAGE sql IMMUTABLE AS
$$ SELECT ('x' || substr(md5(n || purpose), 1, 8))::bit(32)::bigint / 4294967296.0 $$;

-- Sales grow through the year and peak in November. The online shop (4) sells around the clock.
INSERT INTO shop.orders
SELECT row_number() OVER (ORDER BY at, n), store_id, product_id, at,
  CASE WHEN shop.pick(n, 'status') < 0.07 THEN 'cancelled' ELSE 'paid' END,
  quantity, round((price_cny * quantity * rate)::numeric, digits), s.currency
FROM (
  SELECT n,
    1 + floor(8 * shop.pick(n, 'store') ^ 1.25)::int AS store_id,
    1 + floor(10 * shop.pick(n, 'product'))::int AS product_id,
    1 + floor(2.4 * shop.pick(n, 'quantity') ^ 2)::int AS quantity,
    CASE WHEN n % 7 = 0 THEN date '2026-11-01' + floor(30 * shop.pick(n, 'day'))::int
         ELSE date '2026-01-01' + floor(354 * shop.pick(n, 'day') ^ 0.85)::int END AS day
  FROM generate_series(1, 6000) n
) o
JOIN shop.stores s ON s.id = o.store_id
JOIN shop.products p ON p.id = o.product_id
JOIN (VALUES ('CNY', 1, 2), ('EUR', 0.128, 2), ('JPY', 21.5, 0)) r(currency, rate, digits)
  ON r.currency = s.currency
CROSS JOIN LATERAL (
  SELECT (day + make_interval(secs => CASE WHEN o.store_id = 4
      THEN 86399 * shop.pick(n, 'time') ELSE 36000 + 39600 * shop.pick(n, 'time') END))
    AT TIME ZONE CASE s.country WHEN 'CN' THEN 'Asia/Shanghai' WHEN 'JP' THEN 'Asia/Tokyo'
      ELSE 'Europe/Berlin' END AS at
) t;

-- About 5% of paid orders are refunded. A bad batch of Hiking Boots in Germany makes
-- refunds jump in October and November.
INSERT INTO shop.refunds
SELECT row_number() OVER (ORDER BY day, id), store_id, product_id, day, amount, currency
FROM (
  SELECT o.*, (ordered_at AT TIME ZONE 'Asia/Shanghai')::date
    + 2 + floor(12 * shop.pick(o.id, 'delay'))::int AS day
  FROM shop.orders o
  WHERE status = 'paid' AND shop.pick(o.id, 'refund') < CASE
    WHEN product_id = 5 AND store_id IN (5, 6)
      AND ordered_at >= '2026-10-01' AND ordered_at < '2026-12-01' THEN 0.55 ELSE 0.05 END
) r
WHERE day <= '2026-12-20';

INSERT INTO shop.visits
SELECT row_number() OVER (ORDER BY day, id), id, day::date,
  (25 + 45 * shop.pick((extract(doy FROM day) * 10 + id)::int, 'visits')
    * CASE WHEN extract(isodow FROM day) > 5 THEN 1.6 ELSE 1 END
    * CASE WHEN extract(month FROM day) = 11 THEN 1.5 ELSE 1 END)::int
FROM shop.stores, generate_series(timestamp '2026-01-01', '2026-12-20', '1 day') day;

DROP FUNCTION shop.pick;

CREATE ROLE metriglot_cn LOGIN;
CREATE ROLE metriglot_all LOGIN;
GRANT USAGE ON SCHEMA shop TO metriglot_cn, metriglot_all;
GRANT SELECT ON ALL TABLES IN SCHEMA shop TO metriglot_cn, metriglot_all;

ALTER TABLE shop.orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE shop.refunds ENABLE ROW LEVEL SECURITY;
ALTER TABLE shop.visits ENABLE ROW LEVEL SECURITY;
CREATE POLICY all_rows ON shop.orders FOR SELECT TO metriglot_all USING (true);
CREATE POLICY all_rows ON shop.refunds FOR SELECT TO metriglot_all USING (true);
CREATE POLICY all_rows ON shop.visits FOR SELECT TO metriglot_all USING (true);
CREATE POLICY cn_only ON shop.orders FOR SELECT TO metriglot_cn
  USING (store_id IN (SELECT id FROM shop.stores WHERE country = 'CN'));
CREATE POLICY cn_only ON shop.refunds FOR SELECT TO metriglot_cn
  USING (store_id IN (SELECT id FROM shop.stores WHERE country = 'CN'));
CREATE POLICY cn_only ON shop.visits FOR SELECT TO metriglot_cn
  USING (store_id IN (SELECT id FROM shop.stores WHERE country = 'CN'));
