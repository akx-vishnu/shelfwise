"""Shared plumbing: the signed-in user, role checks, the clock, settings and audit log."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ..db import Database
from .errors import NotAllowed, ShelfwiseError

STAFF = ("admin", "librarian")


@dataclass(frozen=True)
class User:
    id: int
    username: str
    full_name: str
    role: str
    member_code: str | None = None
    must_change_password: bool = False

    @property
    def is_staff(self) -> bool:
        return self.role in STAFF


def require(actor: User, *roles: str) -> None:
    if actor.role not in (roles or STAFF):
        raise NotAllowed("You don't have permission to do that.")


class Service:
    def __init__(self, db: Database, clock: Callable[[], datetime] = datetime.now):
        self.db = db
        self.clock = clock

    def now(self) -> datetime:
        return self.clock().replace(microsecond=0)

    def today(self) -> date:
        return self.clock().date()

    def log(self, actor: User | None, action: str, detail: str) -> None:
        self.db.execute(
            "INSERT INTO audit_log (user_id, action, detail, at) VALUES (%s, %s, %s, %s)",
            (actor.id if actor else None, action, detail[:255], self.now()),
        )

    def settings(self) -> dict[str, str]:
        return {r["name"]: r["value"] for r in self.db.query("SELECT name, value FROM settings")}

    def number(self, name: str) -> int:
        return int(self.settings()[name])

    def money(self, name: str) -> Decimal:
        return Decimal(self.settings()[name])


def like(term: str) -> str:
    """Escape a search term so `%` and `_` are matched literally."""
    escaped = term.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def clean(value: str, label: str, limit: int, *, required: bool = True) -> str:
    value = " ".join(str(value or "").split())
    if required and not value:
        raise ShelfwiseError(f"{label} is required.")
    if len(value) > limit:
        raise ShelfwiseError(f"{label} must be at most {limit} characters.")
    return value
