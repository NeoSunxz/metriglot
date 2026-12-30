-- Staff of the made-up companies, in the schema of each. Pay is in CNY.

CREATE TABLE employees (
  id int PRIMARY KEY,
  department_id int NOT NULL REFERENCES departments,
  job text NOT NULL,
  level text NOT NULL,
  gender text NOT NULL,
  age_group text NOT NULL,
  hired_on date NOT NULL
);
-- Who was employed at the end of each month, and on the latest day.
CREATE TABLE staff (
  employee_id int NOT NULL REFERENCES employees,
  as_of date NOT NULL,
  PRIMARY KEY (as_of, employee_id)
);
CREATE TABLE hires (
  employee_id int PRIMARY KEY REFERENCES employees,
  hired_on date NOT NULL,
  source text NOT NULL,
  days_to_hire int NOT NULL
);
CREATE TABLE exits (
  employee_id int PRIMARY KEY REFERENCES employees,
  left_on date NOT NULL,
  reason text NOT NULL,
  months_employed int NOT NULL
);
CREATE TABLE payroll (
  employee_id int NOT NULL REFERENCES employees,
  paid_on date NOT NULL,           -- the last day of the month
  hours int NOT NULL,
  overtime_hours int NOT NULL,
  absent_hours int NOT NULL,
  base_cny int NOT NULL,
  overtime_cny int NOT NULL,
  bonus_cny int NOT NULL,
  social_cny int NOT NULL,         -- paid by the company on top
  PRIMARY KEY (paid_on, employee_id)
);
