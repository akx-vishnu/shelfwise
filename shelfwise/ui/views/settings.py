"""Library rules, staff accounts and your own password."""

import customtkinter as ctk

from .. import theme, widgets
from .people import show_password

FIELDS = [
    ("library_name", "Library name"),
    ("currency", "Currency symbol"),
    ("loan_days", "Loan period (days)"),
    ("max_loans", "Books per member"),
    ("max_renewals", "Renewals per loan"),
    ("hold_days", "Days a reservation is held"),
    ("fine_per_day", "Fine per late day"),
    ("fine_block", "Block borrowing at this fine (0 = never)"),
]


def password_form(app):
    def save(values):
        if values["new"] != values["again"]:
            from ...services import ShelfwiseError

            raise ShelfwiseError("The two new passwords don't match.")
        app.user = app.services.accounts.change_password(app.user, values["current"], values["new"])
        app.toast("Password changed", "good")

    widgets.Form(
        app,
        "Change password",
        [
            ("current", "Current password", "password"),
            ("new", "New password", "password"),
            ("again", "Repeat new password", "password"),
        ],
        save,
        "Change",
    )


class SettingsPage(widgets.Page):
    title = "Settings"

    def refresh(self):
        from ..app import about

        widgets.clear(self.body)
        widgets.clear(self.actions)
        widgets.button(self.actions, "Change my password", lambda: password_form(self.app)).pack()
        self.subtitle_label.configure(text=about())
        if self.user.role != "admin":
            widgets.label(
                self.body,
                "Library rules and staff accounts are managed by an administrator.",
                color=theme.MUTED,
            ).pack(anchor="w")
            return
        self.body.grid_columnconfigure(0, weight=2, uniform="half")
        self.body.grid_columnconfigure(1, weight=3, uniform="half")
        self.body.grid_rowconfigure(0, weight=1)

        rules = widgets.card(self.body)
        rules.grid(row=0, column=0, sticky="nsew")
        widgets.label(rules, "Library rules", 15, "bold").pack(fill="x", padx=18, pady=(14, 6))
        scroll = ctk.CTkScrollableFrame(rules, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=8)
        current = self.services.accounts.settings()
        boxes = {}
        for key, text in FIELDS:
            widgets.label(scroll, text, 12, "bold", theme.MUTED).pack(fill="x", pady=(6, 2))
            boxes[key] = widgets.entry(scroll)
            boxes[key].insert(0, current[key])
            boxes[key].pack(fill="x")

        def save():
            self.services.accounts.update_settings(
                self.user, {k: v.get() for k, v in boxes.items()}
            )
            self.app.toast("Settings saved", "good")

            def rebuild():  # the sidebar shows the library name
                self.app.signed_in(self.user)
                self.app.go("settings")

            self.app.after(10, rebuild)

        widgets.button(rules, "Save rules", lambda: self.app.run(save), "primary").pack(
            anchor="e", padx=18, pady=12
        )

        staff = widgets.row(self.body)
        staff.grid(row=0, column=1, sticky="nsew", padx=(16, 0))
        head = widgets.row(staff)
        head.pack(fill="x", pady=(0, 6))
        widgets.label(head, "Staff accounts", 15, "bold").pack(side="left")
        widgets.button(head, "+  Add staff", self.add_staff, "primary", height=30).pack(
            side="right"
        )
        table = widgets.Table(
            staff,
            [
                ("name", "Name", 160),
                ("user", "Username", 110),
                ("role", "Role", 90),
                ("state", "Status", 80),
            ],
        )
        table.pack(fill="both", expand=True)
        table.set_rows(
            self.services.accounts.staff(self.user),
            lambda s: (
                s["full_name"],
                s["username"],
                s["role"].title(),
                "Active" if s["active"] else "Disabled",
            ),
            lambda s: "" if s["active"] else "muted",
        )
        bar = widgets.row(staff)
        bar.pack(fill="x", pady=(10, 0))

        def chosen(action):
            if table.selected():
                self.app.run(action, table.selected()[0])
            else:
                self.app.toast("Select a staff account first.")

        widgets.button(bar, "Reset password", lambda: chosen(self.reset)).pack(side="left")
        widgets.button(bar, "Enable / disable", lambda: chosen(self.toggle), "danger").pack(
            side="left", padx=8
        )

    def add_staff(self):
        def save(values):
            values["role"] = values["role"].lower()
            user, secret = self.services.accounts.create_user(self.user, **values)
            self.app.reload()
            self.app.after(
                50, lambda: show_password(self.app, "Staff added", user.username, secret)
            )

        widgets.Form(
            self.app,
            "Add a staff account",
            [
                ("full_name", "Full name", "entry"),
                ("username", "Username", "entry"),
                ("role", "Role", "choice", "Librarian", ["Librarian", "Admin"]),
            ],
            save,
            "Add",
        )

    def reset(self, person: dict):
        secret = self.services.accounts.reset_password(self.user, person["id"])
        show_password(self.app, "Password reset", person["username"], secret)

    def toggle(self, person: dict):
        self.services.accounts.set_active(self.user, person["id"], not person["active"])
        self.refresh()
