"""The circulation desk: one box that a barcode scanner (or a keyboard) types into."""

import customtkinter as ctk

from ...services import ShelfwiseError, documents
from .. import theme, widgets
from .pickers import pick_copy, pick_member


class DeskPage(widgets.Page):
    title = "Circulation desk"
    subtitle = "Scan a book to return it. Scan a member card, then books, to lend them."

    def __init__(self, master, app):
        super().__init__(master, app)
        self.member: dict | None = None
        self.pending: str | None = None

        top = widgets.row(self.body)
        top.pack(fill="x")
        self.scan = widgets.entry(
            top, "Scan or type a book barcode or member code, then Enter", 460
        )
        self.scan.configure(height=48, font=theme.font(15), border_color=theme.ACCENT)
        self.scan.pack(side="left", fill="x", expand=True)
        self.scan.bind("<Return>", lambda _e: self.submit())
        widgets.button(top, "Find member", self.find_member, height=48).pack(
            side="left", padx=(10, 0)
        )
        widgets.button(top, "Find book", self.find_book, height=48).pack(side="left", padx=(10, 0))

        lower = widgets.row(self.body)
        lower.pack(fill="both", expand=True, pady=(16, 0))
        lower.grid_columnconfigure((0, 1), weight=1, uniform="half")
        lower.grid_rowconfigure(0, weight=1)
        self.member_card = widgets.card(lower)
        self.member_card.grid(row=0, column=0, sticky="nsew")
        right = widgets.card(lower)
        right.grid(row=0, column=1, sticky="nsew", padx=(16, 0))
        widgets.label(right, "This session", 15, "bold").pack(fill="x", padx=18, pady=(14, 4))
        self.feed = ctk.CTkScrollableFrame(right, fg_color="transparent")
        self.feed.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.after(150, lambda: self.scan.winfo_exists() and self.scan.focus_set())

    def refresh(self):
        widgets.clear(self.member_card)
        if not self.member:
            widgets.label(
                self.member_card,
                "No member selected\n\nScan a member card to start lending.",
                14,
                color=theme.MUTED,
                anchor="center",
                justify="center",
            ).place(relx=0.5, rely=0.45, anchor="center")
            return
        member, services = self.member, self.services
        head = widgets.row(self.member_card)
        head.pack(fill="x", padx=18, pady=(14, 2))
        widgets.label(head, member["full_name"], 18, "bold").pack(side="left")
        widgets.button(head, "Done", self.done, height=30).pack(side="right")
        fines = services.circulation.fines_due(member["id"])
        currency = services.accounts.settings()["currency"]
        note = f"{member['member_code']}"
        if fines:
            note += f"  ·  owes {currency} {fines:.2f}"
        widgets.label(self.member_card, note, 12, color=theme.BAD if fines else theme.MUTED).pack(
            fill="x", padx=18
        )
        body = ctk.CTkScrollableFrame(self.member_card, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=10, pady=8)
        loans = services.circulation.loans(self.user, member_id=member["id"])
        widgets.label(body, f"ON LOAN ({len(loans)})", 11, "bold", theme.MUTED).pack(fill="x")
        for loan in loans:
            late = loan["days_overdue"]
            due = f"{late} days overdue" if late else f"due {loan['due_on']:%d %b}"
            self._line(
                body,
                loan["title"],
                f"{loan['barcode']} · {due}",
                theme.BAD if late else theme.MUTED,
                [
                    ("Return", lambda b=loan["barcode"]: self.give_back(b)),
                    ("Renew", lambda i=loan["id"]: self.renew(i)),
                ],
            )
        holds = services.circulation.reservations(self.user, member_id=member["id"])
        if holds:
            widgets.label(body, "RESERVATIONS", 11, "bold", theme.MUTED).pack(
                fill="x", pady=(10, 0)
            )
        for hold in holds:
            if hold["status"] == "ready":
                self._line(
                    body,
                    hold["title"],
                    f"Ready: {hold['barcode']}, until {hold['ready_until']:%d %b}",
                    theme.GOOD,
                    [("Lend", lambda b=hold["barcode"]: self.lend(b))],
                )
            else:
                self._line(
                    body, hold["title"], f"Queue position {hold['queue_position']}", theme.MUTED, []
                )
        unpaid = services.circulation.loans(self.user, state="fines", member_id=member["id"])
        if unpaid:
            widgets.label(body, "FINES", 11, "bold", theme.MUTED).pack(fill="x", pady=(10, 0))
        for loan in unpaid:
            self._line(
                body,
                loan["title"],
                f"{currency} {loan['fine']:.2f}",
                theme.BAD,
                [
                    ("Collect", lambda i=loan["id"]: self.settle(i, False)),
                    ("Waive", lambda i=loan["id"]: self.settle(i, True)),
                ],
            )

    def _line(self, body, title, detail, color, buttons):
        line = widgets.row(body)
        line.pack(fill="x", pady=4)
        for text, command in reversed(buttons):
            widgets.button(line, text, lambda c=command: self.app.run(c), height=28).pack(
                side="right", padx=(6, 0)
            )
        widgets.label(line, title if len(title) <= 34 else title[:33] + "…", 13, height=18).pack(
            anchor="w"
        )
        widgets.label(line, detail, 11, color=color, height=16).pack(anchor="w")

    # ---- actions

    def submit(self):
        code = self.scan.get().strip()
        self.scan.delete(0, "end")
        if code:
            self.app.run(self.handle, code)

    def handle(self, code: str):
        """A scanned value is a book copy or a member; act on whichever it is."""
        circulation = self.services.circulation
        try:
            copy = circulation.find_copy(code)
        except ShelfwiseError:
            copy = None
        if copy:
            if copy["state"] == "loaned":
                self.give_back(copy["barcode"])
            elif self.member:
                self.lend(copy["barcode"])
            else:
                self.pending = copy["barcode"]
                self.note(f"'{copy['title']}' is ready to lend. Scan a member card.", theme.ACCENT)
            return
        self.member = circulation.find_member(code)
        if self.pending:
            barcode, self.pending = self.pending, None
            self.app.run(self.lend, barcode)
        self.refresh()

    def lend(self, barcode: str):
        loan = self.services.circulation.issue(self.user, barcode, self.member["member_code"])
        self.note(
            f"Lent '{loan['title']}' to {loan['member']}, due {loan['due_on']:%d %b}.",
            theme.GOOD,
            loan,
            "Loan receipt",
        )
        self.refresh()

    def give_back(self, barcode: str):
        result = self.services.circulation.return_copy(self.user, barcode)
        text = f"Returned '{result['title']}' from {result['member']}."
        color = theme.GOOD
        if result["fine"]:
            currency = self.services.accounts.settings()["currency"]
            text += f" {result['days_overdue']} days late: {currency} {result['fine']:.2f} fine."
            color = theme.WARN
        if held := result["held_for"]:
            text += f" Keep it aside for {held['full_name']}."
            color = theme.ACCENT
        self.note(text, color, result, "Return receipt")
        self.refresh()

    def renew(self, loan_id: int):
        loan = self.services.circulation.renew(self.user, loan_id)
        self.note(f"Renewed '{loan['title']}' until {loan['due_on']:%d %b}.", theme.GOOD)
        self.refresh()

    def settle(self, loan_id: int, waive: bool):
        self.services.circulation.settle_fine(self.user, loan_id, waive=waive)
        self.note("Fine waived." if waive else "Fine collected.", theme.GOOD)
        self.refresh()

    def done(self):
        self.member, self.pending = None, None
        self.refresh()
        self.scan.focus_set()

    def find_member(self):
        pick_member(self.app, lambda m: self.handle(m["member_code"]))

    def find_book(self):
        pick_copy(self.app, lambda barcode: self.app.run(self.handle, barcode))

    def note(self, text: str, color, loan: dict | None = None, receipt: str = ""):
        previous = self.feed.winfo_children()
        item = widgets.row(self.feed, fg_color=theme.SURFACE_2, corner_radius=10)
        if previous:
            item.pack(fill="x", pady=4, padx=4, before=previous[-1])
        else:
            item.pack(fill="x", pady=4, padx=4)
        widgets.label(item, "●", 14, color=color).pack(side="left", padx=(12, 6), pady=8)
        if loan:
            widgets.button(
                item, "Receipt", lambda: self.app.run(self.receipt, loan, receipt), height=26
            ).pack(side="right", padx=8)
        widgets.label(item, text, 12, wraplength=300).pack(side="left", pady=8)

    def receipt(self, loan: dict, title: str):
        settings = self.services.accounts.settings()
        lines = [
            ("Member", loan["member"]),
            ("Book", loan["title"]),
            ("Copy", loan["barcode"]),
            ("Issued", f"{loan['issued_at']:%d %b %Y}"),
            ("Due", f"{loan['due_on']:%d %b %Y}"),
        ]
        if loan.get("returned_at"):
            lines.append(("Returned", f"{loan['returned_at']:%d %b %Y}"))
            lines.append(("Fine", f"{settings['currency']} {loan['fine']:.2f}"))
        path = self.app.documents_dir() / f"receipt-{loan['id']}.pdf"
        self.app.open_file(documents.receipt_pdf(title, settings["library_name"], lines, path))
