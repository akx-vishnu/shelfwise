"""Members: search, profiles, accounts and library cards."""

import customtkinter as ctk

from ...services import documents
from .. import theme, widgets


def show_password(app, title: str, username: str, password: str) -> None:
    """A temporary password is shown once; only its hash is stored."""
    modal = widgets.Modal(app, title, 380)
    widgets.label(
        modal.body,
        "Give these to the person. They choose a new password at sign-in.",
        12,
        color=theme.MUTED,
        wraplength=330,
    ).pack(fill="x", pady=(0, 8))
    for name, value in (("Username", username), ("Temporary password", password)):
        widgets.label(modal.body, name, 12, "bold", theme.MUTED).pack(fill="x", pady=(6, 2))
        box = widgets.entry(modal.body, width=330)
        box.insert(0, value)
        box.configure(state="readonly")
        box.pack(fill="x")
    widgets.button(modal.footer, "Done", modal.close, "primary").pack(side="right")


class MembersPage(widgets.Page):
    title = "Members"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.current: int | None = None
        widgets.button(self.actions, "+  Add member", self.add_member, "primary").pack(side="right")
        toolbar = widgets.row(self.body)
        toolbar.pack(fill="x", pady=(0, 12))
        self.search = widgets.entry(toolbar, "Search name, code, username or email", 320)
        self.search.pack(side="left")
        self.search.bind("<KeyRelease>", lambda _e: self.app.reload())
        self.inactive = ctk.CTkSwitch(
            toolbar,
            text="Include deactivated",
            command=app.reload,
            font=theme.font(12),
            text_color=theme.TEXT,
            progress_color=theme.ACCENT,
        )
        self.inactive.pack(side="left", padx=14)
        area = widgets.row(self.body)
        area.pack(fill="both", expand=True)
        self.panel = widgets.card(area, width=330)
        self.panel.pack_propagate(False)
        self.table = widgets.Table(
            area,
            [
                ("name", "Name", 180),
                ("code", "Member code", 100),
                ("username", "Username", 110),
                ("loans", "On loan", 70, "center"),
                ("fines", "Fines", 70, "e"),
            ],
            on_select=lambda rows: rows and self.app.run(self.show_member, rows[0]["id"]),
            empty="No members found.",
        )
        self.table.pack(side="left", fill="both", expand=True)

    def refresh(self):
        members = self.services.accounts.members(
            self.user, self.search.get(), include_inactive=bool(self.inactive.get())
        )
        self.table.set_rows(
            members,
            lambda m: (
                m["full_name"],
                m["member_code"],
                m["username"],
                m["open_loans"],
                f"{m['fines_due']:.0f}" if m["fines_due"] else "",
            ),
            lambda m: "muted" if not m["active"] else ("bad" if m["fines_due"] else ""),
        )
        self.subtitle_label.configure(text=f"{len(members)} member(s)")
        if self.current and self.panel.winfo_ismapped():
            self.show_member(self.current)

    def show_member(self, member_id: int):
        services = self.services
        rows = services.accounts.profile(self.user, member_id)
        self.current = member_id
        if not self.panel.winfo_ismapped():
            self.panel.pack(side="right", fill="y", padx=(14, 0), before=self.table)
        widgets.clear(self.panel)
        head = widgets.row(self.panel)
        head.pack(fill="x", padx=16, pady=(12, 0))
        widgets.label(head, rows["full_name"], 17, "bold", wraplength=250).pack(side="left")
        widgets.button(head, "✕", self.close_panel, "ghost", width=30, height=28).pack(side="right")
        contact = "  ·  ".join(x for x in (rows["member_code"], rows["email"], rows["phone"]) if x)
        widgets.label(self.panel, contact, 11, color=theme.MUTED, wraplength=295).pack(
            fill="x", padx=16
        )
        actions = widgets.row(self.panel)
        actions.pack(pady=8)
        active = bool(rows["active"])
        for i, (text, command, kind) in enumerate(
            (
                ("Edit", lambda: self.edit(rows), "secondary"),
                ("Library card", lambda: self.print_card(rows), "secondary"),
                ("Reset password", lambda: self.reset(rows), "secondary"),
                (
                    "Deactivate" if active else "Reactivate",
                    lambda: self.set_active(member_id, not active),
                    "danger" if active else "primary",
                ),
            )
        ):
            widgets.button(
                actions, text, lambda c=command: self.app.run(c), kind, width=140, height=30
            ).grid(row=i // 2, column=i % 2, padx=3, pady=3)
        body = ctk.CTkScrollableFrame(self.panel, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        currency = services.accounts.settings()["currency"]
        history = services.circulation.loans(self.user, state="all", member_id=member_id, limit=40)
        open_loans = [x for x in history if not x["returned_at"]]
        holds = services.circulation.reservations(self.user, member_id=member_id)

        def section(title):
            widgets.label(body, title, 11, "bold", theme.MUTED).pack(fill="x", pady=(10, 2))

        def line(title, detail, color=theme.MUTED):
            widgets.label(body, title[:38], 12, height=18).pack(fill="x", pady=(4, 0))
            widgets.label(body, detail, 11, color=color, height=16).pack(fill="x")

        section(f"ON LOAN ({len(open_loans)})")
        for loan in open_loans:
            late = loan["days_overdue"]
            line(
                loan["title"],
                f"{late} days overdue" if late else f"Due {loan['due_on']:%d %b}",
                theme.BAD if late else theme.MUTED,
            )
        if holds:
            section("RESERVATIONS")
            for hold in holds:
                line(
                    hold["title"],
                    "Ready to collect"
                    if hold["status"] == "ready"
                    else f"Queue position {hold['queue_position']}",
                )
        section("HISTORY")
        for loan in (x for x in history if x["returned_at"]):
            detail = f"Returned {loan['returned_at']:%d %b %Y}"
            if loan["fine"]:
                state = (
                    "unpaid"
                    if not loan["fine_settled_at"]
                    else ("waived" if loan["fine_waived"] else "paid")
                )
                detail += f" · {currency} {loan['fine']:.0f} {state}"
            line(loan["title"], detail)

    def close_panel(self):
        self.current = None
        self.panel.pack_forget()

    def add_member(self):
        def save(values):
            user, secret = self.services.accounts.create_user(self.user, **values)
            self.app.reload()
            self.app.after(
                50, lambda: show_password(self.app, "Member added", user.username, secret)
            )

        widgets.Form(
            self.app,
            "Add a member",
            [
                ("full_name", "Full name", "entry"),
                ("username", "Username", "entry"),
                ("email", "Email (optional)", "entry"),
                ("phone", "Phone (optional)", "entry"),
            ],
            save,
            "Add member",
        )

    def edit(self, member: dict):
        def save(values):
            self.services.accounts.update_profile(self.user, member["id"], **values)
            self.app.reload()

        widgets.Form(
            self.app,
            "Edit member",
            [
                ("full_name", "Full name", "entry", member["full_name"]),
                ("email", "Email", "entry", member["email"]),
                ("phone", "Phone", "entry", member["phone"]),
            ],
            save,
        )

    def print_card(self, member: dict):
        library = self.services.accounts.settings()["library_name"]
        path = self.app.documents_dir() / f"card-{member['member_code']}.pdf"
        self.app.open_file(documents.member_card_pdf(member, library, path))

    def reset(self, member: dict):
        def yes():
            secret = self.services.accounts.reset_password(self.user, member["id"])
            self.app.after(
                50, lambda: show_password(self.app, "Password reset", member["username"], secret)
            )

        widgets.confirm(
            self.app,
            "Reset password?",
            f"{member['full_name']}'s current password will stop working.",
            yes,
            "Reset",
        )

    def set_active(self, member_id: int, active: bool):
        accounts = self.services.accounts
        accounts.set_active(self.user, member_id, active)
        self.app.reload()

        def undo():
            self.app.run(accounts.set_active, self.user, member_id, not active)
            self.app.reload()

        self.app.toast(
            "Account reactivated" if active else "Account deactivated", "info", ("Undo", undo)
        )
