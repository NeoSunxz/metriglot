-- Tables of the example software company. load.py creates the schema, fills them and sets the rights.

CREATE TABLE regions (
  id int PRIMARY KEY,
  name text NOT NULL
);
CREATE TABLE offices (
  id int PRIMARY KEY,
  name text NOT NULL,
  country char(2) NOT NULL
);
CREATE TABLE departments (         -- each is a cost centre too
  id int PRIMARY KEY,
  name text NOT NULL,
  office_id int NOT NULL REFERENCES offices
);
CREATE TABLE accounts (
  id int PRIMARY KEY,              -- the number of the account
  name text NOT NULL,
  kind text NOT NULL
);
CREATE TABLE reps (
  id int PRIMARY KEY,              -- the same as in employees
  name text NOT NULL,
  team text NOT NULL,
  hired_on date NOT NULL
);
CREATE TABLE customers (
  id int PRIMARY KEY,
  name text NOT NULL,
  region_id int NOT NULL REFERENCES regions,
  segment text NOT NULL,
  industry text NOT NULL,
  source text NOT NULL,
  started_on date NOT NULL
);

-- Values are for the first year, in CNY.
CREATE TABLE opportunities (
  id int PRIMARY KEY,
  created_on date NOT NULL,
  region_id int NOT NULL REFERENCES regions,
  segment text NOT NULL,
  source text NOT NULL,
  rep_id int NOT NULL REFERENCES reps,
  value_cny numeric(14, 2) NOT NULL,
  stage text NOT NULL              -- open, won or lost
);
CREATE TABLE closed_deals (
  opportunity_id int PRIMARY KEY REFERENCES opportunities,
  closed_on date NOT NULL,
  result text NOT NULL,
  reason text,                     -- why it was lost
  value_cny numeric(14, 2) NOT NULL,
  days_open int NOT NULL
);
CREATE TABLE quotas (
  rep_id int NOT NULL REFERENCES reps,
  month_on date NOT NULL,          -- the last day of the month
  value_cny numeric(14, 2) NOT NULL,
  PRIMARY KEY (month_on, rep_id)
);
-- Levels at the end of each month, and on the latest day. MRR is what a customer pays in a month.
CREATE TABLE subscriptions (
  as_of date NOT NULL,
  customer_id int NOT NULL REFERENCES customers,
  plan text NOT NULL,
  seats int NOT NULL,
  active_users int NOT NULL,
  currency char(3) NOT NULL,
  mrr numeric(12, 2) NOT NULL,
  mrr_cny numeric(12, 2) NOT NULL,
  PRIMARY KEY (as_of, customer_id)
);
CREATE TABLE mrr_changes (
  id int PRIMARY KEY,
  changed_on date NOT NULL,
  customer_id int NOT NULL REFERENCES customers,
  kind text NOT NULL,              -- new, expansion, contraction or churn
  reason text,                     -- empty for new customers
  amount_cny numeric(12, 2) NOT NULL -- negative for contraction and churn
);
CREATE TABLE invoices (
  id int PRIMARY KEY,
  invoiced_on date NOT NULL,
  customer_id int NOT NULL REFERENCES customers,
  currency char(3) NOT NULL,
  amount numeric(12, 2) NOT NULL,
  amount_cny numeric(12, 2) NOT NULL,
  due_on date NOT NULL,
  paid_on date,
  status text NOT NULL             -- paid, open or overdue
);
CREATE TABLE tickets (
  id int PRIMARY KEY,
  opened_at timestamptz NOT NULL,
  customer_id int NOT NULL REFERENCES customers,
  topic text NOT NULL,
  priority text NOT NULL,
  response_minutes int NOT NULL,
  solve_minutes int NOT NULL,
  satisfaction int                 -- 1 to 5, empty without an answer
);
CREATE TABLE cloud_costs (
  billed_on date NOT NULL,
  service text NOT NULL,
  amount_usd numeric(12, 2) NOT NULL,
  amount_cny numeric(12, 2) NOT NULL,
  PRIMARY KEY (billed_on, service)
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
CREATE TABLE cash (
  as_of date NOT NULL,
  bank text NOT NULL,
  amount_cny numeric(16, 2) NOT NULL,
  PRIMARY KEY (as_of, bank)
);
