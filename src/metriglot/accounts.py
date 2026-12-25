"""Who uses the web app: user accounts, sign-in and signed session cookies."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from typing import Literal

import psycopg

from .i18n import MetriglotError
from .store import Store

SESSION_SECONDS = 7 * 86400
GUEST_SECONDS = 30 * 86400
ROOT = "admin"  # signs in with METRIGLOT_ADMIN_PASSWORD and is not in the users table
Role = Literal["admin", "member", "guest"]


@dataclass(frozen=True)
class User:
    owner: str  # "admin", "user:12" or "guest:<random>": marks what belongs to this person
    role: Role
    name: str = ""
    username: str | None = None
    login: str | None = None  # the database login that decides which rows they see

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def may_choose_login(self) -> bool:
        """Members always see the data of their own login."""
        return self.role != "member"


class Accounts:
    def __init__(self, store: Store, password: str | None, demo: bool) -> None:
        self.store, self.password, self.demo = store, password, demo
        # Kept in the database, so a restart does not sign everybody out.
        self._secret = store.setting("session_secret", secrets.token_hex(32)).encode()
        self._failures: dict[str, list[float]] = {}

    # --- sessions ------------------------------------------------------------------------------

    def cookie(self, owner: str, seconds: int) -> str:
        expires = str(int(time.time()) + seconds)
        return f"{owner}.{expires}.{self._sign(owner, expires, self._tag(owner))}"

    def user(self, cookie: str | None) -> User | None:
        owner, _, rest = (cookie or "").partition(".")
        expires, _, signature = rest.partition(".")
        if not (cookie and cookie.isascii() and expires.isdigit()):
            return None
        kind, _, number = owner.partition(":")
        row = None
        if kind == "user" and number.isdigit():
            row = self._row("id = %s", int(number))
        elif not (owner == ROOT and self.password) and not (kind == "guest" and self.demo):
            return None
        if kind == "user" and not (row and row["active"]):
            return None
        tag = self._tag(owner, row)
        if not hmac.compare_digest(signature, self._sign(owner, expires, tag)):
            return None
        if int(expires) < time.time():
            return None
        if row:
            return User(owner, row["role"], row["name"], row["username"], row["login"])
        if owner == ROOT:
            return User(ROOT, "admin", "", ROOT)
        return User(owner, "guest")

    def new_guest(self) -> User:
        return User(f"guest:{secrets.token_hex(12)}", "guest")

    def _sign(self, owner: str, expires: str, tag: str) -> str:
        text = f"{owner}.{expires}.{tag}".encode()
        return hmac.new(self._secret, text, hashlib.sha256).hexdigest()

    def _tag(self, owner: str, row: dict | None = None) -> str:
        """Part of the signature, so that a new password ends every older session."""
        if owner == ROOT:
            return hashlib.sha256((self.password or "").encode()).hexdigest()
        if owner.startswith("user:"):
            row = row or self._row("id = %s", int(owner.partition(":")[2]))
            return row["password"] if row else ""
        return ""

    def sign_in(self, username: str, password: str) -> str:
        """The owner of a new session."""
        username = username.strip().lower()
        now = time.monotonic()
        failures = [t for t in self._failures.get(username, []) if now - t < 60]
        if len(failures) >= 5:
            raise MetriglotError("TOO_MANY_ATTEMPTS")
        if username == ROOT:
            given, wanted = password.encode(), (self.password or "").encode()
            owner = ROOT if self.password and hmac.compare_digest(given, wanted) else None
        else:
            row = self._row("username = %s", username)
            # Unknown names take as long as known ones, so names cannot be found out.
            known = verify(password, row["password"] if row else _NOBODY)
            owner = f"user:{row['id']}" if known and row and row["active"] else None
        if owner is None:
            if len(self._failures) > 10_000:
                self._failures.clear()
            self._failures[username] = [*failures, now]
            raise MetriglotError("WRONG_PASSWORD")
        self._failures.pop(username, None)
        if owner != ROOT:
            self.store.run("UPDATE metriglot.users SET seen_at = now() WHERE id = %s", [row["id"]])
        return owner

    # --- people --------------------------------------------------------------------------------

    def _row(self, where: str, value: object) -> dict | None:
        columns = "id, username, name, role, login, password, active"
        rows = self.store.rows(f"SELECT {columns} FROM metriglot.users WHERE {where}", [value])
        return rows[0] if rows else None

    def users(self) -> list[dict]:
        return self.store.rows(
            "SELECT id, username, name, role, login, active, created_at, seen_at"
            " FROM metriglot.users ORDER BY active DESC, lower(name)"
        )

    def save(
        self, user_id: int | None, password: str | None, values: dict[str, str | bool]
    ) -> None:
        """Add a person, or change one. Without a password the old one stays."""
        values = values | {"username": str(values["username"]).lower()}
        if values["username"] == ROOT:
            raise MetriglotError("USERNAME_TAKEN", username=ROOT)
        if password:
            values["password"] = hashed(password)
        elif user_id is None:
            raise MetriglotError("REQUEST_INVALID", detail="password")
        names = list(values)
        if user_id is None:
            marks = ", ".join(["%s"] * len(names))
            sql = f"INSERT INTO metriglot.users ({', '.join(names)}) VALUES ({marks})"
            parameters = list(values.values())
        else:
            changes = ", ".join(f"{n} = %s" for n in names)
            sql = f"UPDATE metriglot.users SET {changes} WHERE id = %s"
            parameters = [*values.values(), user_id]
        try:
            self.store.run(sql, parameters)
        except MetriglotError as e:
            if isinstance(e.__cause__, psycopg.errors.UniqueViolation):
                raise MetriglotError("USERNAME_TAKEN", username=values["username"]) from e
            raise

    def change_password(self, user: User, current: str, new: str) -> None:
        if not user.owner.startswith("user:"):
            raise MetriglotError("FORBIDDEN")
        self.sign_in(user.username, current)
        self.store.run(
            "UPDATE metriglot.users SET password = %s WHERE id = %s",
            [hashed(new), int(user.owner.partition(":")[2])],
        )


def hashed(password: str) -> str:
    salt = secrets.token_hex(16)
    return f"scrypt${salt}${_scrypt(password, salt)}"


def verify(password: str, stored: str) -> bool:
    _, salt, digest = stored.split("$")
    return hmac.compare_digest(_scrypt(password, salt), digest)


def _scrypt(password: str, salt: str) -> str:
    return hashlib.scrypt(password.encode(), salt=salt.encode(), n=2**14, r=8, p=1).hex()


_NOBODY = hashed(secrets.token_hex(16))
