"""A made-up maker of planning software that rents it out to companies all over the world.

Deals become customers, customers grow, shrink or leave, and that decides what is invoiced.
Things worth finding are marked "Story". README.md lists them.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import company
from company import FIRST, Person, Team, about, pick, rng, whole, years

SCHEMA = "software"
LOGINS = ("metriglot_all", "metriglot_europe")
EXAMPLES = 1  # raise it to replace the example dashboards of existing demos
FORMER: list[str] = []

# Tables whose rows are protected. metriglot_all sees everything, the team in Europe its customers.
FACTS = ("opportunities closed_deals quotas subscriptions mrr_changes invoices tickets cloud_costs"
         " ledger budgets cash staff hires exits payroll").split()  # fmt: skip
_OURS = "customer_id IN (SELECT id FROM customers WHERE region_id = 3)"
RULES = {
    "metriglot_europe": {
        **dict.fromkeys(("subscriptions", "mrr_changes", "invoices", "tickets"), _OURS),
        "opportunities": "region_id = 3",
        "closed_deals": "opportunity_id IN (SELECT id FROM opportunities WHERE region_id = 3)",
        "quotas": "rep_id IN (SELECT id FROM reps WHERE team = 'Europe')",
    }
}

REGIONS = {  # name, currency, new opportunities a day, customers at the start, time zone
    1: ("China", "CNY", 1.7, 230, "Asia/Shanghai"),
    2: ("Asia Pacific", "USD", 0.9, 110, "Asia/Singapore"),
    3: ("Europe", "EUR", 0.9, 80, "Europe/Berlin"),
    4: ("Americas", "USD", 1.4, 110, "America/Chicago"),
}
RATES = {"CNY": 1.0, "USD": 7.1, "EUR": 7.8}
OFFICES = {1: ("Shanghai", "CN"), 2: ("Singapore", "SG"), 3: ("Munich", "DE"), 4: ("Austin", "US")}
DEPARTMENTS = [  # each is also a cost centre
    (1, "Engineering", 1), (2, "Product", 1), (3, "Sales", 1), (4, "Marketing", 1),
    (5, "Finance and administration", 1), (6, "Human resources", 1), (7, "Support", 1),
    (8, "Customer success", 1), (9, "Sales", 2), (10, "Support", 2), (11, "Sales", 3),
    (12, "Support", 3), (13, "Engineering", 3), (14, "Sales", 4), (15, "Support", 4),
    (16, "Marketing", 4),
]  # fmt: skip
SALES = {3: 1, 9: 2, 11: 3, 14: 4}  # department: region
SUPPORT = {1: 7, 2: 10, 3: 12, 4: 15}  # region: department
SEGMENTS = {"small": (3_200, 60), "mid-size": (15_000, 32), "enterprise": (78_000, 8)}
PLANS = {"Basic": 60, "Pro": 140, "Enterprise": 220}  # CNY for a seat and month
INDUSTRIES = {"retail": 22, "logistics": 18, "manufacturing": 24, "services": 20, "healthcare": 8,
              "education": 8}  # fmt: skip
SOURCES = {"website": 40, "outbound": 26, "partner": 12, "event": 12, "referral": 10}
WINS = {"website": 0.27, "outbound": 0.13, "partner": 0.30, "event": 0.19, "referral": 0.38}
FIRST_WORDS = ("Amber Birch Cedar Copper Coral Crimson Delta Ember Falcon Golden Granite Harbor"
               " Indigo Iron Ivory Juniper Lunar Maple Marble Meadow Midnight Misty Northern Oak"
               " Ocean Olive Orchard Pebble Pine Prairie Quartz River Saffron Scarlet Silver Solar"
               " Summit Velvet Willow Winter").split()  # fmt: skip
SECOND_WORDS = ("Bakery Books Bridge Cargo Clinic Craft Dairy Depot Design Energy Farms Foods"
                " Freight Garden Goods Holding Hotels House Industries Kitchen Lab Learning Lines"
                " Logistics Market Media Metals Motors Outfitters Paper Parts Partners Pharma"
                " Printing School Services Stores Studio Systems Textiles Tools Trading Travel"
                " Works").split()  # fmt: skip
PEOPLE = {
    1: ("Lin Zhao Chen Xu He Deng Tang Shen Luo Pan", "Wei Jing Hao Yan Lei Min Bo Ting Rui Fang"),
    2: ("Tan Lim Nair Santos Pham Wong", "Aisha Daniel Mei Ravi Linh Marco"),
    3: ("Keller Novak Rossi Dubois Lindberg Vogel", "Anna Jonas Giulia Luc Elsa Petr"),
    4: ("Carter Diaz Morgan Reyes Brooks Silva Turner Quinn", "Alex Maria Sam Jordan Casey Luis"),
}
SERVICES = {"Computing": 330_000, "Storage": 120_000, "Network": 70_000, "AI models": 60_000}
ACCOUNTS = {
    6001: ("Subscriptions", "revenue"),
    6401: ("Cloud services", "cost_of_sales"),
    6402: ("AI models", "cost_of_sales"),
    6403: ("Salaries of support", "cost_of_sales"),
    6601: ("Salaries", "operating_expense"),
    6602: ("Online advertising", "operating_expense"),
    6603: ("Partner commissions", "operating_expense"),
    6604: ("Travel and events", "operating_expense"),
    6605: ("Software licences", "operating_expense"),
    6606: ("Office rent", "operating_expense"),
    6607: ("Recruiting", "operating_expense"),
    6701: ("Bank fees and exchange", "financing"),
}
PRICE_RISE = date(2026, 7, 1)
AI_START = date(2026, 3, 1)
PARTNERS = date(2026, 4, 1)


def teams() -> list[Team]:
    def flat(n: float, rate: float = 0.0):
        return lambda day: n * (1 + rate * years(day))

    # Story: the sales team in Austin more than doubles in early 2026.
    def austin(day: date) -> float:
        return (
            8 if day < date(2026, 1, 31) else min(19, 8 + 4 * (day.month + 12 * (day.year - 2026)))
        )

    # Story: half of the support team in Singapore leaves in May and June 2026.
    crisis = (date(2026, 5, 1), date(2026, 6, 30))

    def singapore(day: date) -> float:
        return 14 if day < crisis[0] else 7

    def leaving(day: date) -> float:
        return 4.2 if crisis[0] <= day <= crisis[1] else 0.16

    def tired(day: date) -> dict:
        return {"workload": 120, "pay": 30} if day >= crisis[0] else {}

    def extra_hours(day: date) -> float:
        return 34 if day >= crisis[0] else 7

    return [
        Team(1, "software engineer", 32_000, flat(62, 0.12), lambda d: 0.12, women=0.24),
        Team(2, "product manager", 34_000, flat(11, 0.1), lambda d: 0.10),
        Team(3, "account executive", 21_000, flat(9), lambda d: 0.20),
        Team(9, "account executive", 27_000, flat(5), lambda d: 0.16),
        Team(11, "account executive", 38_000, flat(6), lambda d: 0.10),
        Team(14, "account executive", 45_000, austin, lambda d: 0.24),
        Team(4, "marketing specialist", 20_000, flat(9), women=0.62),
        Team(16, "marketing specialist", 41_000, flat(3), women=0.6),
        Team(5, "accountant", 19_000, flat(9), lambda d: 0.08, women=0.75),
        Team(6, "HR specialist", 18_000, flat(5, 0.2), women=0.8),
        Team(7, "support specialist", 13_500, flat(18, 0.15), lambda d: 0.17, women=0.55),
        Team(10, "support specialist", 17_500, singapore, leaving, tired, extra_hours, women=0.5),
        Team(12, "support specialist", 28_000, flat(7, 0.1), lambda d: 0.12),
        Team(15, "support specialist", 30_000, flat(8, 0.1), lambda d: 0.15),
        Team(8, "customer success manager", 22_000, flat(12, 0.1), lambda d: 0.12, women=0.6),
        Team(13, "software engineer", 44_000, flat(10, 0.2), lambda d: 0.08, women=0.25),
    ]


def name_of(number: int) -> str:
    n = number * 397 % (len(FIRST_WORDS) * len(SECOND_WORDS))
    return f"{FIRST_WORDS[n % len(FIRST_WORDS)]} {SECOND_WORDS[n // len(FIRST_WORDS)]}"


class Customer:
    def __init__(self, id: int, region: int, segment: str, source: str, start: date, mrr=None):
        r = rng("customer", id)
        self.id, self.region, self.segment, self.source = id, region, segment, source
        self.start, self.end, self.end_reason = start, None, None
        self.industry = pick(r, INDUSTRIES)
        chances = {
            "small": {"Basic": 74, "Pro": 26},
            "mid-size": {"Basic": 12, "Pro": 76, "Enterprise": 12},
            "enterprise": {"Pro": 14, "Enterprise": 86},
        }
        self.plan = pick(r, chances[segment])
        self.mrr = mrr or SEGMENTS[segment][0] * about(r, 0.7)  # in CNY
        self.seats = max(3, round(self.mrr / PLANS[self.plan]))
        self.used = 0.56 + 0.3 * r.random()  # the share of seats in use
        self.currency = REGIONS[region][1]


def sell(people: list[Person], last: date):
    """Opportunities: id, day, region, segment, source, rep, value of a year, end, won, reason."""
    sellers = defaultdict(list)
    for p in people:
        if p.job == "account executive":
            sellers[SALES[p.department]].append(p)
    number = 0
    for day in company.days(FIRST - timedelta(days=130), last):
        if day.isoweekday() > 5:
            continue
        for region, (_, _, often, *_) in REGIONS.items():
            r = rng("deals", day, region)
            sources = dict(SOURCES)
            often *= 1 + 0.12 * years(day)
            # Story: partners bring many good deals in Europe from April 2026.
            if region == 3 and day >= PARTNERS:
                sources["partner"] = 105
                often *= 1.9
            for _ in range(whole(r, often)):
                number += 1
                source = pick(r, sources)
                segment = pick(r, {k: v[1] for k, v in SEGMENTS.items()})
                there = [p for p in sellers[region] if p.there(max(day, FIRST))]
                rep = there[int(len(there) * r.random())]
                value = SEGMENTS[segment][0] * 12 * about(r, 0.7)
                length = {"small": 24, "mid-size": 52, "enterprise": 96}[segment]
                end = day + timedelta(days=int(length * about(r, 0.6)))
                while end.isoweekday() > 5:
                    end += timedelta(days=1)
                chance = (
                    WINS[source] * {"small": 1.15, "mid-size": 0.95, "enterprise": 0.75}[segment]
                )
                if region == 3 and source == "partner" and day >= PARTNERS:
                    chance = 0.40
                # New people sell less in their first half year.
                if (day - rep.hired_on).days < 180:
                    chance *= 0.45
                won = r.random() < chance
                why = {"price": 34, "competitor": 27, "no decision": 25, "missing features": 14}
                reason = None if won else pick(r, why)
                if end >= FIRST:
                    money = round(value, -2)
                    yield number, day, region, segment, source, rep.id, money, end, won, reason


def live(customers: list[Customer], last: date):
    """What happens to subscriptions. Yields each change, and the levels at the end of a month."""
    moments = set(company.moments(last))
    changes, levels = [], []
    arriving = defaultdict(list)
    for c in customers:
        arriving[c.start.replace(day=1) if c.start >= FIRST else FIRST].append(c)
    active: list[Customer] = []
    for month in company.months(last):
        end = company.month_end(month)
        # Each customer decides once a month whether something changes, and on which day.
        for c in active:
            r = rng("life", c.id, month)
            day = month + timedelta(days=int(end.day * r.random()))
            if day > last:
                continue
            # Story: Basic costs a fifth more from July 2026, and many small customers leave.
            if month == PRICE_RISE and c.plan == "Basic":
                changes.append((month, c.id, "expansion", "price increase", c.mrr * 0.2))
                c.mrr *= 1.2
            leave = {"small": 0.021, "mid-size": 0.010, "enterprise": 0.004}[c.segment]
            why = {"missing features": 26, "competitor": 28, "price": 18, "closed business": 16,
                   "support": 8}  # fmt: skip
            if c.plan == "Basic" and month > PRICE_RISE:
                leave *= 2.5
                why["price"] = 190
            # Story: slow support in Asia Pacific costs customers from July 2026.
            if c.region == 2 and month >= date(2026, 7, 1):
                leave += 0.019
                why["support"] = 150
            luck = r.random()
            if luck < leave:
                changes.append((day, c.id, "churn", pick(r, why), -c.mrr))
                c.end = day
            elif luck < leave + 0.045:
                more = c.mrr * (0.08 + 0.22 * r.random())
                changes.append((day, c.id, "expansion", "more seats", more))
                c.seats = round(c.seats * (1 + more / c.mrr))
                c.mrr += more
            elif luck < leave + 0.060:
                less = c.mrr * (0.08 + 0.2 * r.random())
                changes.append((day, c.id, "contraction", "fewer seats", -less))
                c.seats = max(3, round(c.seats * (1 - less / c.mrr)))
                c.mrr -= less
            # Story: larger customers buy the AI assistant, but it costs more than it brings.
            elif month >= AI_START and c.segment != "small" and luck > 0.972:
                more = c.mrr * 0.10
                changes.append((day, c.id, "expansion", "AI assistant", more))
                c.mrr += more
        for c in arriving[month]:
            if c.start >= FIRST:
                changes.append((c.start, c.id, "new", None, c.mrr))
            active.append(c)
        active = [c for c in active if c.end is None]
        day = min(end, last)
        if day in moments:
            for c in active:
                r = rng("use", c.id, day)
                used = min(c.seats, round(c.seats * c.used * about(r, 0.12)))
                rate = RATES[c.currency]
                levels.append((day, c.id, c.plan, c.seats, used, c.currency,
                               round(c.mrr / rate, 2), round(c.mrr, 2)))  # fmt: skip
    changes.sort(key=lambda x: (x[0], x[1]))
    return [(n, *x[:4], round(x[4], 2)) for n, x in enumerate(changes, 1)], levels


def tables(last: date) -> dict[str, tuple[str, list | object]]:
    people = company.staff(teams(), last)
    deals = list(sell(people, last))
    customers = []
    for region, (_, _, _, count, _) in REGIONS.items():
        for n in range(count):
            id = region * 1000 + n
            r = rng("old", id)
            segment = pick(r, {k: v[1] for k, v in SEGMENTS.items()})
            start = FIRST - timedelta(days=30 + int(1700 * r.random()))
            customers.append(Customer(id, region, segment, pick(r, SOURCES), start))
    for number, _, region, segment, source, _, value, end, won, _ in deals:
        if won and end <= last:
            customers.append(Customer(10_000 + number, region, segment, source, end, value / 12))
    changes, levels = live(customers, last)
    invoices = list(_invoices(levels, last))
    clouds = [
        (end, service, round(amount / RATES["USD"], 2), round(amount, 2))
        for end in company.closed(last)
        for service, amount in _cloud(end)
    ]
    staff = company.staff_tables(people, last)
    payroll = list(staff["payroll"][1])
    staff["payroll"] = (staff["payroll"][0], payroll)
    ledger, budgets = _books(invoices, clouds, payroll, people, deals, last)
    names = {}
    for p in people:
        if p.job == "account executive":
            region = SALES[p.department]
            family, given = (x.split() for x in PEOPLE[region])
            n = p.id % 10_000 - 1
            a, b = n % len(family), n // len(family)
            names[p.id] = f"{given[(a + b) % len(given)]} {family[a]}"
    return {
        "regions": ("id, name", [(n, x[0]) for n, x in REGIONS.items()]),
        "offices": ("id, name, country", [(n, *x) for n, x in OFFICES.items()]),
        "departments": ("id, name, office_id", DEPARTMENTS),
        "accounts": ("id, name, kind", [(n, *a) for n, a in ACCOUNTS.items()]),
        "reps": (
            "id, name, team, hired_on",
            [
                (p.id, names[p.id], REGIONS[SALES[p.department]][0], p.hired_on)
                for p in people
                if p.id in names
            ],
        ),
        "customers": (
            "id, name, region_id, segment, industry, source, started_on",
            [
                (c.id, name_of(n), c.region, c.segment, c.industry, c.source, c.start)
                for n, c in enumerate(sorted(customers, key=lambda c: (c.id >= 10_000, c.id)))
            ],
        ),
        "opportunities": (
            "id, created_on, region_id, segment, source, rep_id, value_cny, stage",
            [(*d[:7], "open" if d[7] > last else "won" if d[8] else "lost") for d in deals],
        ),
        "closed_deals": (
            "opportunity_id, closed_on, result, reason, value_cny, days_open",
            [
                (d[0], d[7], "won" if d[8] else "lost", d[9], d[6], (d[7] - d[1]).days)
                for d in deals
                if d[7] <= last
            ],
        ),
        "quotas": (
            "rep_id, month_on, value_cny",
            [
                (p.id, end, 190_000 if SALES[p.department] in (1, 2) else 300_000)
                for end in company.closed(last)
                for p in people
                if p.id in names and p.there(end) and (end - p.hired_on).days > 90
            ],
        ),
        "subscriptions": (
            "as_of, customer_id, plan, seats, active_users, currency, mrr, mrr_cny",
            levels,
        ),
        "mrr_changes": ("id, changed_on, customer_id, kind, reason, amount_cny", changes),
        "invoices": (
            "id, invoiced_on, customer_id, currency, amount, amount_cny, due_on, paid_on, status",
            invoices,
        ),
        "tickets": (
            "id, opened_at, customer_id, topic, priority, response_minutes, solve_minutes,"
            " satisfaction",
            _tickets(customers, last),
        ),
        "cloud_costs": ("billed_on, service, amount_usd, amount_cny", clouds),
        "ledger": ("posted_on, account_id, department_id, amount_cny", ledger),
        "budgets": ("budget_on, account_id, department_id, amount_cny", budgets),
        "cash": ("as_of, bank, amount_cny", _cash(invoices, ledger, last)),
        **staff,
    }


def _invoices(levels: list, last: date):
    """At the end of each month, for that month."""
    number = 0
    ends = set(company.closed(last))
    for day, customer, _, _, _, currency, mrr, mrr_cny in levels:
        if day not in ends:
            continue
        number += 1
        r = rng("paid", customer, day)
        due = day + timedelta(days=30)
        paid = due + timedelta(days=int(-22 + 40 * r.random() ** 1.6))
        if r.random() < 0.012:
            paid += timedelta(days=90)
        if paid <= last:
            status = "paid"
        else:
            paid, status = None, "overdue" if due < last else "open"
        yield number, day, customer, currency, mrr, mrr_cny, due, paid, status


def _cloud(end: date):
    for service, amount in SERVICES.items():
        amount *= (1 + 0.24 * years(end)) * about(rng("cloud", service, end), 0.06)
        if service == "AI models" and end >= AI_START:
            amount *= min(22, 4 + 2.4 * ((end.year - 2026) * 12 + end.month - 3))
        yield service, amount


def _tickets(customers: list[Customer], last: date):
    number = 0
    for day in company.days(FIRST, last):
        r = rng("tickets", day)
        weekend = day.isoweekday() > 5
        for c in customers:
            if c.start > day or (c.end and c.end <= day):
                continue
            often = {"small": 0.022, "mid-size": 0.045, "enterprise": 0.12}[c.segment]
            topics = {"how to": 38, "error": 26, "invoice": 12, "access": 14, "wish": 10}
            if c.plan == "Basic" and PRICE_RISE <= day < date(2026, 9, 1):
                topics["invoice"] = 45
                often *= 1.4
            if r.random() > often * (0.35 if weekend else 1.2):
                continue
            number += 1
            topic = pick(r, topics)
            priority = pick(r, {"normal": 70, "high": 22, "urgent": 8})
            minutes = {"normal": 150, "high": 75, "urgent": 28}[priority] * (1.5 if weekend else 1)
            if c.region == 2 and day >= date(2026, 5, 20):
                minutes *= min(4.2, 1 + (day - date(2026, 5, 20)).days / 15)
            minutes *= 0.3 + 1.4 * r.random()
            solve = minutes + {"how to": 160, "error": 900, "invoice": 240, "access": 120,
                               "wish": 700}[topic] * (0.3 + 1.4 * r.random())  # fmt: skip
            happy = None
            if r.random() < 0.46:
                happy = (
                    4.75 - 0.55 * (minutes > 240) - 0.9 * (minutes > 480) - 1.6 * r.random() ** 2
                )
                happy = max(1, min(5, whole(r, happy)))
            hour = int(9 * 60 + 9 * 60 * (r.random() + r.random()) / 2)
            zone = ZoneInfo(REGIONS[c.region][4])
            at = datetime(day.year, day.month, day.day, hour // 60, hour % 60, tzinfo=zone)
            yield number, at, c.id, topic, priority, round(minutes), round(solve), happy


def _books(invoices, clouds, payroll, people, deals, last: date) -> tuple[list, list]:
    """What was earned and spent each month, and what had been planned."""
    actual: dict[tuple, float] = defaultdict(float)
    budget: dict[tuple, float] = defaultdict(float)
    ends = company.closed(last)
    region_of = {v: k for k, v in SALES.items()}  # region: sales department
    for _, day, customer, _, _, amount, *_ in invoices:
        region = customer // 1000 if customer < 10_000 else None
        actual[day, 6001, region_of.get(region, 0)] += amount
    # Customers won since the start: their region comes from the deal.
    won = {10_000 + d[0]: d[2] for d in deals}
    for _, day, customer, _, _, amount, *_ in invoices:
        if customer >= 10_000:
            actual[day, 6001, 0] -= amount
            actual[day, 6001, region_of[won[customer]]] += amount
    for end in ends:
        actual.pop((end, 6001, 0), None)
    for end, service, _, amount in clouds:
        actual[end, 6402 if service == "AI models" else 6401, 1] += amount
    where = {p.id: p.department for p in people}
    for person, end, _, _, _, base, extra, bonus, social in payroll:
        account = 6403 if where[person] in SUPPORT.values() else 6601
        actual[end, account, where[person]] += base + extra + bonus + social
    for p in people:
        if p.hired_on >= FIRST:
            fee = {"agency": 62_000, "job board": 9_000, "referral": 8_000}.get(p.source, 2_000)
            actual[company.month_end(p.hired_on), 6607, 6] += fee
    for _, _, region, _, source, _, value, end, is_won, _ in deals:
        if is_won and source == "partner" and end <= last:
            actual[company.month_end(end), 6603, region_of[region]] += value * 0.15
    shares = {1: 0.39, 2: 0.20, 3: 0.17, 4: 0.24}
    for end in ends:
        month = end.replace(day=1)
        for region, part in shares.items():
            budget[end, 6001, region_of[region]] = 7_900_000 * part * 1.029 ** (years(month) * 12)
            budget[end, 6603, region_of[region]] = 12_000 * (1 + years(end))
        budget[end, 6401, 1] = 525_000 * (1 + 0.22 * years(end))
        budget[end, 6402, 1] = 65_000 if end < AI_START else 390_000
        raises = 1.05 ** max(0, end.year - 2025 + (end.month >= 4))
        bonus = {3: 0.6, 6: 0.6, 9: 0.6, 12: 1.5}.get(end.month, 0)
        for team in teams():
            size = 14 if team.department == 10 else team.size(month)
            account = 6403 if team.department in SUPPORT.values() else 6601
            wages = size * team.pay * 1.07 * raises * (1.31 + bonus)
            budget[end, account, team.department] += wages
        budget[end, 6607, 6] = 95_000 if end < date(2026, 1, 1) else 130_000
        fixed = {
            (6602, 4): 330_000, (6602, 16): 210_000, (6604, 4): 160_000, (6605, 1): 190_000,
            (6606, 5): 420_000, (6701, 5): 45_000,
        }  # fmt: skip
        for (account, department), amount in fixed.items():
            budget[end, account, department] = amount * (1 + 0.05 * years(end))
            real = budget[end, account, department] * about(
                rng("book", end, account, department), 0.12
            )
            # Story: advertising in the Americas costs far more from May 2026.
            if (account, department) == (6602, 16) and end >= date(2026, 5, 1):
                real *= 1.7
            actual[end, account, department] = real
    closed = set(ends)
    return (
        [(*k, round(v, 2)) for k, v in sorted(actual.items()) if k[0] in closed],
        [(*k, round(v, -2)) for k, v in sorted(budget.items())],
    )


def _cash(invoices, ledger, last: date) -> list[tuple]:
    out, total = [], 128_000_000.0
    moved: dict[date, float] = defaultdict(float)
    for _, _, _, _, _, amount, _, paid, _ in invoices:
        if paid:
            moved[company.month_end(paid)] += amount
    for end, account, _, amount in ledger:
        if account != 6001:
            moved[end] -= amount
    for end in company.closed(last):
        total += moved[end] + (7_600_000 if end == company.month_end(FIRST) else 0)
        for bank, part in (("Operating account", 0.34), ("Payroll account", 0.11),
                           ("Deposits", 0.55)):  # fmt: skip
            out.append((end, bank, round(total * part, 2)))
    return out
