"""Loans, returns, renewals, reservations (holds) and fines.

Every state change runs in one transaction and locks the rows it decides on.
"""

from datetime import timedelta
from decimal import Decimal

from .base import STAFF, Service, User, like, require
from .errors import ShelfwiseError


class Circulation(Service):
    # ---- lookups

    def find_member(self, code_or_username: str) -> dict:
        key = code_or_username.strip()
        member = self.db.one(
            "SELECT id, full_name, member_code, active FROM users "
            "WHERE role = 'member' AND (member_code = %s OR username = %s)",
            (key, key),
        )
        if not member:
            raise ShelfwiseError(f"No member matches '{key}'.")
        return member

    def find_copy(self, barcode: str) -> dict:
        copy = self.db.one(
            "SELECT c.*, b.title FROM v_copies c JOIN books b ON b.id = c.book_id "
            "WHERE c.barcode = %s AND b.deleted_at IS NULL",
            (barcode.strip(),),
        )
        if not copy:
            raise ShelfwiseError(f"No copy has the barcode '{barcode.strip()}'.")
        return copy

    def loans(
        self,
        actor: User,
        *,
        state: str = "open",
        member_id: int | None = None,
        query: str = "",
        limit: int = 500,
    ) -> list[dict]:
        """`state` is open, overdue, returned, fines or all. Members only ever see their own."""
        if not actor.is_staff:
            member_id = actor.id
        where, args = ["1 = 1"], []
        if member_id:
            where.append("member_id = %s")
            args.append(member_id)
        if state == "open":
            where.append("returned_at IS NULL")
        elif state == "overdue":
            where.append("returned_at IS NULL AND due_on < %s")
            args.append(self.today())
        elif state == "returned":
            where.append("returned_at IS NOT NULL")
        elif state == "fines":
            where.append("fine > 0 AND fine_settled_at IS NULL")
        if query.strip():
            where.append("(title LIKE %s OR member LIKE %s OR barcode LIKE %s)")
            args += [like(query)] * 3
        order = "due_on" if state in ("open", "overdue") else "issued_at DESC"
        rows = self.db.query(
            f"SELECT * FROM v_loans WHERE {' AND '.join(where)} ORDER BY {order}, id LIMIT %s",
            [*args, limit],
        )
        for row in rows:
            row["days_overdue"] = self._days_late(row["due_on"], row["returned_at"])
        return rows

    def _days_late(self, due_on, returned_at) -> int:
        end = returned_at.date() if returned_at else self.today()
        return max(0, (end - due_on).days)

    def reservations(
        self, actor: User, *, member_id: int | None = None, active: bool = True
    ) -> list[dict]:
        if not actor.is_staff:
            member_id = actor.id
        where, args = ["1 = 1"], []
        if member_id:
            where.append("member_id = %s")
            args.append(member_id)
        if active:
            where.append("status IN ('waiting', 'ready')")
        return self.db.query(
            f"SELECT * FROM v_reservations WHERE {' AND '.join(where)} "
            "ORDER BY FIELD(status, 'ready', 'waiting'), id",
            args,
        )

    def fines_due(self, member_id: int) -> Decimal:
        return self.db.scalar(
            "SELECT COALESCE(SUM(fine), 0) FROM loans "
            "WHERE member_id = %s AND fine_settled_at IS NULL",
            (member_id,),
        )

    def _lock_book_of(self, barcode: str) -> None:
        """Serialise circulation per book: the book row is always locked first."""
        row = self.db.one("SELECT book_id FROM copies WHERE barcode = %s", (barcode.strip(),))
        if row:
            self.db.one("SELECT id FROM books WHERE id = %s FOR UPDATE", (row["book_id"],))

    # ---- holds

    def allocate_copy(self, copy_id: int) -> dict | None:
        """Give a free copy to the longest-waiting reservation, if there is one."""
        with self.db.transaction():
            copy = self.db.one("SELECT * FROM v_copies WHERE id = %s", (copy_id,))
            if not copy or copy["state"] != "available":
                return None
            waiting = self.db.one(
                "SELECT r.id, r.member_id, u.full_name FROM reservations r "
                "JOIN users u ON u.id = r.member_id AND u.active "
                "WHERE r.book_id = %s AND r.status = 'waiting' ORDER BY r.id LIMIT 1 FOR UPDATE",
                (copy["book_id"],),
            )
            if not waiting:
                return None
            until = self.today() + timedelta(days=self.number("hold_days"))
            self.db.execute(
                "UPDATE reservations SET status = 'ready', copy_id = %s, ready_until = %s "
                "WHERE id = %s",
                (copy_id, until, waiting["id"]),
            )
            return {**waiting, "ready_until": until}

    def allocate_book(self, book_id: int) -> None:
        """Hand every free copy of a book to whoever is waiting."""
        for copy in self.db.query(
            "SELECT id FROM v_copies WHERE book_id = %s AND state = 'available'", (book_id,)
        ):
            self.allocate_copy(copy["id"])

    def release_hold(self, copy_id: int) -> None:
        """A held copy became unusable: put its reservation back in the queue."""
        with self.db.transaction():
            row = self.db.one(
                "SELECT id, book_id FROM reservations WHERE held_copy_id = %s", (copy_id,)
            )
            if not row:
                return
            self.db.execute(
                "UPDATE reservations SET status = 'waiting', copy_id = NULL, ready_until = NULL "
                "WHERE id = %s",
                (row["id"],),
            )
            self.allocate_book(row["book_id"])

    def expire_holds(self) -> int:
        with self.db.transaction():
            rows = self.db.query(
                "SELECT id, book_id FROM reservations "
                "WHERE status = 'ready' AND ready_until < %s FOR UPDATE",
                (self.today(),),
            )
            for row in rows:
                self._close_reservation(row["id"], "expired")
                self.allocate_book(row["book_id"])
        return len(rows)

    def _close_reservation(self, reservation_id: int, status: str) -> None:
        self.db.execute(
            "UPDATE reservations SET status = %s WHERE id = %s", (status, reservation_id)
        )

    def reserve(self, actor: User, book_id: int, member_id: int | None = None) -> dict:
        member_id = member_id or actor.id
        if member_id != actor.id:
            require(actor, *STAFF)
        with self.db.transaction():
            member = self.db.one(
                "SELECT id, full_name FROM users WHERE id = %s AND role = 'member' AND active",
                (member_id,),
            )
            if not member:
                raise ShelfwiseError("Only active members can reserve books.")
            book = self.db.one(
                "SELECT title FROM books WHERE id = %s AND deleted_at IS NULL FOR UPDATE",
                (book_id,),
            )
            if not book:
                raise ShelfwiseError("That book is no longer in the catalogue.")
            if self.db.one(
                "SELECT id FROM reservations WHERE book_id = %s AND active_member_id = %s",
                (book_id, member_id),
            ):
                raise ShelfwiseError("This book is already reserved for this member.")
            if self.db.one(
                "SELECT id FROM v_loans WHERE book_id = %s AND member_id = %s "
                "AND returned_at IS NULL",
                (book_id, member_id),
            ):
                raise ShelfwiseError("This member already has the book on loan.")
            if not self.db.one(
                "SELECT id FROM v_copies WHERE book_id = %s "
                "AND state NOT IN ('lost', 'withdrawn') LIMIT 1",
                (book_id,),
            ):
                raise ShelfwiseError("There are no copies to reserve.")
            reservation_id = self.db.insert(
                "INSERT INTO reservations (book_id, member_id, created_at) VALUES (%s, %s, %s)",
                (book_id, member_id, self.now()),
            )
            self.allocate_book(book_id)
            self.log(actor, "reserve", f"{member['full_name']} reserved '{book['title']}'")
            return self.db.one("SELECT * FROM v_reservations WHERE id = %s", (reservation_id,))

    def cancel_reservation(self, actor: User, reservation_id: int) -> None:
        with self.db.transaction():
            row = self.db.one(
                "SELECT * FROM reservations WHERE id = %s FOR UPDATE", (reservation_id,)
            )
            if not row or row["status"] not in ("waiting", "ready"):
                raise ShelfwiseError("That reservation is no longer active.")
            if row["member_id"] != actor.id:
                require(actor, *STAFF)
            self._close_reservation(reservation_id, "cancelled")
            self.allocate_book(row["book_id"])
            self.log(actor, "reserve", f"Cancelled reservation {reservation_id}")

    # ---- loans

    def issue(self, actor: User, barcode: str, member_key: str) -> dict:
        require(actor, *STAFF)
        with self.db.transaction():
            self._lock_book_of(barcode)
            member = self.find_member(member_key)
            # Also lock the member, so two desks cannot both slip past the loan limit.
            self.db.one("SELECT id FROM users WHERE id = %s FOR UPDATE", (member["id"],))
            copy = self.find_copy(barcode)
            self._check_can_borrow(member, copy)
            reservation = self.db.one(
                "SELECT id FROM reservations WHERE book_id = %s AND active_member_id = %s",
                (copy["book_id"], member["id"]),
            )
            if reservation:
                self._close_reservation(reservation["id"], "fulfilled")
            due = self.today() + timedelta(days=self.number("loan_days"))
            loan_id = self.db.insert(
                "INSERT INTO loans (copy_id, member_id, issued_by, issued_at, due_on) "
                "VALUES (%s, %s, %s, %s, %s)",
                (copy["id"], member["id"], actor.id, self.now(), due),
            )
            # The member may have taken a different copy from the one held for them.
            self.allocate_book(copy["book_id"])
            self.log(actor, "issue", f"Issued '{copy['title']}' to {member['full_name']}")
            return self.db.one("SELECT * FROM v_loans WHERE id = %s", (loan_id,))

    def _check_can_borrow(self, member: dict, copy: dict) -> None:
        name = member["full_name"]
        if not member["active"]:
            raise ShelfwiseError(f"{name}'s account is deactivated.")
        if copy["state"] == "loaned":
            raise ShelfwiseError(f"{copy['barcode']} is already on loan.")
        if copy["state"] == "held" and copy["member_id"] != member["id"]:
            raise ShelfwiseError(f"{copy['barcode']} is held for another member.")
        if copy["state"] in ("lost", "withdrawn"):
            raise ShelfwiseError(f"{copy['barcode']} is marked {copy['state']}.")
        open_loans = self.db.query(
            "SELECT book_id, due_on FROM v_loans WHERE member_id = %s AND returned_at IS NULL",
            (member["id"],),
        )
        if len(open_loans) >= self.number("max_loans"):
            raise ShelfwiseError(f"{name} has reached the loan limit.")
        if any(row["book_id"] == copy["book_id"] for row in open_loans):
            raise ShelfwiseError(f"{name} already has a copy of this book.")
        if any(row["due_on"] < self.today() for row in open_loans):
            raise ShelfwiseError(f"{name} has an overdue book to return first.")
        due = self.fines_due(member["id"])
        limit = self.money("fine_block")
        if limit and due >= limit:
            currency = self.settings()["currency"]
            raise ShelfwiseError(f"{name} owes {currency} {due:.2f} in fines.")

    def return_copy(self, actor: User, barcode: str) -> dict:
        """Close the loan, charge any fine and hand the copy to the next reservation."""
        require(actor, *STAFF)
        with self.db.transaction():
            self._lock_book_of(barcode)
            copy = self.find_copy(barcode)
            loan = self.db.one(
                "SELECT * FROM loans WHERE open_copy_id = %s FOR UPDATE", (copy["id"],)
            )
            if not loan:
                raise ShelfwiseError(f"{copy['barcode']} is not on loan.")
            late = self._days_late(loan["due_on"], None)
            fine = self.money("fine_per_day") * late
            self.db.execute(
                "UPDATE loans SET returned_at = %s, fine = %s, fine_settled_at = %s WHERE id = %s",
                (self.now(), fine, None if fine else self.now(), loan["id"]),
            )
            held_for = self.allocate_copy(copy["id"])
            row = self.db.one("SELECT * FROM v_loans WHERE id = %s", (loan["id"],))
            self.log(actor, "return", f"{row['member']} returned '{row['title']}'")
            return {**row, "days_overdue": late, "held_for": held_for}

    def renew(self, actor: User, loan_id: int) -> dict:
        with self.db.transaction():
            loan = self.db.one("SELECT * FROM loans WHERE id = %s FOR UPDATE", (loan_id,))
            if not loan or loan["returned_at"]:
                raise ShelfwiseError("That loan is already closed.")
            if loan["member_id"] != actor.id:
                require(actor, *STAFF)
            if loan["renewals"] >= self.number("max_renewals"):
                raise ShelfwiseError("This loan has no renewals left.")
            if loan["due_on"] < self.today():
                raise ShelfwiseError("Overdue books can't be renewed. Please return it.")
            row = self.db.one("SELECT * FROM v_loans WHERE id = %s", (loan_id,))
            if self.db.one(
                "SELECT id FROM reservations WHERE book_id = %s AND status = 'waiting' LIMIT 1",
                (row["book_id"],),
            ):
                raise ShelfwiseError("Another member is waiting for this book.")
            due = loan["due_on"] + timedelta(days=self.number("loan_days"))
            self.db.execute(
                "UPDATE loans SET due_on = %s, renewals = renewals + 1 WHERE id = %s",
                (due, loan_id),
            )
            self.log(actor, "renew", f"Renewed '{row['title']}' for {row['member']}")
            return {**row, "due_on": due, "renewals": loan["renewals"] + 1}

    def settle_fine(self, actor: User, loan_id: int, *, waive: bool = False) -> None:
        require(actor, *STAFF)
        with self.db.transaction():
            changed = self.db.execute(
                "UPDATE loans SET fine_settled_at = %s, fine_waived = %s "
                "WHERE id = %s AND fine > 0 AND fine_settled_at IS NULL",
                (self.now(), waive, loan_id),
            )
            if not changed:
                raise ShelfwiseError("There is no unpaid fine on that loan.")
            self.log(actor, "fine", f"{'Waived' if waive else 'Collected'} fine on loan {loan_id}")
