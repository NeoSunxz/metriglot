"""A made-up group of private clinics. Doctors have a schedule, patients book and come or do not,
visits are charged, and insurers pay or refuse.

There are no real people in it. Things worth finding are marked "Story". README.md lists them.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import company
from company import FIRST, Person, Team, about, pick, rng, whole, works, years

SCHEMA = "clinics"
LOGINS = ("metriglot_all", "metriglot_shanghai")
EXAMPLES = 1  # raise it to replace the example dashboards of existing demos
FORMER: list[str] = []

# Tables whose rows are protected. metriglot_all sees everything, the manager of Shanghai all about
# the three clinics there, including the people.
FACTS = ("schedules appointments charges claims open_claims ledger budgets cash staff hires exits"
         " payroll").split()  # fmt: skip
_THERE = "department_id IN (SELECT id FROM departments WHERE clinic_id <= 3)"
RULES = {
    "metriglot_shanghai": {
        **dict.fromkeys(("schedules", "appointments", "charges", "claims", "open_claims"),
                        "clinic_id <= 3"),
        **dict.fromkeys(("ledger", "budgets"), _THERE),
        **dict.fromkeys(("staff", "hires", "exits", "payroll"),
                        f"employee_id IN (SELECT id FROM employees WHERE {_THERE})"),
    }
}  # fmt: skip

CLINICS = [  # doctors for each specialty
    (1, "Shanghai Jing'an", "Shanghai", "2016-04-18",
     {"internal": 1, "dentistry": 2, "eyes": 1, "skin": 1, "gynecology": 1}),
    (2, "Shanghai Xuhui", "Shanghai", "2018-09-03",
     {"internal": 1, "pediatrics": 2, "dentistry": 1, "skin": 1, "checkups": 1}),
    (3, "Shanghai Pudong", "Shanghai", "2020-06-15",
     {"internal": 1, "pediatrics": 1, "dentistry": 1, "checkups": 2}),
    (4, "Hangzhou Binjiang", "Hangzhou", "2021-03-08",
     {"internal": 1, "pediatrics": 1, "dentistry": 1, "eyes": 1, "orthopedics": 1}),
    (5, "Beijing Chaoyang", "Beijing", "2017-10-16",
     {"internal": 1, "pediatrics": 1, "dentistry": 2, "gynecology": 1, "checkups": 1}),
    (6, "Beijing Haidian", "Beijing", "2022-05-09",
     {"internal": 1, "pediatrics": 1, "dentistry": 1, "eyes": 1}),
    (7, "Shenzhen Nanshan", "Shenzhen", "2019-11-11",
     {"internal": 1, "pediatrics": 1, "dentistry": 2, "skin": 1, "orthopedics": 1}),
    (8, "Chengdu Jinjiang", "Chengdu", "2026-03-02",
     {"internal": 1, "pediatrics": 1, "dentistry": 2, "skin": 1}),
    (9, "Head office", "Shanghai", "2016-04-18", {}),
]  # fmt: skip
OPENING = date(2026, 3, 1)
OFFICES = (25, 26, 27, 28, 29)
DEPARTMENTS = [  # each is also a cost centre
    *[(3 * c + n - 3, name, c) for c in range(1, 9)
      for n, name in enumerate(("Doctors", "Nursing", "Front desk"), 1)],
    (25, "Management", 9), (26, "Finance", 9), (27, "IT", 9), (28, "Human resources", 9),
    (29, "Marketing", 9),
]  # fmt: skip
SPECIALTIES = {  # slots a day, share booked, consultation, then chance and amount of the rest
    "internal": (8, 0.78, 480, {"tests": (0.45, 780), "drugs": (0.72, 610)}),
    "pediatrics": (8, 0.80, 580, {"tests": (0.38, 560), "drugs": (0.66, 480)}),
    "dentistry": (5, 0.78, 320, {"tests": (0.42, 480), "treatment": (0.70, 4300)}),
    "eyes": (6, 0.72, 440, {"tests": (0.70, 890), "treatment": (0.22, 4900), "drugs": (0.35, 390)}),
    "skin": (7, 0.75, 480, {"treatment": (0.42, 2800), "drugs": (0.55, 540)}),
    "orthopedics": (6, 0.80, 700, {"tests": (0.60, 1400), "treatment": (0.52, 5400),
                                  "drugs": (0.40, 520)}),
    "gynecology": (7, 0.74, 560, {"tests": (0.62, 1040), "treatment": (0.18, 3200),
                                  "drugs": (0.42, 480)}),
    "checkups": (9, 0.70, 0, {"tests": (1.0, 2500)}),
}  # fmt: skip
COST = {"consultation": 0.03, "tests": 0.24, "treatment": 0.26, "drugs": 0.66}
INSURERS = {  # share of claims, refused, days until paid
    "Public insurance": (52, 0.03, 38),
    "Linden Health": (22, 0.04, 27),
    "Harborcare": (15, 0.05, 24),
    "Evergreen Mutual": (11, 0.05, 31),
}
ACCOUNTS = {
    6001: ("Medical services", "revenue"),
    6002: ("Drug sales", "revenue"),
    6401: ("Drugs and materials", "cost_of_sales"),
    6402: ("Salaries of doctors and nurses", "cost_of_sales"),
    6403: ("Refused claims", "cost_of_sales"),
    6601: ("Salaries of the administration", "operating_expense"),
    6602: ("Rent", "operating_expense"),
    6603: ("Marketing", "operating_expense"),
    6604: ("Equipment", "operating_expense"),
    6605: ("Software", "operating_expense"),
    6606: ("Training", "operating_expense"),
    6701: ("Interest", "financing"),
}
RENT = {
    1: 175_000,
    2: 150_000,
    3: 120_000,
    4: 85_000,
    5: 165_000,
    6: 105_000,
    7: 130_000,
    8: 95_000,
}
FAMILY = "Lin Chen Zhou Xu Tang Shen Fang Luo Jiang Gu Qian Song Pan Yao Meng Bai".split()
GIVEN = "Wei Ying Hao Min Jing Lei Yan Bo Rui Ting Kai Lan Jun Xin".split()
CUT = date(2026, 4, 1)
SHORT_OF_NURSES = date(2026, 6, 1)
FREE_CANCELLATION = date(2026, 9, 1)
MISSING_PAPERS = date(2026, 8, 1)


def teams() -> list[Team]:
    def flat(n: float, rate: float = 0.0):
        return lambda day: n * (1 + rate * years(day))

    def new(n: float):
        return lambda day: n if day >= OPENING else 0

    # Story: both orthopedists of Shanghai Jing'an leave in June 2026, only one is replaced.
    june = date(2026, 6, 1)

    def bones(day: date) -> float:
        return 2 if day < june else 1

    def bones_leave(day: date) -> float:
        return 15 if day == june else 0

    # Story: nurses leave Shenzhen from June 2026, and those who stay work far more.
    def fewer(day: date) -> float:
        return 13 if day < SHORT_OF_NURSES else 8

    def leaving(day: date) -> float:
        return 0.75 if day >= SHORT_OF_NURSES else 0.16

    def tired(day: date) -> dict:
        return {"workload": 130} if day >= SHORT_OF_NURSES else {}

    def extra_hours(day: date) -> float:
        return 39 if day >= SHORT_OF_NURSES else 9

    out = []
    for c, _, _, _, doctors in CLINICS[:8]:
        many = sum(doctors.values()) + 2 * (c == 1)
        size = new if c == 8 else flat
        out += [
            Team(3 * c - 2, "doctor", 34_000, size(sum(doctors.values())), lambda d: 0.05,
                 overtime=lambda d: 8, women=0.52),
            Team(3 * c - 1, "nurse", 10_500, size(round(many * 1.8)), lambda d: 0.15,
                 overtime=lambda d: 9, women=0.93),
            Team(3 * c, "receptionist", 7_200, size(4), lambda d: 0.22, women=0.8),
        ]  # fmt: skip
    nurses = out[3 * 6 + 1]
    nurses.size, nurses.leave, nurses.why, nurses.overtime = fewer, leaving, tired, extra_hours
    return [
        *out,
        Team(1, "doctor", 46_000, bones, bones_leave, women=0.3),
        Team(25, "manager", 38_000, flat(5), lambda d: 0.05),
        Team(26, "accountant", 13_500, flat(7), lambda d: 0.10, women=0.75),
        Team(27, "IT specialist", 19_000, flat(4), women=0.25),
        Team(28, "HR specialist", 13_000, flat(4), women=0.8),
        Team(29, "marketing specialist", 14_000, flat(5), women=0.65),
    ]


def specialty(person: Person) -> str:
    """Whoever replaces a doctor has the same specialty."""
    if person.pay and person.team.pay == 46_000:
        return "orthopedics"
    doctors = CLINICS[(person.department + 2) // 3 - 1][4]
    return [s for s, n in doctors.items() for _ in range(n)][person.seat]


def seats(people: list[Person]) -> None:
    """Give each doctor a place in the team: the first one that is free on the day they start."""
    taken: dict[tuple, date | None] = {}
    for p in sorted(people, key=lambda p: (p.hired_on, p.id)):
        seat = 0
        while (key := (id(p.team), seat)) in taken:
            until = taken[key]
            if until is not None and until <= company.month_end(p.hired_on):
                break
            seat += 1
        taken[key] = p.left_on
        p.seat = seat
        if p.job == "doctor" and p.team.pay != 46_000:
            p.seat %= sum(CLINICS[(p.department + 2) // 3 - 1][4].values())


def demand(clinic: int, kind: str, day: date) -> float:
    """How full the schedule gets, compared with the usual."""
    out = 1 + 0.05 * years(day)
    out *= {
        "internal": (1.15, 1.05, 1.05, 1.0, 0.95, 0.92, 0.92, 0.92, 0.96, 1.02, 1.08, 1.15),
        "pediatrics": (1.10, 0.95, 1.05, 1.0, 0.95, 0.95, 0.98, 0.92, 1.0, 1.05, 1.12, 1.15),
        "dentistry": (0.92, 0.9, 1.0, 1.0, 1.0, 1.05, 1.12, 1.1, 1.0, 1.0, 1.0, 0.98),
        "checkups": (0.7, 0.62, 0.95, 1.05, 1.1, 1.05, 0.95, 0.95, 1.1, 1.15, 1.25, 1.2),
    }.get(kind, (0.95, 0.88, 1.0, 1.0, 1.02, 1.02, 1.05, 1.05, 1.0, 1.0, 1.0, 1.0))[day.month - 1]
    # Story: Chengdu opens in March 2026 and fills up until the end of the year.
    if clinic == 8:
        out *= min(1, 0.26 + 0.09 * (day - OPENING).days / 30)
    return out


def tables(last: date) -> dict[str, tuple[str, list | object]]:
    people = company.staff(teams(), last)
    seats(people)
    doctors = [p for p in people if p.job == "doctor"]
    special = {p.id: specialty(p) for p in doctors}
    schedules, visits, charges, claims, patients = _work(doctors, special, last)
    staff = company.staff_tables(people, last)
    payroll = list(staff["payroll"][1])
    staff["payroll"] = (staff["payroll"][0], payroll)
    ledger, budgets = _books(charges, claims, payroll, people, last)
    return {
        "clinics": ("id, name, city, opened_on", [c[:4] for c in CLINICS]),
        "departments": ("id, name, clinic_id", DEPARTMENTS),
        "accounts": ("id, name, kind", [(n, *a) for n, a in ACCOUNTS.items()]),
        "doctors": (
            "id, name, specialty, level",
            [
                (p.id, f"Dr. {GIVEN[n * 5 % len(GIVEN)]} {FAMILY[n % len(FAMILY)]}", special[p.id],
                 p.level)
                for n, p in enumerate(sorted(doctors, key=lambda p: (p.hired_on, p.id)))
            ],
        ),
        "patients": ("id, age_group, gender, first_visit_on", patients),
        "schedules": ("doctor_id, clinic_id, works_on, slots", schedules),
        "appointments": (
            "id, scheduled_at, clinic_id, doctor_id, patient_id, booked_through, kind, status,"
            " wait_minutes, rating",
            visits,
        ),
        "charges": (
            "id, billed_on, clinic_id, doctor_id, patient_id, category, payer, amount_cny,"
            " cost_cny",
            charges,
        ),
        "claims": (
            "id, submitted_on, clinic_id, insurer, amount_cny, status, reason, decided_on",
            [c[:8] for c in claims],
        ),
        "open_claims": ("as_of, clinic_id, insurer, age, amount_cny", _open_claims(claims, last)),
        "ledger": ("posted_on, account_id, department_id, amount_cny", ledger),
        "budgets": ("budget_on, account_id, department_id, amount_cny", budgets),
        "cash": ("as_of, bank, amount_cny", _cash(charges, claims, ledger, last)),
        **staff,
    }  # fmt: skip


def _work(doctors: list[Person], special: dict[int, str], last: date):
    schedules, visits, charges, claims, patients = [], [], [], [], []
    known: dict[tuple, list[int]] = defaultdict(list)  # patients by clinic and specialty
    zone = ZoneInfo("Asia/Shanghai")
    for day in company.days(FIRST, last):
        if not works(day, 7):
            continue
        for p in doctors:
            # Five days a week, not the same for all.
            if not p.there(day) or (day.toordinal() + p.id) % 7 in (0, 3):
                continue
            clinic, kind = (p.department + 2) // 3, special[p.id]
            slots, booked, fee, rest = SPECIALTIES[kind]
            schedules.append((p.id, clinic, day, slots))
            r = rng("doctor", p.id, day)
            fame = 1.25 if clinic == 1 and kind == "orthopedics" and day < date(2026, 6, 1) else 1
            for _ in range(min(slots, whole(r, slots * booked * fame * demand(clinic, kind, day)))):
                number = len(visits) + 1
                old = known[clinic, kind]
                if not old or r.random() < 0.30:
                    patient = len(patients) + 1
                    ages = {"under 18": 6, "18-34": 34, "35-49": 32, "50-64": 18, "65+": 10}
                    if kind == "pediatrics":
                        ages = {"under 18": 1}
                    gender = (
                        "female" if r.random() < (1 if kind == "gynecology" else 0.54) else "male"
                    )
                    patients.append((patient, pick(r, ages), gender, day))
                    old.append(patient)
                    first = "first visit"
                else:
                    # Most come back soon.
                    patient = old[-1 - int(len(old) * r.random() ** 2.2)]
                    first = "follow-up"
                through = {"app": 52, "phone": 22, "walk-in": 18, "company": 8}
                if kind == "checkups":
                    through = {"app": 18, "phone": 10, "walk-in": 2, "company": 70}
                through = pick(r, through)
                away, off = {"app": (0.08, 0.06), "walk-in": (0, 0)}.get(through, (0.05, 0.05))
                # Story: parents no longer pay for missed appointments from September 2026.
                if kind == "pediatrics" and through == "app" and day >= FREE_CANCELLATION:
                    away = 0.27
                luck = r.random()
                status = (
                    "missed" if luck < away else "cancelled" if luck < away + off else "completed"
                )
                minute = 510 + int(570 * r.random())
                at = datetime(day.year, day.month, day.day, minute // 60, minute % 60, tzinfo=zone)
                wait = rating = None
                if status == "completed":
                    wait = 17 * (0.3 + 1.4 * r.random()) * (1.25 if through == "walk-in" else 1)
                    if clinic == 7 and day >= SHORT_OF_NURSES:
                        wait *= min(2.4, 1 + (day - SHORT_OF_NURSES).days / 40)
                    wait = round(wait)
                    if r.random() < 0.38:
                        rating = 5 - 0.5 * (wait > 25) - 0.9 * (wait > 40) - 1.5 * r.random() ** 2.5
                        rating = max(1, min(5, whole(r, rating)))
                visits.append(
                    (number, at, clinic, p.id, patient, through, first, status, wait, rating)
                )
                if status != "completed":
                    continue
                payers = {"public insurance": 34, "private insurance": 28, "patient": 38}
                if kind == "dentistry":
                    payers = {"public insurance": 8, "private insurance": 30, "patient": 62}
                payer = "employer" if through == "company" else pick(r, payers)
                items = {"consultation": fee} if fee else {}
                items |= {k: money for k, (often, money) in rest.items() if r.random() < often}
                total = 0.0
                for category, money in items.items():
                    amount = money * (1 + 0.03 * years(day)) * about(r, 0.5)
                    cost = amount * COST[category]
                    # Story: drug prices are cut by a fifth in April 2026. Costs fall less.
                    if category == "drugs" and day >= CUT:
                        amount, cost = amount * 0.8, cost * 0.93
                    total += amount
                    charges.append(
                        (len(charges) + 1, day, clinic, p.id, patient, category, payer,
                         round(amount, 2), round(cost, 2))
                    )  # fmt: skip
                if "insurance" in payer and total:
                    claims.append(_claim(len(claims) + 1, r, day, clinic, payer, total, last))
    return schedules, visits, charges, claims, patients


def _claim(number: int, r, day: date, clinic: int, payer: str, total: float, last: date) -> tuple:
    insurer = "Public insurance"
    if payer == "private insurance":
        insurer = pick(r, {k: v[0] for k, v in INSURERS.items() if k != insurer})
    _, refused, length = INSURERS[insurer]
    reasons = {"not covered": 40, "missing papers": 30, "limit reached": 30}
    # Story: Linden Health refuses many claims from August 2026, because of missing papers.
    if insurer == "Linden Health" and day >= MISSING_PAPERS:
        refused, length = 0.21, 64
        reasons["missing papers"] = 420
    decided = day + timedelta(days=int(length * (0.6 + 0.8 * r.random())))
    no = r.random() < refused
    reason = pick(r, reasons)
    amount = round(total * 0.86, 2)  # patients pay the rest
    if decided > last:
        return number, day, clinic, insurer, amount, "waiting", None, None
    result = ("refused", reason) if no else ("paid", None)
    return number, day, clinic, insurer, amount, *result, decided


def _open_claims(claims: list, last: date) -> list[tuple]:
    out = []
    for day in company.moments(last):
        sums: dict[tuple, float] = defaultdict(float)
        for _, sent, clinic, insurer, amount, _, _, decided in claims:
            if sent > day:
                break
            if decided is None or decided > day:
                old = (day - sent).days
                age = (
                    "up to 30 days" if old <= 30 else "31-60 days" if old <= 60 else "over 60 days"
                )
                sums[clinic, insurer, age] += amount
        out += [(day, *key, round(amount, 2)) for key, amount in sorted(sums.items())]
    return out


def _books(charges, claims, payroll, people, last: date) -> tuple[list, list]:
    """What was earned and spent each month, and what had been planned."""
    actual: dict[tuple, float] = defaultdict(float)
    budget: dict[tuple, float] = defaultdict(float)
    ends = company.closed(last)
    end = company.month_end(FIRST)
    for _, day, clinic, _, _, category, _, amount, cost in charges:
        if day > end:
            end = company.month_end(day)
        actual[end, 6002 if category == "drugs" else 6001, 3 * clinic - 2] += amount
        actual[end, 6401, 3 * clinic - 2] += cost
    for _, _, clinic, _, amount, status, _, decided in claims:
        if status == "refused":
            actual[company.month_end(decided), 6403, 3 * clinic - 2] += amount
    where = {p.id: p.department for p in people}
    medical = {p.id: p.job in ("doctor", "nurse") for p in people}
    for person, end, _, _, _, base, extra, bonus, social in payroll:
        account = 6402 if medical[person] else 6601
        actual[end, account, where[person]] += base + extra + bonus + social
    for end in ends:
        month = end.replace(day=1)
        workdays = sum(works(d, 7) for d in company.days(month, end))
        for clinic, _, _, _, seats_there in CLINICS[:8]:
            if clinic == 8 and month < OPENING:
                continue
            seats_there = seats_there | ({"orthopedics": 2} if clinic == 1 else {})
            services = drugs = spent = 0.0
            for kind, doctors in seats_there.items():
                slots, booked, fee, rest = SPECIALTIES[kind]
                visits = doctors * 5 / 7 * workdays * slots * booked * 0.89
                visits *= demand(1, kind, month) * (0.62 if clinic == 8 else 1)
                services += visits * fee
                for category, (often, money) in rest.items():
                    spent += visits * often * money * COST[category]
                    if category == "drugs":
                        drugs += visits * often * money
                    else:
                        services += visits * often * money
            budget[end, 6001, 3 * clinic - 2] = services * 1.03
            budget[end, 6002, 3 * clinic - 2] = drugs * 1.03
            budget[end, 6401, 3 * clinic - 2] = spent * 1.02
            budget[end, 6403, 3 * clinic - 2] = services * 0.016
        raises = 1.05 ** max(0, end.year - 2025 + (end.month >= 4))
        bonus = {3: 0.6, 6: 0.6, 9: 0.6, 12: 1.5}.get(end.month, 0)
        for team in teams():
            size = 13 if team.department == 20 else team.size(min(month, date(2026, 5, 1)))
            account = 6402 if team.job in ("doctor", "nurse") else 6601
            budget[end, account, team.department] += (
                size * team.pay * 1.06 * raises * (1.33 + bonus)
            )
        fixed = {(6602, 3 * c): rent for c, rent in RENT.items()}
        fixed |= {(6604, 3 * c - 2): 46_000 for c in RENT}
        fixed |= {(6603, 29): 190_000, (6605, 27): 95_000, (6606, 28): 42_000, (6701, 26): 38_000}
        for (account, department), amount in fixed.items():
            if department in (22, 24) and month < OPENING:
                continue
            budget[end, account, department] = amount * (1 + 0.03 * years(end))
            real = budget[end, account, department] * about(
                rng("book", end, account, department), 0.08
            )
            # Story: advertising the new clinic costs twice what was planned.
            if account == 6603 and date(2026, 2, 1) <= end <= date(2026, 9, 30):
                real *= 2.1
            actual[end, account, department] = real
    closed = set(ends)
    return (
        [(*k, round(v, 2)) for k, v in sorted(actual.items()) if k[0] in closed],
        [(*k, round(v, -2)) for k, v in sorted(budget.items()) if v],
    )


def _cash(charges, claims, ledger, last: date) -> list[tuple]:
    moved: dict[date, float] = defaultdict(float)
    for end, account, _, amount in ledger:
        if account != 6403:
            moved[end] += amount if account in (6001, 6002) else -amount
    # Insurers pay later, or not at all.
    for _, day, _, _, amount, status, _, decided in claims:
        moved[company.month_end(day)] -= amount
        if status == "paid":
            moved[company.month_end(decided)] += amount
    out, total = [], 34_000_000.0
    for end in company.closed(last):
        total += moved[end]
        for bank, part in (("Operating account", 0.46), ("Payroll account", 0.14),
                           ("Deposits", 0.40)):  # fmt: skip
            out.append((end, bank, round(total * part, 2)))
    return out
