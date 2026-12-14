"""Sign-in, members and staff accounts, and library settings."""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from . import security
from .base import STAFF, Service, User, clean, like, require
from .errors import NotAllowed, ShelfwiseError

MAX_ATTEMPTS = 5
LOCK_MINUTES = 5
# Verified when the username is unknown, so both paths take the same time.
_DUMMY_HASH = security.hash_password("not-a-real-password")

NUMBER_SETTINGS = {
    "loan_days": (1, 365),
    "max_loans": (1, 50),
    "max_renewals": (0, 20),
    "hold_days": (1, 60),
}
MONEY_SETTINGS = ("fine_per_day", "fine_block")
TEXT_SETTINGS = {"library_name": 60, "currency": 5}


def _user(row: dict) -> User:
    return User(
        row["id"],
        row["username"],
        row["full_name"],
        row["role"],
        row["member_code"],
        bool(row["must_change_password"]),
    )


class Accounts(Service):
    def __init__(self, db, clock, circulation):
        super().__init__(db, clock)
        self.circulation = circulation

    def has_admin(self) -> bool:
        return bool(self.db.scalar("SELECT COUNT(*) FROM users WHERE role = 'admin' AND active"))

    def get_user(self, user_id: int) -> User:
        row = self.db.one("SELECT * FROM users WHERE id = %s", (user_id,))
        if not row:
            raise ShelfwiseError("That account no longer exists.")
        return _user(row)

    def login(self, username: str, password: str) -> User:
        wrong = ShelfwiseError("Wrong username or password.")
        name = username.strip()
        # Members may also sign in with the code printed on their card.
        row = self.db.one("SELECT * FROM users WHERE username = %s", (name,)) or self.db.one(
            "SELECT * FROM users WHERE member_code = %s", (name,)
        )
        if row and row["locked_until"] and row["locked_until"] > self.now():
            raise ShelfwiseError("Too many attempts. Try again in a few minutes.")
        ok = security.verify_password(password, row["password_hash"] if row else _DUMMY_HASH)
        if not row or not row["active"]:
            raise wrong
        if not ok:
            failures = row["failed_logins"] + 1
            locked = failures >= MAX_ATTEMPTS
            self.db.execute(
                "UPDATE users SET failed_logins = %s, locked_until = %s WHERE id = %s",
                (
                    0 if locked else failures,
                    self.now() + timedelta(minutes=LOCK_MINUTES) if locked else None,
                    row["id"],
                ),
            )
            raise wrong
        self.db.execute(
            "UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = %s", (row["id"],)
        )
        return _user(row)

    def profile(self, actor: User, user_id: int) -> dict:
        """Contact details for one account (never the password hash)."""
        if actor.id != user_id:
            require(actor, *STAFF)
        row = self.db.one(
            "SELECT id, username, full_name, email, phone, role, member_code, active "
            "FROM users WHERE id = %s",
            (user_id,),
        )
        if not row:
            raise ShelfwiseError("That account no longer exists.")
        return row

    def create_first_admin(self, username: str, full_name: str, password: str) -> User:
        with self.db.transaction():
            if self.has_admin():
                raise ShelfwiseError("An administrator already exists.")
            return self._insert(username, full_name, password, "admin", "", "", False)

    def create_user(
        self,
        actor: User,
        *,
        username: str,
        full_name: str,
        role: str = "member",
        email: str = "",
        phone: str = "",
        password: str | None = None,
    ) -> tuple[User, str]:
        """Return the new user and the password to hand over (changed at first sign-in)."""
        require(actor, *STAFF)
        if role != "member":
            require(actor, "admin")
        if role not in (*STAFF, "member"):
            raise ShelfwiseError("Unknown role.")
        secret = password or security.temporary_password()
        with self.db.transaction():
            user = self._insert(username, full_name, secret, role, email, phone, True)
            self.log(actor, "account", f"Added {role} {user.full_name}")
        return user, secret

    def _contact(self, full_name: str, email: str, phone: str) -> tuple[str, str, str]:
        full_name = clean(full_name, "Full name", 100)
        email = clean(email, "Email", 120, required=False)
        phone = clean(phone, "Phone", 30, required=False)
        if email and ("@" not in email or " " in email):
            raise ShelfwiseError("That email address doesn't look right.")
        return full_name, email, phone

    def _insert(self, username, full_name, password, role, email, phone, must_change) -> User:
        username = security.check_username(username)
        security.check_password(password)
        full_name, email, phone = self._contact(full_name, email, phone)
        if self.db.one("SELECT id FROM users WHERE username = %s", (username,)):
            raise ShelfwiseError("That username is already taken.")
        user_id = self.db.insert(
            "INSERT INTO users (username, full_name, email, phone, role, password_hash, "
            "must_change_password, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (
                username,
                full_name,
                email,
                phone,
                role,
                security.hash_password(password),
                must_change,
                self.now(),
            ),
        )
        if role == "member":
            self.db.execute(
                "UPDATE users SET member_code = %s WHERE id = %s", (f"M{user_id:05d}", user_id)
            )
        return self.get_user(user_id)

    def _may_manage(self, actor: User, user_id: int) -> User:
        """Librarians manage members; only administrators manage staff."""
        require(actor, *STAFF)
        target = self.get_user(user_id)
        if target.role != "member":
            require(actor, "admin")
        return target

    def update_profile(
        self, actor: User, user_id: int, full_name: str, email: str, phone: str
    ) -> None:
        if actor.id != user_id:
            self._may_manage(actor, user_id)
        self.db.execute(
            "UPDATE users SET full_name = %s, email = %s, phone = %s WHERE id = %s",
            (*self._contact(full_name, email, phone), user_id),
        )

    def change_password(self, actor: User, current: str, new: str) -> User:
        stored = self.db.scalar("SELECT password_hash FROM users WHERE id = %s", (actor.id,))
        if not security.verify_password(current, stored or ""):
            raise ShelfwiseError("Your current password is wrong.")
        security.check_password(new)
        if new == current:
            raise ShelfwiseError("Choose a different password from the current one.")
        self.db.execute(
            "UPDATE users SET password_hash = %s, must_change_password = FALSE WHERE id = %s",
            (security.hash_password(new), actor.id),
        )
        return self.get_user(actor.id)

    def reset_password(self, actor: User, user_id: int) -> str:
        target = self._may_manage(actor, user_id)
        secret = security.temporary_password()
        with self.db.transaction():
            self.db.execute(
                "UPDATE users SET password_hash = %s, must_change_password = TRUE, "
                "failed_logins = 0, locked_until = NULL WHERE id = %s",
                (security.hash_password(secret), user_id),
            )
            self.log(actor, "account", f"Reset password for {target.full_name}")
        return secret

    def set_active(self, actor: User, user_id: int, active: bool) -> None:
        target = self._may_manage(actor, user_id)
        if user_id == actor.id:
            raise NotAllowed("You can't deactivate your own account.")
        with self.db.transaction():
            held = []
            if not active:
                if self.db.scalar(
                    "SELECT COUNT(*) FROM loans WHERE member_id = %s AND returned_at IS NULL",
                    (user_id,),
                ):
                    raise ShelfwiseError(f"{target.full_name} still has books on loan.")
                held = self.db.query(
                    "SELECT book_id FROM reservations WHERE member_id = %s AND status = 'ready'",
                    (user_id,),
                )
                self.db.execute(
                    "UPDATE reservations SET status = 'cancelled' "
                    "WHERE member_id = %s AND status IN ('waiting', 'ready')",
                    (user_id,),
                )
            self.db.execute("UPDATE users SET active = %s WHERE id = %s", (active, user_id))
            for row in held:
                self.circulation.allocate_book(row["book_id"])
            verb = "Reactivated" if active else "Deactivated"
            self.log(actor, "account", f"{verb} {target.full_name}")

    def members(self, actor: User, query: str = "", *, include_inactive: bool = False) -> list:
        require(actor, *STAFF)
        return self._people("u.role = 'member'", query, include_inactive)

    def staff(self, actor: User) -> list:
        require(actor, "admin")
        return self._people("u.role <> 'member'", "", True)

    def _people(self, where: str, query: str, include_inactive: bool) -> list[dict]:
        args: list = []
        if query.strip():
            where += (
                " AND (u.full_name LIKE %s OR u.username LIKE %s OR u.member_code LIKE %s"
                " OR u.email LIKE %s)"
            )
            args += [like(query)] * 4
        if not include_inactive:
            where += " AND u.active"
        return self.db.query(
            "SELECT u.id, u.username, u.full_name, u.email, u.phone, u.role, u.member_code, "
            "u.active, u.created_at, "
            "(SELECT COUNT(*) FROM loans l WHERE l.member_id = u.id AND l.returned_at IS NULL) "
            "AS open_loans, "
            "(SELECT COALESCE(SUM(l.fine), 0) FROM loans l WHERE l.member_id = u.id "
            "AND l.fine_settled_at IS NULL) AS fines_due "
            f"FROM users u WHERE {where} ORDER BY u.full_name",
            args,
        )

    def update_settings(self, actor: User, values: dict[str, str]) -> None:
        require(actor, "admin")
        checked = {name: self._setting(name, str(raw).strip()) for name, raw in values.items()}
        with self.db.transaction():
            for name, value in checked.items():
                self.db.execute("UPDATE settings SET value = %s WHERE name = %s", (value, name))
            self.log(actor, "settings", "Updated library settings")

    @staticmethod
    def _setting(name: str, raw: str) -> str:
        label = name.replace("_", " ").capitalize()
        if name in NUMBER_SETTINGS:
            low, high = NUMBER_SETTINGS[name]
            if not raw.isdigit() or not low <= int(raw) <= high:
                raise ShelfwiseError(f"{label}: enter a whole number from {low} to {high}.")
            return raw
        if name in MONEY_SETTINGS:
            try:
                amount = Decimal(raw)
            except InvalidOperation:
                raise ShelfwiseError(f"{label}: enter an amount.") from None
            if not amount.is_finite() or not 0 <= amount <= 10000:
                raise ShelfwiseError(f"{label}: enter 0 to 10000.")
            return f"{amount:.2f}"
        if name in TEXT_SETTINGS:
            return clean(raw, label, TEXT_SETTINGS[name])
        raise ShelfwiseError(f"Unknown setting: {name}")
