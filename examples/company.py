"""What the made-up companies have in common: a calendar, repeatable random numbers and staff.

Everything is worked out day by day from fixed seeds. The past is the same on every computer, and
stays the same when days are added.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from random import Random

FIRST = date(2025, 1, 1)
DAY = timedelta(days=1)
HOLIDAYS = [  # in China, when offices and factories are closed
    (date(2025, 1, 28), date(2025, 2, 4)),
    (date(2025, 10, 1), date(2025, 10, 8)),
    (date(2026, 2, 15), date(2026, 2, 23)),
    (date(2026, 10, 1), date(2026, 10, 7)),
    (date(2027, 2, 5), date(2027, 2, 11)),
]


def rng(*key: object) -> Random:
    return Random("/".join(map(str, key)))


def about(r: Random, size: float) -> float:
    """A factor around 1, at most `size` away from it."""
    return 1 + size * (r.random() + r.random() - 1)


def pick(r: Random, weights: dict) -> object:
    """One of the keys. The values say how likely each is."""
    left = r.random() * sum(weights.values())
    for key, weight in weights.items():
        left -= weight
        if left < 0:
            return key
    return key


def whole(r: Random, value: float) -> int:
    """Rounded up or down at random, so that small numbers are right on average."""
    return int(value + r.random())


def days(first: date, last: date) -> Iterator[date]:
    while first <= last:
        yield first
        first += DAY


def months(last: date) -> list[date]:
    """The first day of each month, up to the one of `last`."""
    out = [FIRST]
    while (following := month_end(out[-1]) + DAY) <= last:
        out.append(following)
    return out


def month_end(day: date) -> date:
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1) - DAY


def closed(last: date) -> list[date]:
    """The last day of each month that is over. Books are only closed then."""
    return [end for m in months(last) if (end := month_end(m)) <= last]


def moments(last: date) -> list[date]:
    """When levels are recorded: at the end of each month, and on the latest day."""
    return sorted({*closed(last), last})


def works(day: date, weekdays: int = 5) -> bool:
    return day.isoweekday() <= weekdays and not any(a <= day <= b for a, b in HOLIDAYS)


def years(day: date) -> float:
    return (day - FIRST).days / 365


@dataclass
class Team:
    """People who do the same job in one department."""

    department: int
    job: str
    pay: int  # in CNY a month, for somebody with some experience
    size: Callable[[date], float]
    leave: Callable[[date], float] = lambda day: 0.14  # the share who leave in a year
    why: Callable[[date], dict[str, float]] = lambda day: {}  # reasons on top of the usual ones
    overtime: Callable[[date], float] = lambda day: 6  # hours a month
    women: float = 0.45


@dataclass
class Person:
    id: int
    department: int
    job: str
    level: str
    gender: str
    age_group: str
    hired_on: date
    source: str
    days_to_hire: int
    pay: int
    team: Team = field(repr=False)
    seat: int = 0  # which place in the team, for companies that care
    left_on: date | None = None
    reason: str | None = None

    def there(self, day: date) -> bool:
        return self.hired_on <= day and (self.left_on is None or self.left_on > day)


LEVELS = {"junior": 0.76, "regular": 1.0, "senior": 1.38, "lead": 1.9}
REASONS = {"career": 30, "pay": 22, "family": 18, "workload": 10, "dismissed": 9, "retired": 5}


def staff(teams: list[Team], last: date) -> list[Person]:
    """Everybody who worked there since FIRST. Who leaves is replaced within the month, unless the
    team is meant to shrink."""
    out: list[Person] = []
    for number, team in enumerate(teams, 1):
        r = rng("team", number)
        everyone: list[Person] = []

        def hire(day: date, r: Random, fresh: bool, team=team, number=number, everyone=everyone):
            if fresh:
                chances = {"junior": 46, "regular": 38, "senior": 14, "lead": 2}
            else:
                chances = {"junior": 20, "regular": 44, "senior": 27, "lead": 9}
            level = pick(r, chances)
            ages = {"junior": (80, 18, 2, 0), "regular": (34, 48, 14, 4)}
            ages = ages.get(level, (6, 48, 32, 14))
            ages = dict(zip(("under 30", "30-39", "40-49", "50+"), ages, strict=True))
            sources = {"job board": 44, "referral": 24, "agency": 14, "campus": 12, "internal": 6}
            person = Person(
                id=number * 10_000 + len(everyone) + 1,
                department=team.department,
                job=team.job,
                level=level,
                gender="female" if r.random() < team.women else "male",
                age_group=pick(r, ages),
                hired_on=day,
                source=pick(r, sources),
                days_to_hire=int((24 + 30 * r.random()) * LEVELS[level]),
                pay=round(team.pay * LEVELS[level] * about(r, 0.12) / 100) * 100,
                team=team,
            )
            everyone.append(person)

        for _ in range(round(team.size(FIRST))):
            hire(FIRST - timedelta(days=20 + int(2900 * r.random() ** 1.7)), r, False)
        for month in months(last):
            r, end = rng("team", number, month), month_end(month)
            for p in [p for p in everyone if p.left_on is None]:
                new = (month - p.hired_on).days < 365
                if r.random() < team.leave(month) * (1.7 if new else 0.8) / 12:
                    p.left_on = month + timedelta(days=int(end.day * r.random()))
                    p.reason = pick(r, REASONS | team.why(month))
            there = sum(p.left_on is None for p in everyone)
            for _ in range(round(team.size(end)) - there):
                hire(month + timedelta(days=int(end.day * r.random())), r, True)
        out += everyone
    # Nothing is known yet about the rest of the current month.
    out = [p for p in out if p.hired_on <= last]
    for p in out:
        if p.left_on and p.left_on > last:
            p.left_on = p.reason = None
    return out


def staff_tables(people: list[Person], last: date) -> dict[str, tuple[str, Iterable[tuple]]]:
    """Rows for the tables about staff, which are the same in every company."""

    def paid() -> Iterator[tuple]:
        for end in closed(last):
            for p in people:
                if p.there(end):
                    r = rng("pay", p.id, end)
                    overtime = max(0, round(p.team.overtime(end) * about(r, 0.7)))
                    absent = 8 * pick(r, {0: 80, 1: 12, 2: 5, 4: 2, 10: 1})
                    # Pay goes up in April. Overtime is paid one and a half times.
                    base = round(p.pay * 1.05 ** max(0, end.year - 2025 + (end.month >= 4)))
                    extra = round(base / 174 * 1.5 * overtime)
                    bonus = round(base * 0.6 * about(r, 0.5)) if end.month in (3, 6, 9) else 0
                    bonus = round(base * 1.5 * about(r, 0.4)) if end.month == 12 else bonus
                    social = round(base * 0.27)
                    yield p.id, end, 168, overtime, absent, base, extra, bonus, social

    return {
        "employees": (
            "id, department_id, job, level, gender, age_group, hired_on",
            [
                (p.id, p.department, p.job, p.level, p.gender, p.age_group, p.hired_on)
                for p in people
            ],
        ),
        "staff": (
            "employee_id, as_of",
            [(p.id, day) for day in moments(last) for p in people if p.there(day)],
        ),
        "hires": (
            "employee_id, hired_on, source, days_to_hire",
            [(p.id, p.hired_on, p.source, p.days_to_hire) for p in people if p.hired_on >= FIRST],
        ),
        "exits": (
            "employee_id, left_on, reason, months_employed",
            [
                (p.id, p.left_on, p.reason, round((p.left_on - p.hired_on).days / 30.4))
                for p in people
                if p.left_on
            ],
        ),
        "payroll": (
            "employee_id, paid_on, hours, overtime_hours, absent_hours,"
            " base_cny, overtime_cny, bonus_cny, social_cny",
            paid(),
        ),
    }
