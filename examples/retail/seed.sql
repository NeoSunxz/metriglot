-- Two years and more of made-up business for an outdoor retailer with stores in China and abroad.
-- Every number depends only on its date, so the same day always gets the same rows, whenever it is
-- added. load.py runs this file once and then adds the days since the last start.
--
-- Things worth finding are hidden in the data. README.md lists them. Search for "Story" below.

CREATE SCHEMA retail;

-- --- business tables ---------------------------------------------------------------------------

CREATE TABLE retail.stores (
  id int PRIMARY KEY,
  name text NOT NULL,
  city text,                -- empty for online shops
  region text NOT NULL,
  country char(2) NOT NULL,
  channel text NOT NULL,
  currency char(3) NOT NULL,
  opened_on date NOT NULL
);
CREATE TABLE retail.products (
  id int PRIMARY KEY,
  name text NOT NULL,
  category text NOT NULL,
  made_for text NOT NULL,
  list_price_cny int NOT NULL,
  launched_on date NOT NULL
);
CREATE TABLE retail.promotions (
  id int PRIMARY KEY,
  name text NOT NULL
);
CREATE TABLE retail.customers (
  id int PRIMARY KEY,
  country char(2) NOT NULL,
  level text NOT NULL,
  age_group text NOT NULL,
  source text NOT NULL,
  joined_on date NOT NULL
);
-- One row for each product in an order. Amounts are in the currency of the store, and again in CNY.
CREATE TABLE retail.sales (
  id bigint PRIMARY KEY,
  order_id bigint NOT NULL,
  ordered_at timestamptz NOT NULL,
  store_id int NOT NULL REFERENCES retail.stores,
  product_id int NOT NULL REFERENCES retail.products,
  customer_id int REFERENCES retail.customers,       -- empty for buyers without membership
  promotion_id int REFERENCES retail.promotions,     -- empty without a promotion
  status text NOT NULL,
  quantity int NOT NULL,
  currency char(3) NOT NULL,
  amount numeric(12, 2) NOT NULL,
  amount_cny numeric(12, 2) NOT NULL,
  list_amount_cny numeric(12, 2) NOT NULL,
  cost_cny numeric(12, 2) NOT NULL
);
CREATE INDEX ON retail.sales (ordered_at);
CREATE TABLE retail.refunds (
  id bigint PRIMARY KEY REFERENCES retail.sales,
  refunded_on date NOT NULL,
  store_id int NOT NULL REFERENCES retail.stores,
  product_id int NOT NULL REFERENCES retail.products,
  customer_id int REFERENCES retail.customers,
  reason text NOT NULL,
  quantity int NOT NULL,
  amount_cny numeric(12, 2) NOT NULL
);
CREATE TABLE retail.visits (
  store_id int NOT NULL REFERENCES retail.stores,
  visited_on date NOT NULL,
  visitors int NOT NULL,
  PRIMARY KEY (store_id, visited_on)
);
CREATE TABLE retail.targets (
  store_id int NOT NULL REFERENCES retail.stores,
  target_on date NOT NULL,
  amount_cny numeric(12, 2) NOT NULL,
  PRIMARY KEY (store_id, target_on)
);
-- Every Monday each store checks whether each product is on the shelf.
CREATE TABLE retail.stock_checks (
  store_id int NOT NULL REFERENCES retail.stores,
  product_id int NOT NULL REFERENCES retail.products,
  checked_on date NOT NULL,
  in_stock boolean NOT NULL,
  PRIMARY KEY (store_id, product_id, checked_on)
);
CREATE TABLE retail.advertising (
  store_id int NOT NULL REFERENCES retail.stores,
  platform text NOT NULL,
  spent_on date NOT NULL,
  impressions int NOT NULL,
  clicks int NOT NULL,
  cost_cny numeric(12, 2) NOT NULL,
  PRIMARY KEY (store_id, platform, spent_on)
);

INSERT INTO retail.stores VALUES
  (1, '上海静安店', '上海', 'east', 'CN', 'store', 'CNY', '2019-04-20'),
  (2, '上海徐汇店', '上海', 'east', 'CN', 'store', 'CNY', '2020-09-12'),
  (3, '杭州湖滨店', '杭州', 'east', 'CN', 'store', 'CNY', '2021-05-01'),
  (4, '南京新街口店', '南京', 'east', 'CN', 'store', 'CNY', '2022-03-19'),
  (5, '北京朝阳店', '北京', 'north', 'CN', 'store', 'CNY', '2019-10-01'),
  (6, '天津和平店', '天津', 'north', 'CN', 'store', 'CNY', '2023-04-29'),
  (7, '深圳南山店', '深圳', 'south', 'CN', 'store', 'CNY', '2020-11-28'),
  (8, '广州天河店', '广州', 'south', 'CN', 'store', 'CNY', '2021-12-18'),
  (9, '成都春熙店', '成都', 'west', 'CN', 'store', 'CNY', '2021-09-25'),
  (10, '重庆解放碑店', '重庆', 'west', 'CN', 'store', 'CNY', '2023-09-23'),
  (11, '武汉光谷店', '武汉', 'central', 'CN', 'store', 'CNY', '2026-03-28'),
  (12, '天猫旗舰店', NULL, 'cn_online', 'CN', 'tmall', 'CNY', '2019-06-01'),
  (13, '抖音旗舰店', NULL, 'cn_online', 'CN', 'douyin', 'CNY', '2024-05-20'),
  (14, '官网商城', NULL, 'cn_online', 'CN', 'webshop', 'CNY', '2019-04-20'),
  (15, 'Berlin Mitte', 'Berlin', 'europe', 'DE', 'store', 'EUR', '2022-04-02'),
  (16, 'München Altstadt', 'München', 'europe', 'DE', 'store', 'EUR', '2023-05-13'),
  (17, 'Paris Marais', 'Paris', 'europe', 'FR', 'store', 'EUR', '2023-03-04'),
  (18, 'Onlineshop Deutschland', NULL, 'europe', 'DE', 'webshop', 'EUR', '2022-04-02'),
  (19, '渋谷店', '東京', 'japan', 'JP', 'store', 'JPY', '2022-10-08'),
  (20, '心斎橋店', '大阪', 'japan', 'JP', 'store', 'JPY', '2023-10-14');

INSERT INTO retail.promotions VALUES
  (1, 'New Year Sale'), (2, 'Spring Outing'), (3, '618'), (4, 'Summer Sale'),
  (5, 'National Day'), (6, 'Double 11'), (7, 'Black Friday'), (8, 'Member Day');

-- --- how the data is made. Not granted to anyone, so it never shows up in a model. ---------------

CREATE TABLE retail.sim_stores (
  id int PRIMARY KEY,
  orders float8 NOT NULL,      -- a day, at the start
  growth float8 NOT NULL,      -- a year
  conversion float8 NOT NULL,
  discount float8 NOT NULL     -- given at all times
);
INSERT INTO retail.sim_stores VALUES
  (1, 8.2, 0.08, 0.142, 0.02), (2, 6.6, 0.07, 0.131, 0.02), (3, 6.0, 0.10, 0.134, 0.02),
  (4, 5.0, 0.09, 0.122, 0.02), (5, 7.6, 0.09, 0.145, 0.02), (6, 3.8, 0.05, 0.113, 0.03),
  (7, 6.8, 0.09, 0.133, 0.02), (8, 5.8, 0.08, 0.125, 0.02), (9, 6.6, 0.14, 0.141, 0.02),
  (10, 4.4, 0.11, 0.119, 0.03), (11, 4.8, 0.14, 0.118, 0.04), (12, 26.0, 0.12, 0.036, 0.05),
  (13, 7.0, 1.50, 0.021, 0.16), (14, 6.2, 0.10, 0.031, 0.03), (15, 5.0, 0.08, 0.128, 0.01),
  (16, 4.2, 0.12, 0.121, 0.01), (17, 4.4, 0.07, 0.116, 0.01), (18, 6.4, 0.12, 0.029, 0.03),
  (19, 5.2, 0.16, 0.137, 0.01), (20, 4.0, 0.18, 0.126, 0.01);

CREATE TABLE retail.sim_products (
  id int PRIMARY KEY,
  cost_cny int NOT NULL,
  popularity int NOT NULL,
  season int NOT NULL          -- 0 all year, 1 winter, 2 summer, 3 spring and autumn
);
WITH made (id, name, category, made_for, price, cost, popularity, season, launched) AS (VALUES
  (1, 'Shell Jacket', 'jackets', 'unisex', 1499, 560, 8, 3, date '2022-09-01'),
  (2, 'Down Jacket', 'jackets', 'unisex', 1899, 740, 9, 1, '2022-10-15'),
  (3, 'Light Down Vest', 'jackets', 'unisex', 799, 290, 5, 3, '2025-08-15'),
  (4, 'Fleece Jacket', 'jackets', 'unisex', 599, 200, 8, 1, '2021-09-10'),
  (5, 'Sun Jacket', 'jackets', 'women', 399, 120, 8, 2, '2023-03-20'),
  (6, 'Kids Rain Jacket', 'jackets', 'kids', 329, 118, 3, 2, '2022-04-01'),
  (7, 'Merino Sweater', 'tops', 'women', 699, 255, 5, 1, '2021-10-01'),
  (8, 'Cotton T-shirt', 'tops', 'unisex', 149, 42, 9, 2, '2019-04-20'),
  (9, 'Quick-Dry Shirt', 'tops', 'men', 259, 78, 6, 2, '2020-04-10'),
  (10, 'Base Layer', 'tops', 'unisex', 299, 92, 5, 1, '2021-10-20'),
  (11, 'Hoodie', 'tops', 'unisex', 459, 146, 6, 3, '2020-09-05'),
  (12, 'Kids T-shirt', 'tops', 'kids', 99, 29, 4, 2, '2021-04-15'),
  (13, 'Trekking Pants', 'pants', 'men', 499, 165, 7, 3, '2020-03-15'),
  (14, 'Softshell Pants', 'pants', 'unisex', 699, 245, 4, 1, '2022-10-15'),
  (15, 'Quick-Dry Shorts', 'pants', 'men', 229, 68, 6, 2, '2020-05-01'),
  (16, 'Leggings', 'pants', 'women', 329, 98, 5, 0, '2023-02-10'),
  (17, 'Hiking Boots', 'shoes', 'unisex', 1199, 470, 7, 3, '2020-09-20'),
  (18, 'Trail Running Shoes', 'shoes', 'unisex', 899, 345, 8, 0, '2022-03-05'),
  (19, 'Canvas Sneakers', 'shoes', 'unisex', 359, 118, 5, 2, '2021-04-01'),
  (20, 'Water Sandals', 'shoes', 'unisex', 399, 128, 5, 2, '2023-05-10'),
  (21, 'Snow Boots', 'shoes', 'women', 999, 385, 4, 1, '2022-11-01'),
  (22, 'Kids Sneakers', 'shoes', 'kids', 299, 104, 4, 0, '2022-08-20'),
  (23, 'Day Backpack 25L', 'bags', 'unisex', 499, 165, 7, 0, '2019-04-20'),
  (24, 'Trekking Pack 45L', 'bags', 'unisex', 1099, 410, 4, 3, '2021-03-25'),
  (25, 'Travel Duffel', 'bags', 'unisex', 799, 272, 3, 0, '2021-06-10'),
  (26, 'Waist Bag', 'bags', 'unisex', 199, 58, 5, 0, '2023-08-01'),
  (27, 'Tent for Two', 'gear', 'unisex', 1599, 630, 4, 2, '2026-03-01'),
  (28, 'Sleeping Bag', 'gear', 'unisex', 899, 332, 3, 3, '2022-04-20'),
  (29, 'Trekking Poles', 'gear', 'unisex', 359, 116, 4, 3, '2021-09-01'),
  (30, 'Thermos Bottle', 'gear', 'unisex', 169, 48, 7, 0, '2020-10-10'),
  (31, 'Headlamp', 'gear', 'unisex', 199, 63, 3, 0, '2021-08-15'),
  (32, 'Wool Socks', 'gear', 'unisex', 79, 21, 8, 1, '2019-10-01')
), a AS (
  INSERT INTO retail.products SELECT id, name, category, made_for, price, launched FROM made
)
INSERT INTO retail.sim_products SELECT id, cost, popularity, season FROM made;

-- Dates are month * 100 + day, so that they return every year.
CREATE TABLE retail.sim_promotions (
  id int PRIMARY KEY, first int, last int, countries text[],
  discount float8, uplift float8, online_uplift float8
);
INSERT INTO retail.sim_promotions VALUES
  (1, 101, 110, '{CN,DE,FR,JP}', 0.10, 1.15, 1.20), (2, 328, 406, '{CN}', 0.08, 1.20, 1.15),
  (3, 601, 618, '{CN}', 0.18, 1.35, 1.90), (4, 708, 728, '{DE,FR,JP}', 0.20, 1.35, 1.50),
  (5, 1001, 1007, '{CN}', 0.08, 1.40, 1.10), (6, 1101, 1111, '{CN}', 0.22, 1.40, 2.90),
  (7, 1120, 1130, '{DE,FR,JP}', 0.22, 1.60, 2.30);

-- A repeatable stand-in for random(): four numbers from 0 to 1 for each text.
CREATE FUNCTION retail.sim_pick(seed text, part int) RETURNS float8 LANGUAGE sql IMMUTABLE AS
$$ SELECT ('x' || substr(md5(seed), 1 + 8 * part, 8))::bit(32)::bigint / 4294967296.0 $$;

-- How much a product is wanted in a month, by season.
CREATE FUNCTION retail.sim_season(season int, month int) RETURNS float8 LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE season
    WHEN 1 THEN (ARRAY[1.6, 1.3, 0.8, 0.4, 0.2, 0.1, 0.1, 0.2, 0.6, 1.3, 1.8, 1.9])[month]
    WHEN 2 THEN (ARRAY[0.3, 0.4, 0.7, 1.1, 1.6, 1.9, 1.9, 1.5, 0.9, 0.5, 0.3, 0.3])[month]
    WHEN 3 THEN (ARRAY[0.7, 0.8, 1.3, 1.5, 1.2, 0.7, 0.6, 0.8, 1.4, 1.6, 1.2, 0.8])[month]
    ELSE 1 END::float8 $$;

CREATE FUNCTION retail.add_days(first date, last date) RETURNS void LANGUAGE plpgsql
SET client_min_messages = warning SET jit = off AS $$
DECLARE
  start CONSTANT date := '2025-01-01';
BEGIN
  -- Members. The first ones joined before the data starts, the others day by day.
  INSERT INTO retail.customers
  SELECT base + n, country,
    CASE WHEN n % 20 = 0 THEN 'platinum' WHEN n % 20 < 4 THEN 'gold' WHEN n % 20 < 9 THEN 'silver' ELSE 'regular' END,
    CASE WHEN p2 < 0.21 THEN '18-24' WHEN p2 < 0.55 THEN '25-34' WHEN p2 < 0.82 THEN '35-44' ELSE '45+' END,
    CASE WHEN p3 < 0.42 THEN 'store' WHEN p3 < 0.70 THEN 'online' WHEN p3 < 0.88 THEN 'referral' ELSE 'event' END,
    joined
  FROM (
    SELECT c.*, n, retail.sim_pick('member' || base + n, 1) p2, retail.sim_pick('member' || base + n, 2) p3,
      CASE WHEN n <= early THEN start - 1 - floor(900 * retail.sim_pick('member' || base + n, 3))::int
           ELSE start + (n - early - 1) / daily END AS joined
    FROM (VALUES ('CN', 1000000, 4200, 9), ('DE', 2000000, 520, 1), ('FR', 3000000, 260, 1),
                 ('JP', 4000000, 480, 1)) c(country, base, early, daily),
      generate_series(CASE WHEN first = start THEN 1 ELSE early + (first - start) * daily + 1 END,
                      early + (last - start + 1) * daily) n
  ) m;

  -- What each store could sell on each day.
  CREATE TEMP TABLE plan ON COMMIT DROP AS
  SELECT s.id AS store_id, s.country, s.channel, s.currency, d.day, sim.discount, sim.conversion,
    p.id AS promotion_id, coalesce(p.discount, 0) AS promotion_discount,
    r.rate, r.markup, r.digits,
    sim.orders
      * (1 + sim.growth * least((d.day - start) / 365.0, 3))
      * (ARRAY[0.95, 0.85, 0.95, 1.0, 1.05, 1.05, 0.95, 0.95, 1.05, 1.15, 1.15, 1.1])[extract(month FROM d.day)::int]
      * CASE WHEN s.channel <> 'store' THEN CASE WHEN extract(isodow FROM d.day) = 7 THEN 1.1 ELSE 0.98 END
             WHEN extract(isodow FROM d.day) > 5 THEN 1.42 WHEN extract(isodow FROM d.day) = 5 THEN 1.1
             ELSE 0.86 END
      * CASE WHEN s.channel = 'store' THEN coalesce(p.uplift, 1) ELSE coalesce(p.online_uplift, 1) END
      AS orders,
    -- Story: building work in front of Shenzhen Nanshan keeps visitors away from August 2026.
    CASE WHEN s.id = 7 AND d.day >= '2026-08-10' THEN 0.58 ELSE 1 END
      * (0.82 + 0.36 * retail.sim_pick(concat_ws('/', 'day', s.id, d.day), 0)) AS traffic
  FROM generate_series(first::timestamp, last::timestamp, '1 day') g(at)
  CROSS JOIN LATERAL (SELECT g.at::date AS day, (extract(month FROM g.at) * 100 + extract(day FROM g.at))::int AS md) d
  JOIN retail.stores s ON s.opened_on <= d.day
  JOIN retail.sim_stores sim ON sim.id = s.id
  -- Prices abroad are a little higher. Amounts are converted at these fixed rates.
  JOIN (VALUES ('CNY', 1, 1, 0), ('EUR', 7.8, 1.12, 0), ('JPY', 0.0465, 1.04, -1)) r(currency, rate, markup, digits)
    ON r.currency = s.currency
  LEFT JOIN LATERAL (
    SELECT id, discount, uplift, online_uplift FROM retail.sim_promotions
      WHERE d.md BETWEEN sim_promotions.first AND sim_promotions.last AND s.country = ANY (countries)
    UNION ALL SELECT 8, 0.05, 1.15, 1.15 WHERE extract(day FROM d.day) = 18 AND d.md <> 618
      AND NOT (d.md BETWEEN 708 AND 728 AND s.country <> 'CN')
    LIMIT 1
  ) p ON true;

  ANALYZE plan;

  INSERT INTO retail.visits
  SELECT store_id, day, greatest(1, round(orders * traffic / conversion))::int FROM plan;

  -- What is sold out in which week.
  -- Story: from the middle of September 2026, Beijing Chaoyang runs out of its three best sellers.
  CREATE TEMP TABLE sold_out ON COMMIT DROP AS
  SELECT s.id AS store_id, p.id AS product_id, monday::date AS monday
  FROM retail.stores s, retail.products p,
    generate_series(date_trunc('week', first::timestamp), last::timestamp, '7 days') monday
  WHERE retail.sim_pick(concat_ws('/', 'shelf', s.id, p.id, monday::date), 0)
    < CASE WHEN s.id = 5 AND p.id IN (1, 2, 4) AND monday >= '2026-09-14' THEN 0.72 ELSE 0.03 END;
  ANALYZE sold_out;

  INSERT INTO retail.stock_checks
  SELECT plan.store_id, p.id, day, o.monday IS NULL
  FROM plan JOIN retail.products p ON p.launched_on <= day
  LEFT JOIN sold_out o ON (o.store_id, o.product_id, o.monday) = (plan.store_id, p.id, day)
  WHERE extract(isodow FROM day) = 1;

  -- Which part of the demand goes to which product, as a range from 0 to 1 for each month.
  CREATE TEMP TABLE shares ON COMMIT DROP AS
  SELECT month, id AS product_id, (sum(want) OVER w - want) / total AS low, sum(want) OVER w / total AS high
  FROM (
    SELECT month, p.id, s.popularity * retail.sim_season(s.season, extract(month FROM month)::int) AS want,
      sum(s.popularity * retail.sim_season(s.season, extract(month FROM month)::int)) OVER (PARTITION BY month) AS total
    FROM generate_series(date_trunc('month', first::timestamp), last::timestamp, '1 month') month
    JOIN retail.products p ON p.launched_on <= month
    JOIN retail.sim_products s USING (id)
  ) x WINDOW w AS (PARTITION BY month ORDER BY id);
  ANALYZE shares;

  -- Targets were set before anyone knew what would happen. They expect steady growth, and an order
  -- of 1.56 units at the average price of the season.
  INSERT INTO retail.targets
  SELECT store_id, day, round((plan.orders / (1 + growth * least((day - start) / 365.0, 3))
      * (1 + CASE WHEN channel = 'douyin' THEN 1.1 ELSE 0.12 END * least((day - start) / 365.0, 3))
      * 1.56 * price * markup * (1 - plan.discount - promotion_discount * 0.86))::numeric, -1)
  FROM plan
  JOIN retail.sim_stores s ON s.id = store_id
  JOIN (SELECT month, sum((high - low) * list_price_cny) AS price
        FROM shares JOIN retail.products p ON p.id = product_id GROUP BY month) m
    ON m.month = date_trunc('month', day::timestamp);

  -- Orders and their lines. In a table of their own, so that the random numbers are worked out once.
  CREATE TEMP TABLE lines ON COMMIT DROP AS
  SELECT o.*, order_id * 10 + line AS id, retail.sim_pick('line' || order_id * 10 + line, 0) AS wish,
    CASE WHEN retail.sim_pick('line' || order_id * 10 + line, 1) < 0.12 THEN 2 ELSE 1 END AS quantity
  FROM (
    SELECT plan.store_id, day, currency, rate::numeric, markup, digits, order_id,
      retail.sim_pick('time' || order_id, 1) AS size, discount,
      CASE WHEN retail.sim_pick('order' || order_id, 0) < 0.86 THEN plan.promotion_id END AS promotion_id,
      promotion_discount,
      CASE WHEN retail.sim_pick('order' || order_id, 1) < 0.04 THEN 'cancelled' ELSE 'paid' END AS status,
      -- Longer members buy more often, and so do those with a higher level. Of 20 members in a row,
      -- one is platinum, three are gold, five silver and the others regular.
      CASE WHEN retail.sim_pick('order' || order_id, 2)
          < CASE channel WHEN 'store' THEN 0.58 WHEN 'douyin' THEN 0.22 ELSE 0.45 END
        THEN c.base + 20 * (1 + floor(((c.early + (day - start) * c.daily) / 20 - 2)
            * retail.sim_pick('order' || order_id, 3) ^ 1.6)::int)
          + CASE WHEN level < 0.14 THEN 0 WHEN level < 0.40 THEN 1 + floor((level - 0.14) / 0.26 * 3)::int
              WHEN level < 0.68 THEN 4 + floor((level - 0.40) / 0.28 * 5)::int
              ELSE 9 + floor((level - 0.68) / 0.32 * 11)::int END
        END AS customer_id,
      -- Stores open from 10 to 21. Online shops sell around the clock, mostly in the evening.
      (day + make_interval(secs => CASE WHEN channel = 'store'
          THEN 36000 + 39600 * retail.sim_pick('time' || order_id, 0)
          ELSE 86399 * retail.sim_pick('time' || order_id, 0) ^ 0.6 END))
        AT TIME ZONE CASE plan.country WHEN 'CN' THEN 'Asia/Shanghai' WHEN 'JP' THEN 'Asia/Tokyo'
          ELSE 'Europe/Berlin' END AS at
    FROM plan
    JOIN (VALUES ('CN', 1000000, 4200, 9), ('DE', 2000000, 520, 1), ('FR', 3000000, 260, 1),
                 ('JP', 4000000, 480, 1)) c(country, base, early, daily) USING (country)
    CROSS JOIN LATERAL generate_series(1,
      floor(orders * traffic + retail.sim_pick(concat_ws('/', 'day', plan.store_id, day), 1))::int) n
    CROSS JOIN LATERAL (SELECT (day - start) * 100000::bigint + plan.store_id * 1000 + n AS order_id) i
    CROSS JOIN LATERAL (SELECT retail.sim_pick('time' || order_id, 2) AS level) l
    OFFSET 0
  ) o
  CROSS JOIN LATERAL generate_series(1, CASE WHEN size < 0.12 THEN 3 WHEN size < 0.38 THEN 2 ELSE 1 END) line;
  ANALYZE lines;

  INSERT INTO retail.sales
  SELECT id, order_id, at, store_id, product_id, customer_id, promotion_id, status, quantity, currency,
    amount, round(amount * rate, 2), round(price * quantity * rate, 2), cost
  FROM (
    SELECT l.*, h.product_id, price,
      round((price * l.quantity * (1 - discount - CASE WHEN promotion_id IS NULL THEN 0 ELSE promotion_discount END))::numeric,
        CASE WHEN currency = 'JPY' THEN 0 ELSE 2 END) AS amount,
      -- Story: jackets cost more to make from July 2026.
      s.cost_cny * l.quantity * CASE WHEN p.category = 'jackets' AND day >= '2026-07-01' THEN 1.24 ELSE 1 END AS cost
    FROM lines l
    JOIN shares h ON h.month = date_trunc('month', day::timestamp) AND wish >= low AND wish < high
    JOIN retail.products p ON p.id = h.product_id
    JOIN retail.sim_products s ON s.id = h.product_id
    CROSS JOIN LATERAL (SELECT round((p.list_price_cny * markup / rate)::numeric, digits) AS price) x
  ) x
  WHERE NOT EXISTS (SELECT FROM sold_out o WHERE (o.store_id, o.product_id, o.monday)
    = (x.store_id, x.product_id, date_trunc('week', x.day::timestamp)::date));

  -- Refunds follow 2 to 13 days after the sale.
  INSERT INTO retail.refunds
  SELECT id, day, store_id, product_id, customer_id,
    CASE WHEN bad THEN 'quality'
      WHEN store_id = 13 THEN CASE WHEN why < 0.62 THEN 'size' WHEN why < 0.85 THEN 'not_as_shown' ELSE 'changed_mind' END
      WHEN why < 0.40 THEN 'size' WHEN why < 0.68 THEN 'changed_mind' WHEN why < 0.84 THEN 'quality'
      WHEN why < 0.93 THEN 'damaged' ELSE 'not_as_shown' END,
    quantity, amount_cny
  FROM (
    SELECT s.*, start + (s.id / 1000000)::int + 2 + floor(12 * retail.sim_pick('refund' || s.id, 1))::int AS day,
      retail.sim_pick('refund' || s.id, 2) AS why,
      -- Story: a bad batch of hiking boots sold in Germany in October and November 2026.
      s.product_id = 17 AND t.country = 'DE' AND s.ordered_at >= '2026-10-01' AND s.ordered_at < '2026-12-01' AS bad
    FROM retail.sales s JOIN retail.stores t ON t.id = s.store_id JOIN retail.products p ON p.id = s.product_id
    WHERE status = 'paid' AND s.id >= (first - start - 14) * 1000000::bigint
  ) x
  WHERE day BETWEEN first AND last
    -- Story: livestream buyers on Douyin send back far more, mostly because of the size.
    AND retail.sim_pick('refund' || id, 0) < CASE WHEN bad THEN 0.42 WHEN store_id = 13 THEN 0.15 ELSE 0.045 END;

  INSERT INTO retail.advertising
  SELECT store_id, platform, day, round(clicks / rate_seen)::int, clicks, cost
  FROM (
    SELECT store_id, day, platform, rate_seen, cost::numeric(12, 2), greatest(1, round(cost / price))::int AS clicks
    FROM plan
    JOIN (VALUES (12, 'search', 0.050, 2.6, 0.031), (12, 'feed', 0.030, 1.7, 0.017),
                 (13, 'livestream', 0.110, 1.2, 0.042), (13, 'feed', 0.050, 1.4, 0.019),
                 (14, 'search', 0.050, 2.9, 0.034), (14, 'social', 0.040, 1.9, 0.015),
                 (18, 'search', 0.060, 4.4, 0.029), (18, 'social', 0.050, 3.1, 0.012))
      a(store, platform, share, price, rate_seen) ON a.store = store_id
    CROSS JOIN LATERAL (SELECT orders * 860 * share
      * (0.8 + 0.4 * retail.sim_pick(concat_ws('/', 'ad', store_id, platform, day), 0))
      -- Story: advertising in Germany more than doubles from September 2026, but sales do not follow.
      * CASE WHEN store_id = 18 AND day >= '2026-09-01' THEN 2.4 ELSE 1 END AS cost) c
  ) x;

  DROP TABLE plan, sold_out, shares, lines;
END $$;

-- --- who may see what ----------------------------------------------------------------------------

-- load.py creates these logins with a password if the connection strings contain one.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'metriglot_all') THEN CREATE ROLE metriglot_all LOGIN; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'metriglot_cn') THEN CREATE ROLE metriglot_cn LOGIN; END IF;
END $$;
GRANT USAGE ON SCHEMA retail TO metriglot_all, metriglot_cn;
GRANT SELECT ON retail.stores, retail.products, retail.promotions, retail.customers, retail.sales,
  retail.refunds, retail.visits, retail.targets, retail.stock_checks, retail.advertising
  TO metriglot_all, metriglot_cn;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA retail FROM PUBLIC;

-- metriglot_all sees everything, metriglot_cn only China.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY '{sales,refunds,visits,targets,stock_checks,advertising}'::text[] LOOP
    EXECUTE format('ALTER TABLE retail.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY everything ON retail.%I FOR SELECT TO metriglot_all USING (true)', t);
    EXECUTE format('CREATE POLICY china ON retail.%I FOR SELECT TO metriglot_cn'
      ' USING (store_id IN (SELECT id FROM retail.stores WHERE country = ''CN''))', t);
  END LOOP;
END $$;
ALTER TABLE retail.customers ENABLE ROW LEVEL SECURITY;
CREATE POLICY everything ON retail.customers FOR SELECT TO metriglot_all USING (true);
CREATE POLICY china ON retail.customers FOR SELECT TO metriglot_cn USING (country = 'CN');
