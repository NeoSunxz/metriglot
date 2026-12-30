-- Tables of the example manufacturer. load.py creates the schema, fills them and sets the rights.

CREATE TABLE sites (
  id int PRIMARY KEY,
  name text NOT NULL,
  kind text NOT NULL,              -- factory or office
  country char(2) NOT NULL,
  opened_on date NOT NULL
);
CREATE TABLE departments (         -- each is a cost centre too
  id int PRIMARY KEY,
  name text NOT NULL,
  site_id int NOT NULL REFERENCES sites
);
CREATE TABLE lines (
  id int PRIMARY KEY,
  name text NOT NULL,
  site_id int NOT NULL REFERENCES sites
);
CREATE TABLE products (
  id int PRIMARY KEY,
  name text NOT NULL,
  family text NOT NULL,
  list_price_cny numeric(10, 2) NOT NULL
);
CREATE TABLE customers (
  id int PRIMARY KEY,
  name text NOT NULL,
  industry text NOT NULL,
  region text NOT NULL,
  payment_days int NOT NULL
);
CREATE TABLE suppliers (
  id int PRIMARY KEY,
  name text NOT NULL,
  country char(2) NOT NULL
);
CREATE TABLE accounts (
  id int PRIMARY KEY,              -- the number of the account
  name text NOT NULL,
  kind text NOT NULL
);

CREATE TABLE order_lines (
  id int PRIMARY KEY,
  ordered_on date NOT NULL,
  customer_id int NOT NULL REFERENCES customers,
  product_id int NOT NULL REFERENCES products,
  site_id int NOT NULL REFERENCES sites,
  quantity int NOT NULL,
  amount_cny numeric(14, 2) NOT NULL,
  promised_on date NOT NULL,
  status text NOT NULL             -- open until everything is shipped
);
CREATE TABLE shipments (
  order_line_id int PRIMARY KEY,   -- the first ones belong to orders from before the data starts
  shipped_on date NOT NULL,
  customer_id int NOT NULL REFERENCES customers,
  product_id int NOT NULL REFERENCES products,
  site_id int NOT NULL REFERENCES sites,
  quantity int NOT NULL,
  amount_cny numeric(14, 2) NOT NULL,
  cost_cny numeric(14, 2) NOT NULL,
  on_time boolean NOT NULL,
  days_late int NOT NULL
);
-- One row for each line and shift.
CREATE TABLE production (
  line_id int NOT NULL REFERENCES lines,
  product_id int NOT NULL REFERENCES products,
  produced_on date NOT NULL,
  shift text NOT NULL,
  planned_minutes int NOT NULL,
  stopped_minutes int NOT NULL,
  ideal_minutes int NOT NULL,      -- that the good units would take without any loss
  good_units int NOT NULL,
  scrap_units int NOT NULL,
  scrap_cost_cny numeric(12, 2) NOT NULL,
  PRIMARY KEY (produced_on, line_id, shift)
);
CREATE TABLE stoppages (
  id int PRIMARY KEY,
  line_id int NOT NULL REFERENCES lines,
  stopped_on date NOT NULL,
  shift text NOT NULL,
  reason text NOT NULL,
  minutes int NOT NULL
);
CREATE TABLE purchases (
  id int PRIMARY KEY,
  received_on date NOT NULL,
  supplier_id int NOT NULL REFERENCES suppliers,
  site_id int NOT NULL REFERENCES sites,
  material text NOT NULL,
  amount_cny numeric(14, 2) NOT NULL,
  price_index numeric(6, 1) NOT NULL, -- 100 is the price of January 2025
  on_time boolean NOT NULL,
  days_late int NOT NULL,
  rejected_cny numeric(12, 2) NOT NULL
);
-- Levels at the end of each month, and on the latest day.
CREATE TABLE stock (
  id int PRIMARY KEY,
  as_of date NOT NULL,
  site_id int NOT NULL REFERENCES sites,
  kind text NOT NULL,
  item text NOT NULL,
  product_id int REFERENCES products, -- empty for material
  units int,
  value_cny numeric(14, 2) NOT NULL
);
CREATE TABLE receivables (
  as_of date NOT NULL,
  customer_id int NOT NULL REFERENCES customers,
  overdue text NOT NULL,
  amount_cny numeric(14, 2) NOT NULL,
  PRIMARY KEY (as_of, customer_id, overdue)
);
CREATE TABLE cash (
  as_of date NOT NULL,
  bank text NOT NULL,
  amount_cny numeric(16, 2) NOT NULL,
  PRIMARY KEY (as_of, bank)
);
-- The books, closed at the end of each month. All amounts are positive, for income and expenses.
CREATE TABLE ledger (
  posted_on date NOT NULL,
  account_id int NOT NULL REFERENCES accounts,
  department_id int NOT NULL REFERENCES departments,
  amount_cny numeric(16, 2) NOT NULL,
  PRIMARY KEY (posted_on, account_id, department_id)
);
CREATE TABLE budgets (
  budget_on date NOT NULL,
  account_id int NOT NULL REFERENCES accounts,
  department_id int NOT NULL REFERENCES departments,
  amount_cny numeric(16, 2) NOT NULL,
  PRIMARY KEY (budget_on, account_id, department_id)
);
