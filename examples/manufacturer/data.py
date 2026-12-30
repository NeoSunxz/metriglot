"""A made-up maker of parts for cars and appliances. Orders, production, stock and shipments follow
from each other day by day, so a late delivery has a cause that can be found.

Things worth finding are marked "Story". README.md lists them.
"""

from __future__ import annotations

import heapq
from collections import defaultdict
from datetime import date, timedelta
from functools import cache

import company
from company import DAY, FIRST, Team, about, pick, rng, whole, works, years

SCHEMA = "manufacturer"
LOGINS = ("metriglot_all", "metriglot_sales")
EXAMPLES = 1  # raise it to replace the example dashboards of existing demos
FORMER: list[str] = []
EARLY = FIRST - timedelta(days=150)  # earlier orders fill the books, but are not shown

WITHOUT_CHIPS = (date(2026, 9, 14), date(2027, 3, 1))

# Tables whose rows are protected. metriglot_all sees everything, the sales team only these.
FACTS = ("order_lines shipments production stoppages purchases stock receivables ledger budgets"
         " cash staff hires exits payroll").split()  # fmt: skip
RULES = {"metriglot_sales": dict.fromkeys(("order_lines", "shipments", "receivables"), "true")}

SITES = [
    (1, "Suzhou", "factory", "CN", "2012-05-10"),
    (2, "Chongqing", "factory", "CN", "2017-03-01"),
    (3, "Hai Phong", "factory", "VN", "2024-06-18"),
    (4, "Shanghai", "office", "CN", "2010-09-01"),
]
DEPARTMENTS = [  # each is also a cost centre
    *[(4 * s + n - 4, name, s) for s in (1, 2, 3)
      for n, name in enumerate(("Production", "Quality", "Maintenance", "Warehouse"), 1)],
    (13, "Sales", 4), (14, "Research and development", 4), (15, "Purchasing", 4),
    (16, "Finance and administration", 4), (17, "Human resources", 4), (18, "Marketing", 4),
]  # fmt: skip
LINES = [
    (1, "S1", 1), (2, "S2", 1), (3, "S3", 1), (4, "S4", 1),
    (5, "C1", 2), (6, "C2", 2), (7, "C3", 2), (8, "H1", 3), (9, "H2", 3),
]  # fmt: skip
PRODUCTS = {  # name, family, line, price, material, labour, overhead, copper in material, share
    1: ("Signal connector SC-12", "connectors", 1, 18, 6.8, 2.3, 2.2, 0.55, 30),
    2: ("Signal connector SC-24", "connectors", 1, 26, 10.2, 3.2, 3.0, 0.55, 22),
    3: ("Power connector PC-60", "connectors", 2, 58, 25.5, 6.4, 6.0, 0.70, 28),
    4: ("Charging connector CC-250", "connectors", 2, 320, 138, 34, 33, 0.65, 20),
    5: ("Temperature sensor TS-1", "sensors", 3, 42, 16.0, 5.0, 5.2, 0.10, 22),
    6: ("Pressure sensor PS-3", "sensors", 3, 96, 37.0, 11.0, 12.0, 0.08, 30),
    7: ("Position sensor XS-7", "sensors", 4, 135, 52.0, 15.0, 16.0, 0.08, 26),
    8: ("Battery sensor BS-2", "sensors", 4, 210, 82.0, 22.0, 25.0, 0.12, 22),
    9: ("Door harness DH-4", "harness", 5, 165, 82.0, 29.0, 14.0, 0.62, 22),
    10: ("Dashboard harness DB-9", "harness", 5, 480, 236, 86, 40, 0.62, 18),
    11: ("Battery harness BH-400", "harness", 6, 760, 390, 118, 60, 0.70, 26),
    12: ("Motor harness MH-2", "harness", 6, 390, 196, 62, 31, 0.68, 14),
    13: ("Appliance harness AH-1", "harness", 8, 48, 23.0, 6.8, 4.4, 0.60, 12),
    14: ("Lamp harness LH-3", "harness", 8, 72, 34.0, 9.6, 6.6, 0.60, 8),
    15: ("Control panel housing PH-5", "molded", 7, 36, 15.5, 5.2, 5.0, 0, 34),
    16: ("Fan housing FH-8", "molded", 7, 52, 22.5, 7.2, 7.4, 0, 30),
    17: ("Sensor housing SH-1", "molded", 9, 12, 4.8, 1.4, 1.7, 0, 14),
    18: ("Router shell RS-6", "molded", 9, 24, 10.0, 2.9, 3.3, 0, 22),
}
WANTED = {  # what an industry buys
    "cars": {"harness": 46, "sensors": 25, "connectors": 25, "molded": 4},
    "appliances": {"molded": 52, "harness": 22, "connectors": 18, "sensors": 8},
    "machinery": {"sensors": 46, "connectors": 44, "molded": 10},
    "telecom": {"connectors": 72, "molded": 28},
}
CUSTOMERS = [  # name, industry, region, days to pay, orders in CNY a day, value of an order line
    ("Xingyan Auto", "cars", "East China", 60, 300_000, 120_000),
    ("Beichen Electric Vehicles", "cars", "North China", 60, 190_000, 90_000),
    ("Yunling Motors", "cars", "Southwest China", 60, 150_000, 80_000),
    ("Hailan Bus", "cars", "South China", 90, 60_000, 50_000),
    ("Qiming Axle Systems", "cars", "Central China", 60, 55_000, 45_000),
    ("Rheintal Fahrzeugtechnik", "cars", "Europe", 60, 120_000, 90_000),
    ("Nordhavn Mobility", "cars", "Europe", 45, 55_000, 60_000),
    ("Siam Coachworks", "cars", "Southeast Asia", 45, 60_000, 50_000),
    ("Lantian Appliances", "appliances", "South China", 60, 130_000, 60_000),
    ("Wanjia Kitchen", "appliances", "South China", 60, 90_000, 45_000),
    ("Bingfeng Cooling", "appliances", "East China", 60, 80_000, 50_000),
    ("Jingya Fans", "appliances", "South China", 30, 35_000, 25_000),
    ("Xiaohe Home", "appliances", "East China", 30, 30_000, 25_000),
    ("Mekong Appliances", "appliances", "Southeast Asia", 45, 45_000, 40_000),
    ("Casa Bella Elettrodomestici", "appliances", "Europe", 60, 35_000, 40_000),
    ("Tiangong Machine Tools", "machinery", "Northeast China", 60, 70_000, 40_000),
    ("Hongtu Robotics", "machinery", "East China", 45, 85_000, 45_000),
    ("Zhongyuan Pumps", "machinery", "Central China", 60, 40_000, 25_000),
    ("Jinzhou Packaging Machines", "machinery", "North China", 30, 25_000, 20_000),
    ("Lufeng Elevators", "machinery", "South China", 90, 35_000, 30_000),
    ("Schwarzwald Automation", "machinery", "Europe", 45, 60_000, 45_000),
    ("Penang Precision", "machinery", "Southeast Asia", 45, 30_000, 25_000),
    ("Changqing Valves", "machinery", "Southwest China", 60, 22_000, 20_000),
    ("Yida Printing Machines", "machinery", "East China", 30, 18_000, 18_000),
    ("Tongda Networks", "telecom", "South China", 90, 75_000, 50_000),
    ("Guangsu Optical", "telecom", "Central China", 60, 45_000, 35_000),
    ("Xinqiao Base Stations", "telecom", "North China", 90, 40_000, 40_000),
    ("Hanoi Telecom Equipment", "telecom", "Southeast Asia", 45, 25_000, 30_000),
]
MATERIALS = {  # share of all material, suppliers with their share
    "copper": (0.44, {"Tonghe Copper": 64, "Dongshan Metals": 36}),
    "chips": (0.20, {"Jinghu Electronics": 70, "Formosa Sensing": 30}),
    "plastics": (0.20, {"Haisheng Polymers": 58, "Nanyang Resins": 42}),
    "terminals": (0.11, {"Yongxin Stamping": 60, "Dongshan Metals": 40}),
    "packaging": (0.05, {"Lvye Packaging": 100}),
}
SUPPLIERS = {  # days for a delivery, share on time, share rejected
    "Tonghe Copper": ("CN", 0.95, 0.004), "Dongshan Metals": ("CN", 0.92, 0.008),
    "Jinghu Electronics": ("CN", 0.94, 0.005), "Formosa Sensing": ("TW", 0.93, 0.004),
    "Haisheng Polymers": ("CN", 0.95, 0.006), "Nanyang Resins": ("VN", 0.90, 0.011),
    "Yongxin Stamping": ("CN", 0.93, 0.012), "Lvye Packaging": ("CN", 0.97, 0.003),
}  # fmt: skip
ACCOUNTS = {
    6001: ("Product sales", "revenue"),
    6401: ("Cost of goods sold", "cost_of_sales"),
    6402: ("Scrap", "cost_of_sales"),
    6403: ("Factory overtime", "cost_of_sales"),
    6601: ("Freight", "operating_expense"),
    6602: ("Trade fairs and advertising", "operating_expense"),
    6603: ("Travel", "operating_expense"),
    6604: ("Salaries of the offices", "operating_expense"),
    6605: ("Development materials", "operating_expense"),
    6606: ("Rent and energy of the offices", "operating_expense"),
    6607: ("Software and consulting", "operating_expense"),
    6701: ("Interest", "financing"),
}
OFFICES = range(13, 19)


def growth(customer: tuple, day: date, planned: bool = False) -> float:
    name, industry, region = customer[:3]
    rate = {"cars": 0.14, "appliances": 0.03, "machinery": 0.07, "telecom": 0.04}[industry]
    if region in ("Europe", "Southeast Asia"):
        rate += 0.10
    out = 1 + rate * years(day)
    season = {
        "cars": (0.90, 0.82, 1.0, 1.0, 1.0, 1.02, 0.96, 0.98, 1.06, 1.08, 1.10, 1.08),
        "appliances": (0.95, 0.88, 1.10, 1.16, 1.14, 1.04, 0.96, 0.92, 0.94, 0.95, 0.98, 0.98),
    }.get(industry, (0.94, 0.86, 1.03, 1.02, 1.02, 1.02, 1.0, 1.0, 1.02, 1.02, 1.04, 1.03))
    out *= season[day.month - 1]
    if not planned:
        # Story: the biggest customer orders far more from March 2026 ...
        if name == "Xingyan Auto" and day >= date(2026, 3, 1):
            out *= 1.35
        # Story: appliance makers buy much less from June 2026.
        if industry == "appliances" and day >= date(2026, 6, 1):
            out *= 0.68
    return out


def share(industry: str, product: int) -> float:
    """Which part of its money an industry spends on a product."""
    wanted, family = WANTED[industry], PRODUCTS[product][1]
    all_of_family = sum(p[8] for p in PRODUCTS.values() if p[1] == family)
    part = wanted.get(family, 0) / sum(wanted.values()) * PRODUCTS[product][8] / all_of_family
    return part


def site(product: int) -> int:
    return LINES[PRODUCTS[product][2] - 1][2]


@cache
def plan(product: int, month: date) -> float:
    """Units that the company expects to sell on an average day of orders, five a week."""
    money = sum(c[4] * growth(c, month, True) * share(c[1], product) for c in CUSTOMERS)
    return money / PRODUCTS[product][3]


def copper_price(day: date) -> float:
    """Story: copper gets a quarter more expensive between May and August 2026."""
    return 1 + 0.25 * min(1, max(0, (day - date(2026, 5, 1)).days / 100))


def unit_cost(product: int, day: date) -> float:
    material, labour, overhead, copper = PRODUCTS[product][4:8]
    return material * (1 + copper * (copper_price(day) - 1)) + labour + overhead


def teams() -> list[Team]:
    def flat(n: float, rate: float = 0.0):
        return lambda day: n * (1 + rate * years(day))

    troubled = date(2026, 6, 1)

    # Story: operators in Chongqing leave from June 2026, tired of overtime.
    def leaving(day: date) -> float:
        return 0.72 if day >= troubled else 0.20

    def tired(day: date) -> dict:
        return {"workload": 95, "pay": 40} if day >= troubled else {}

    def extra_hours(day: date) -> float:
        return 41 if day >= troubled else 15

    return [
        Team(1, "operator", 6900, flat(150, 0.03), lambda d: 0.18, overtime=lambda d: 14),
        Team(5, "operator", 5700, flat(136, 0.04), leaving, tired, extra_hours, women=0.55),
        Team(9, "operator", 3100, flat(74, 0.30), lambda d: 0.24, overtime=lambda d: 16, women=0.6),
        *(Team(1 + 4 * s, "shift supervisor", p, flat(n), lambda d: 0.07, overtime=lambda d: 10)
          for s, (p, n) in enumerate([(11500, 10), (9600, 9), (5200, 6)])),
        *(Team(2 + 4 * s, "quality inspector", p, flat(n, 0.05), women=0.6)
          for s, (p, n) in enumerate([(7800, 15), (6500, 13), (3600, 8)])),
        *(Team(3 + 4 * s, "maintenance technician", p, flat(n, 0.03), lambda d: 0.10, women=0.08)
          for s, (p, n) in enumerate([(9200, 13), (7800, 11), (4300, 8)])),
        *(Team(4 + 4 * s, "warehouse worker", p, flat(n, 0.05), women=0.3)
          for s, (p, n) in enumerate([(6400, 17), (5300, 15), (2900, 10)])),
        Team(13, "sales manager", 16500, flat(26, 0.06), lambda d: 0.16),
        Team(14, "engineer", 19500, flat(46, 0.14), lambda d: 0.11, women=0.25),
        Team(15, "buyer", 13000, flat(10), women=0.6),
        Team(16, "accountant", 12500, flat(12), lambda d: 0.08, women=0.75),
        Team(16, "administrator", 9500, flat(8), lambda d: 0.08, women=0.7),
        Team(17, "HR specialist", 12000, flat(8), women=0.8),
        Team(18, "marketing specialist", 13500, flat(6), women=0.6),
    ]  # fmt: skip


def orders(last: date):
    """number, day, customer, product, quantity, amount, promised."""
    number = 0
    for day in company.days(EARLY, last):
        if not works(day):
            continue
        r = rng("orders", day)
        for c, customer in enumerate(CUSTOMERS, 1):
            _, industry, _, _, money, line = customer
            chances = {p: share(industry, p) for p in PRODUCTS}
            for _ in range(whole(r, money * growth(customer, day) / line)):
                number += 1
                product = pick(r, chances)
                price = PRODUCTS[product][3] * about(r, 0.05)
                quantity = max(20, round(line * about(r, 0.8) / price / 20) * 20)
                promised = day + timedelta(days=16 + int(18 * r.random()))
                while not works(promised, 6):
                    promised += DAY
                yield number, day, c, product, quantity, round(quantity * price, 2), promised


def stoppages(r, line: tuple, day: date, night: bool):
    number, _, place = line
    chances = {  # how often in a shift, and for how many minutes
        "changeover": (0.55, 38),
        "breakdown": (0.16 if place != 3 else 0.24, 62),
        "missing material": (0.05, 45),
        "quality check": (0.08, 30),
    }
    # Story: from the middle of September 2026 the sensor lines wait for chips.
    if number in (3, 4) and WITHOUT_CHIPS[0] <= day < WITHOUT_CHIPS[1]:
        chances["missing material"] = (0.92, 250)
    if number == 6 and day >= date(2026, 8, 1):
        chances["quality check"] = (0.45, 48)
    for reason, (often, minutes) in chances.items():
        if r.random() < often:
            yield reason, max(5, round(minutes * about(r, 0.6)))


def quality(line: tuple, day: date, night: bool) -> tuple[float, float]:
    """How fast a line runs compared with its ideal, and the share of scrap."""
    speed, scrap = 0.91 - 0.03 * night, 0.021 + 0.004 * night
    if line[2] == 3:
        # Story: Hai Phong is new and learns until the middle of 2026.
        learned = min(1, years(day) / 1.5) if day > FIRST else 0
        speed -= 0.17 * (1 - learned)
        scrap += 0.034 * (1 - learned)
    # Story: line C2 in Chongqing produces scrap from August 2026, most of all at night.
    if line[0] == 6 and day >= date(2026, 8, 1):
        scrap = 0.105 if night else 0.044
    return speed, scrap


def tables(last: date) -> dict[str, tuple[str, list | object]]:
    people = company.staff(teams(), last)
    waiting: list = []  # orders by the day they should leave
    all_orders = list(orders(last))
    coming = defaultdict(list)
    for o in all_orders:
        coming[o[1]].append(o)
    stock = {p: plan(p, EARLY) * 16 for p in PRODUCTS}
    owed = dict.fromkeys(PRODUCTS, 0.0)
    production, stops, shipments, levels = [], [], [], []
    shipped_on: dict[int, date] = {}
    recorded = set(company.moments(last))

    for day in company.days(EARLY, last):
        month = day.replace(day=1)
        for o in coming[day]:
            r = rng("ready", o[0])
            late = 1 + int(6 * r.random()) if r.random() < 0.035 else -int(4 * r.random())
            heapq.heappush(waiting, (o[6] + timedelta(days=late), o[0], o))
            owed[o[3]] += o[4]
        if works(day, 6):
            for line in LINES:
                made = [p for p, x in PRODUCTS.items() if x[2] == line[0]]
                for night in (False, True):
                    r = rng("shift", day, line[0], night)
                    # The product that runs out first. Two shifts on six days serve five days.
                    cover = {p: (stock[p] - owed[p] * 0.5) / plan(p, month) for p in made}
                    p = min(made, key=cover.get)
                    need = sum(plan(q, month) * PRODUCTS[q][3] for q in made) / PRODUCTS[p][3]
                    ideal = need * 5 / 12 / 0.73 / 480  # units a minute
                    planned = 480 * min(1.08, max(0.6, 1 + (6 - cover[p]) * 0.02))
                    # Story: nobody slows down the lines for housings when orders fall.
                    if PRODUCTS[p][1] == "molded" and day >= date(2026, 6, 1):
                        planned = 480
                    planned = round(planned)
                    lost = 0
                    for reason, minutes in stoppages(r, line, day, night):
                        minutes = min(minutes, planned - 60 - lost)
                        if minutes > 0:
                            lost += minutes
                            stops.append(
                                (line[0], day, "night" if night else "day", reason, minutes)
                            )
                    speed, scrap = quality(line, day, night)
                    total = (planned - lost) * ideal * speed * about(r, 0.06)
                    bad = round(total * scrap * about(r, 0.5))
                    good = round(total) - bad
                    stock[p] += good
                    production.append(
                        (line[0], p, day, "night" if night else "day", planned, lost,
                         round(good / ideal), good, bad, round(bad * unit_cost(p, day), 2))
                    )  # fmt: skip
            kept = []
            while waiting and waiting[0][0] <= day:
                ready, number, o = heapq.heappop(waiting)
                product, quantity = o[3], o[4]
                if stock[product] < quantity:
                    kept.append((ready, number, o))
                    continue
                stock[product] -= quantity
                owed[product] -= quantity
                shipped_on[number] = day
                cost = round(quantity * unit_cost(product, day), 2)
                late = max(0, (day - o[6]).days)
                shipments.append(
                    (
                        number,
                        day,
                        o[2],
                        product,
                        site(product),
                        quantity,
                        o[5],
                        cost,
                        late == 0,
                        late,
                    )
                )
            for item in kept:
                heapq.heappush(waiting, item)
        if day in recorded:
            for p, units in stock.items():
                value = round(units * unit_cost(p, day), 2)
                levels.append(
                    (day, site(p), "finished goods", PRODUCTS[p][0], p, round(units), value)
                )
            for m, (part, _) in MATERIALS.items():
                for place in (1, 2, 3):
                    spent = sum(
                        plan(p, month) * PRODUCTS[p][4]
                        for p, x in PRODUCTS.items()
                        if site(p) == place
                    )
                    r = rng("material", m, place, day)
                    value = spent * part * 17 * about(r, 0.15)
                    if m == "copper":
                        value *= copper_price(day)
                    if m == "chips" and WITHOUT_CHIPS[0] <= day < WITHOUT_CHIPS[1]:
                        value *= 0.3
                    levels.append((day, place, "material", m, None, None, round(value, 2)))

    purchases = list(_purchases(last))
    receivables, received = _receivables(shipments, last)
    staff = company.staff_tables(people, last)
    payroll = list(staff["payroll"][1])
    staff["payroll"] = (staff["payroll"][0], payroll)
    ledger, budgets = _books(shipments, production, payroll, people, last)
    return {
        "sites": ("id, name, kind, country, opened_on", SITES),
        "departments": ("id, name, site_id", DEPARTMENTS),
        "lines": ("id, name, site_id", LINES),
        "products": (
            "id, name, family, list_price_cny",
            [(p, x[0], x[1], x[3]) for p, x in PRODUCTS.items()],
        ),
        "customers": (
            "id, name, industry, region, payment_days",
            [(n, *c[:4]) for n, c in enumerate(CUSTOMERS, 1)],
        ),
        "suppliers": (
            "id, name, country",
            [(n, name, x[0]) for n, (name, x) in enumerate(SUPPLIERS.items(), 1)],
        ),
        "accounts": ("id, name, kind", [(n, *a) for n, a in ACCOUNTS.items()]),
        "order_lines": (
            "id, ordered_on, customer_id, product_id, site_id, quantity, amount_cny, promised_on,"
            " status",
            [
                (n, d, c, p, site(p), q, a, due, "shipped" if n in shipped_on else "open")
                for n, d, c, p, q, a, due in all_orders
                if d >= FIRST
            ],
        ),
        "shipments": (
            "order_line_id, shipped_on, customer_id, product_id, site_id, quantity, amount_cny,"
            " cost_cny, on_time, days_late",
            [s for s in shipments if s[1] >= FIRST],
        ),
        "production": (
            "line_id, product_id, produced_on, shift, planned_minutes, stopped_minutes,"
            " ideal_minutes, good_units, scrap_units, scrap_cost_cny",
            [p for p in production if p[2] >= FIRST],
        ),
        "stoppages": (
            "id, line_id, stopped_on, shift, reason, minutes",
            [(n, *s) for n, s in enumerate((s for s in stops if s[1] >= FIRST), 1)],
        ),
        "purchases": (
            "id, received_on, supplier_id, site_id, material, amount_cny, price_index, on_time,"
            " days_late, rejected_cny",
            [(n, *p) for n, p in enumerate(purchases, 1)],
        ),
        "stock": (
            "id, as_of, site_id, kind, item, product_id, units, value_cny",
            [(n, *x) for n, x in enumerate((x for x in levels if x[0] >= FIRST), 1)],
        ),
        "receivables": ("as_of, customer_id, overdue, amount_cny", receivables),
        "ledger": ("posted_on, account_id, department_id, amount_cny", ledger),
        "budgets": ("budget_on, account_id, department_id, amount_cny", budgets),
        "cash": ("as_of, bank, amount_cny", _cash(received, ledger, purchases, payroll, last)),
        **staff,
    }


def _purchases(last: date):
    numbers = {name: n for n, name in enumerate(SUPPLIERS, 1)}
    for day in company.days(FIRST, last):
        if not works(day):
            continue
        month = day.replace(day=1)
        for material, (part, sources) in MATERIALS.items():
            r = rng("purchase", day, material)
            for place in (1, 2, 3):
                money = part * sum(
                    plan(p, month) * x[4] for p, x in PRODUCTS.items() if site(p) == place
                )
                often = 0.55 if place != 3 else 0.35
                if r.random() > often:
                    continue
                supplier = pick(r, sources)
                _, punctual, rejected = SUPPLIERS[supplier]
                # Story: the main supplier of chips delivers late from September 2026.
                if supplier == "Jinghu Electronics" and date(2026, 9, 1) <= day < WITHOUT_CHIPS[1]:
                    punctual = 0.38
                late = 0 if r.random() < punctual else 2 + int(12 * r.random())
                price = copper_price(day) if material == "copper" else 1 + 0.02 * years(day)
                amount = round(money / often * price * about(r, 0.4), 2)
                bad = round(amount * rejected * 2 * r.random(), 2)
                yield day, numbers[supplier], place, material, amount, round(100 * price, 1), \
                    late == 0, late, bad  # fmt: skip


def _receivables(shipments: list, last: date) -> tuple[list, dict[date, float]]:
    invoices, received = [], defaultdict(float)
    for number, day, customer, _, _, _, amount, *_ in shipments:
        name, _, _, terms, *_ = CUSTOMERS[customer - 1]
        r = rng("paid", number)
        due = day + timedelta(days=terms)
        paid = due + timedelta(days=int(-6 + 24 * r.random() ** 1.5))
        # Story: ... but it pays four months late from May 2026.
        if name == "Xingyan Auto" and due >= date(2026, 5, 1):
            paid = due + timedelta(days=int(105 + 45 * r.random()))
        invoices.append((day, customer, due, paid, amount))
        if FIRST <= paid <= last:
            received[company.month_end(paid)] += amount
    out = []
    for day in company.moments(last):
        sums: dict[tuple, float] = defaultdict(float)
        for sent, customer, due, paid, amount in invoices:
            if sent <= day < paid:
                late = (day - due).days
                kind = "not due" if late <= 0 else "1-30 days" if late <= 30 else \
                    "31-90 days" if late <= 90 else "over 90 days"  # fmt: skip
                sums[customer, kind] += amount
        out += [(day, c, kind, round(amount, 2)) for (c, kind), amount in sorted(sums.items())]
    return out, received


def _books(shipments, production, payroll, people, last: date) -> tuple[list, list]:
    """What was earned and spent each month, and what had been planned."""
    actual: dict[tuple, float] = defaultdict(float)
    budget: dict[tuple, float] = defaultdict(float)
    ends = company.closed(last)

    def producing(product: int) -> int:  # the cost centre
        return 4 * site(product) - 3

    abroad = {n for n, c in enumerate(CUSTOMERS, 1) if c[2] in ("Europe", "Southeast Asia")}
    for _, day, customer, product, _, _, amount, cost, on_time, _ in shipments:
        end, department = company.month_end(day), producing(product)
        actual[end, 6001, department] += amount
        actual[end, 6401, department] += cost
        # Late goods are sent by air.
        freight = amount * (0.034 if customer in abroad else 0.011) * (1 if on_time else 3.2)
        actual[end, 6601, department + 3] += freight
    for _, product, day, *_, scrap in production:
        actual[company.month_end(day), 6402, producing(product)] += scrap
    where = {p.id: p.department for p in people}
    for person, end, _, _, _, base, extra, bonus, social in payroll:
        department = where[person]
        if department in OFFICES:
            actual[end, 6604, department] += base + extra + bonus + social
        else:
            actual[end, 6403, department] += extra
    for end in ends:
        month = end.replace(day=1)
        workdays = sum(works(d) for d in company.days(month, end))
        for p, x in PRODUCTS.items():
            units, department = plan(p, month) * workdays * 1.02, producing(p)
            budget[end, 6001, department] += units * x[3]
            budget[end, 6401, department] += units * sum(x[4:7])
            budget[end, 6402, department] += units * sum(x[4:7]) * 0.024
            budget[end, 6601, department + 3] += units * x[3] * 0.0185
        raises = 1.05 ** max(0, end.year - 2025 + (end.month >= 4))
        for team in teams():
            wages = team.size(month) * team.pay * 1.06 * raises
            if team.department in OFFICES:
                bonus = {3: 0.6, 6: 0.6, 9: 0.6, 12: 1.5}.get(end.month, 0)
                budget[end, 6604, team.department] += wages * (1.31 + bonus)
            else:
                usual = team.overtime(FIRST)
                budget[end, 6403, team.department] += wages / 174 * 1.5 * usual
        fixed = {
            (6602, 18): 260_000 if end.month not in (4, 9) else 780_000,
            (6603, 13): 230_000,
            (6605, 14): 640_000,
            (6606, 16): 520_000,
            (6607, 16): 310_000,
            (6701, 16): 270_000,
        }
        for (account, department), amount in fixed.items():
            r = rng("book", end, account)
            budget[end, account, department] = amount * (1 + 0.04 * years(end))
            real = budget[end, account, department] * about(r, 0.10)
            # Story: research spends far more than planned on a new battery sensor.
            if account == 6605 and end >= date(2026, 4, 1):
                real *= 1.55
            actual[end, account, department] = real
    closed = set(ends)
    return (
        [(*k, round(v, 2)) for k, v in sorted(actual.items()) if k[0] in closed],
        [(*k, round(v, -2)) for k, v in sorted(budget.items())],
    )


def _cash(received, ledger, purchases, payroll, last: date) -> list[tuple]:
    out, total = [], 96_000_000.0
    spent: dict[date, float] = defaultdict(float)
    for end, account, _, amount in ledger:
        if account not in (6001, 6401, 6402, 6403, 6604):
            spent[end] += amount
    for day, _, _, _, amount, *_ in purchases:
        spent[company.month_end(day)] += amount
    for _, end, _, _, _, base, extra, bonus, social in payroll:
        spent[end] += base + extra + bonus + social
    for end in company.closed(last):
        r = rng("cash", end)
        # Energy, machines, taxes and loans.
        total += received[end] - spent[end] - received[end] * 0.17 * about(r, 0.1)
        for bank, part in (("Operating account", 0.62), ("Payroll account", 0.13),
                           ("Deposits", 0.25)):  # fmt: skip
            out.append((end, bank, round(total * part, 2)))
    return out
