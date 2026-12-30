-- Tables of the example clinics. load.py creates the schema, fills them and sets the rights.

CREATE TABLE clinics (
  id int PRIMARY KEY,
  name text NOT NULL,
  city text NOT NULL,
  opened_on date NOT NULL
);
CREATE TABLE departments (         -- each is a cost centre too
  id int PRIMARY KEY,
  name text NOT NULL,
  clinic_id int NOT NULL REFERENCES clinics
);
CREATE TABLE accounts (
  id int PRIMARY KEY,              -- the number of the account
  name text NOT NULL,
  kind text NOT NULL
);
CREATE TABLE doctors (
  id int PRIMARY KEY,              -- the same as in employees
  name text NOT NULL,
  specialty text NOT NULL,
  level text NOT NULL
);
CREATE TABLE patients (
  id int PRIMARY KEY,
  age_group text NOT NULL,
  gender text NOT NULL,
  first_visit_on date NOT NULL
);

CREATE TABLE schedules (
  doctor_id int NOT NULL REFERENCES doctors,
  clinic_id int NOT NULL REFERENCES clinics,
  works_on date NOT NULL,
  slots int NOT NULL,              -- how many patients the doctor could see
  PRIMARY KEY (works_on, doctor_id)
);
CREATE TABLE appointments (
  id int PRIMARY KEY,
  scheduled_at timestamptz NOT NULL,
  clinic_id int NOT NULL REFERENCES clinics,
  doctor_id int NOT NULL REFERENCES doctors,
  patient_id int NOT NULL REFERENCES patients,
  booked_through text NOT NULL,
  kind text NOT NULL,
  status text NOT NULL,            -- completed, missed or cancelled
  wait_minutes int,                -- empty unless completed
  rating int                       -- 1 to 5, empty without an answer
);
CREATE INDEX ON appointments (scheduled_at);
CREATE TABLE charges (
  id int PRIMARY KEY,
  billed_on date NOT NULL,
  clinic_id int NOT NULL REFERENCES clinics,
  doctor_id int NOT NULL REFERENCES doctors,
  patient_id int NOT NULL REFERENCES patients,
  category text NOT NULL,
  payer text NOT NULL,
  amount_cny numeric(12, 2) NOT NULL,
  cost_cny numeric(12, 2) NOT NULL -- drugs and materials
);
CREATE INDEX ON charges (billed_on);
CREATE TABLE claims (
  id int PRIMARY KEY,
  submitted_on date NOT NULL,
  clinic_id int NOT NULL REFERENCES clinics,
  insurer text NOT NULL,
  amount_cny numeric(12, 2) NOT NULL,
  status text NOT NULL,            -- paid, refused or waiting
  reason text,                     -- why it was refused
  decided_on date
);
-- What insurers had not decided at the end of each month, and on the latest day.
CREATE TABLE open_claims (
  as_of date NOT NULL,
  clinic_id int NOT NULL REFERENCES clinics,
  insurer text NOT NULL,
  age text NOT NULL,
  amount_cny numeric(14, 2) NOT NULL,
  PRIMARY KEY (as_of, clinic_id, insurer, age)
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
