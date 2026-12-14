"""The member self-service screens (kiosk)."""

import customtkinter as ctk

from .. import theme, widgets
from .settings import password_form
from .shelf import ShelfPage


class DiscoverPage(ShelfPage):
    title = "Discover"

    def reserve(self, book_id: int):
        result = self.services.circulation.reserve(self.user, book_id)
        if result["status"] == "ready":
            message = f"Held for you until {result['ready_until']:%d %b}. Collect it at the desk."
        else:
            message = f"You're number {result['queue_position']} in the queue."
        self.app.toast(message, "good")
        self.app.reload()


class MyBooksPage(widgets.Page):
    title = "My books"

    def refresh(self):
        services, user = self.services, self.user
        widgets.clear(self.body)
        scroll = ctk.CTkScrollableFrame(self.body, fg_color="transparent")
        scroll.pack(fill="both", expand=True)
        currency = services.accounts.settings()["currency"]
        loans = services.circulation.loans(user, state="all", limit=100)
        holds = services.circulation.reservations(user)
        fines = services.circulation.fines_due(user.id)
        current = [x for x in loans if not x["returned_at"]]
        note = f"{len(current)} on loan · {len(holds)} reserved"
        if fines:
            note += f" · {currency} {fines:.2f} to pay at the desk"
        self.subtitle_label.configure(text=note, text_color=theme.BAD if fines else theme.MUTED)

        def section(title, empty, items):
            widgets.label(scroll, title, 15, "bold").pack(fill="x", pady=(12, 4))
            if not items:
                widgets.label(scroll, empty, 12, color=theme.MUTED).pack(fill="x")

        def line(title, detail, color, action=None):
            card = widgets.card(scroll)
            card.pack(fill="x", pady=4, padx=(0, 6))
            if action:
                widgets.button(card, action[0], lambda: self.app.run(action[1])).pack(
                    side="right", padx=14
                )
            widgets.label(card, title, 14, "bold").pack(fill="x", padx=16, pady=(10, 0))
            widgets.label(card, detail, 12, color=color).pack(fill="x", padx=16, pady=(0, 8))

        section("On loan", "You have nothing on loan.", current)
        for loan in current:
            late = loan["days_overdue"]
            if late:
                line(loan["title"], f"{late} days overdue. Please return it.", theme.BAD)
            else:
                line(
                    loan["title"],
                    f"Due {loan['due_on']:%A %d %B}",
                    theme.MUTED,
                    ("Renew", lambda i=loan["id"]: self.renew(i)),
                )
        section("Reservations", "Nothing reserved. Find something in Discover.", holds)
        for hold in holds:
            ready = hold["status"] == "ready"
            line(
                hold["title"],
                f"Ready to collect until {hold['ready_until']:%d %b}"
                if ready
                else f"Number {hold['queue_position']} in the queue",
                theme.GOOD if ready else theme.MUTED,
                ("Cancel", lambda i=hold["id"]: self.cancel(i)),
            )
        past = [x for x in loans if x["returned_at"]]
        section("Read before", "Your history will appear here.", past)
        for loan in past[:30]:
            line(loan["title"], f"Returned {loan['returned_at']:%d %b %Y}", theme.MUTED)

    def renew(self, loan_id: int):
        loan = self.services.circulation.renew(self.user, loan_id)
        self.app.toast(f"Renewed until {loan['due_on']:%d %b}", "good")
        self.refresh()

    def cancel(self, reservation_id: int):
        self.services.circulation.cancel_reservation(self.user, reservation_id)
        self.app.toast("Reservation cancelled", "good")
        self.refresh()


class AccountPage(widgets.Page):
    title = "Account"

    def refresh(self):
        widgets.clear(self.body)
        card = widgets.card(self.body)
        card.pack(anchor="nw")
        widgets.label(card, self.user.full_name, 20, "bold").pack(anchor="w", padx=24, pady=(20, 0))
        widgets.label(
            card,
            f"Member code {self.user.member_code}  ·  username {self.user.username}",
            13,
            color=theme.MUTED,
        ).pack(anchor="w", padx=24)
        widgets.button(card, "Change password", lambda: password_form(self.app), "primary").pack(
            anchor="w", padx=24, pady=20
        )
