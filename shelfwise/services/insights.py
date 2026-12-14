"""Read-only analytics for the dashboard and Insights screens."""

from datetime import timedelta

from .base import STAFF, Service, User, require


class Insights(Service):
    def kpis(self, actor: User) -> dict:
        require(actor, *STAFF)
        today = self.today()
        return self.db.one(
            "SELECT"
            " (SELECT COUNT(*) FROM books WHERE deleted_at IS NULL) AS titles,"
            " (SELECT COUNT(*) FROM v_copies c JOIN books b ON b.id = c.book_id"
            "   WHERE b.deleted_at IS NULL AND c.state NOT IN ('lost', 'withdrawn')) AS copies,"
            " (SELECT COUNT(*) FROM users WHERE role = 'member' AND active) AS members,"
            " (SELECT COUNT(*) FROM loans WHERE returned_at IS NULL) AS on_loan,"
            " (SELECT COUNT(*) FROM loans WHERE returned_at IS NULL AND due_on < %s) AS overdue,"
            " (SELECT COUNT(*) FROM loans WHERE returned_at IS NULL AND due_on = %s) AS due_today,"
            " (SELECT COUNT(*) FROM reservations WHERE status = 'ready') AS holds_ready,"
            " (SELECT COALESCE(SUM(fine), 0) FROM loans WHERE fine_settled_at IS NULL) AS fines",
            (today, today),
        )

    def daily_loans(self, actor: User, weeks: int = 26) -> list[tuple]:
        """(date, loans) for every day of the window, starting on a Monday."""
        require(actor, *STAFF)
        today = self.today()
        start = today - timedelta(days=today.weekday() + 7 * (weeks - 1))
        rows = self.db.query(
            "SELECT DATE(issued_at) AS day, COUNT(*) AS n FROM loans "
            "WHERE issued_at >= %s GROUP BY day",
            (start,),
        )
        counts = {r["day"]: r["n"] for r in rows}
        days = (start + timedelta(days=i) for i in range((today - start).days + 1))
        return [(day, counts.get(day, 0)) for day in days]

    def monthly(self, actor: User, months: int = 12) -> list[dict]:
        """Loans and late returns per month, including months with none."""
        require(actor, *STAFF)
        found = {r["month"]: r for r in self.db.query("SELECT * FROM v_monthly_circulation")}
        year, month = self.today().year, self.today().month
        keys = []
        for _ in range(months):
            keys.append(f"{year:04d}-{month:02d}")
            month -= 1
            if not month:
                year, month = year - 1, 12
        return [
            {
                "month": key,
                "loans": int(found.get(key, {}).get("loans", 0)),
                "late": int(found.get(key, {}).get("late") or 0),
            }
            for key in reversed(keys)
        ]

    def genres(self, actor: User, limit: int = 6) -> list[tuple[str, int]]:
        require(actor, *STAFF)
        rows = self.db.query("SELECT * FROM v_genre_popularity ORDER BY loans DESC, genre")
        top = [(r["genre"], r["loans"]) for r in rows[:limit]]
        rest = sum(r["loans"] for r in rows[limit:])
        return top + ([("Other", rest)] if rest else [])

    def top_books(self, actor: User, limit: int = 8) -> list[tuple[str, int]]:
        require(actor, *STAFF)
        rows = self.db.query(
            "SELECT title, COUNT(*) AS n FROM v_loans GROUP BY book_id, title "
            "ORDER BY n DESC, title LIMIT %s",
            (limit,),
        )
        return [(r["title"], r["n"]) for r in rows]

    def top_members(self, actor: User, limit: int = 8) -> list[tuple[str, int]]:
        require(actor, *STAFF)
        rows = self.db.query(
            "SELECT member, COUNT(*) AS n FROM v_loans GROUP BY member_id, member "
            "ORDER BY n DESC, member LIMIT %s",
            (limit,),
        )
        return [(r["member"], r["n"]) for r in rows]

    def activity(self, actor: User, limit: int = 12) -> list[dict]:
        require(actor, *STAFF)
        return self.db.query(
            "SELECT a.action, a.detail, a.at, u.full_name AS who FROM audit_log a "
            "LEFT JOIN users u ON u.id = a.user_id ORDER BY a.at DESC, a.id DESC LIMIT %s",
            (limit,),
        )
