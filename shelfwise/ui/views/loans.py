"""Every loan, fine and reservation, with the actions that apply to each."""

from tkinter import filedialog

from ...services import ShelfwiseError
from ...services.importer import write_csv
from .. import widgets

VIEWS = {
    "Open": "open",
    "Overdue": "overdue",
    "Returned": "returned",
    "Fines": "fines",
    "Reservations": None,
}
LOAN_COLUMNS = [
    ("member", "Member", 150),
    ("title", "Book", 230),
    ("copy", "Copy", 80),
    ("issued", "Issued", 90),
    ("due", "Due", 90),
    ("status", "Status", 140),
]
HOLD_COLUMNS = [
    ("member", "Member", 160),
    ("title", "Book", 260),
    ("since", "Reserved", 100),
    ("status", "Status", 230),
]


class LoansPage(widgets.Page):
    title = "Loans & holds"

    def __init__(self, master, app, view: str = "Open"):
        super().__init__(master, app)
        self.view = view
        widgets.button(self.actions, "Export CSV", self.export).pack(side="right")
        toolbar = widgets.row(self.body)
        toolbar.pack(fill="x", pady=(0, 12))
        tabs = widgets.segmented(toolbar, list(VIEWS), self.switch)
        tabs.set(view)
        tabs.pack(side="left")
        self.search = widgets.entry(toolbar, "Filter by member, book or barcode", 280)
        self.search.pack(side="right")
        self.search.bind("<KeyRelease>", lambda _e: self.app.reload())
        self.bar = widgets.row(self.body)
        self.bar.pack(side="bottom", fill="x", pady=(10, 0))
        self.holder = widgets.row(self.body)
        self.holder.pack(fill="both", expand=True)
        self.table = None
        self.rows: list[dict] = []
        self._build()

    def switch(self, view: str):
        self.view = view
        self._build()
        self.app.reload()

    def _build(self):
        widgets.clear(self.holder)
        widgets.clear(self.bar)
        holds = self.view == "Reservations"
        self.table = widgets.Table(
            self.holder,
            HOLD_COLUMNS if holds else LOAN_COLUMNS,
            on_open=lambda r: self.app.go("members").show_member(r["member_id"]),
            empty="Nothing in this list.",
        )
        self.table.pack(fill="both", expand=True)
        actions = []
        if holds:
            actions = [("Cancel reservation", self.cancel, "danger")]
        elif self.view in ("Open", "Overdue"):
            actions = [("Return", self.give_back, "primary"), ("Renew", self.renew, "secondary")]
        elif self.view == "Fines":
            actions = [
                ("Collect fine", lambda: self.settle(False), "primary"),
                ("Waive", lambda: self.settle(True), "secondary"),
            ]
        for text, command, kind in actions:
            widgets.button(self.bar, text, lambda c=command: self.app.run(c), kind).pack(
                side="left", padx=(0, 8)
            )

    def refresh(self):
        circulation = self.services.circulation
        query = self.search.get()
        currency = self.services.accounts.settings()["currency"]
        if self.view == "Reservations":
            self.rows = [
                r
                for r in circulation.reservations(self.user)
                if query.casefold() in f"{r['member']} {r['title']}".casefold()
            ]
            self.table.set_rows(
                self.rows,
                lambda r: (
                    r["member"],
                    r["title"],
                    f"{r['created_at']:%d %b %Y}",
                    f"Ready until {r['ready_until']:%d %b}"
                    if r["status"] == "ready"
                    else f"Waiting, number {r['queue_position']}",
                ),
            )
        else:
            self.rows = circulation.loans(self.user, state=VIEWS[self.view], query=query)

            def status(x):
                if self.view == "Fines":
                    return f"{currency} {x['fine']:.2f} unpaid"
                if x["returned_at"]:
                    return f"Returned {x['returned_at']:%d %b}"
                return f"{x['days_overdue']} days late" if x["days_overdue"] else "On loan"

            self.table.set_rows(
                self.rows,
                lambda x: (
                    x["member"],
                    x["title"],
                    x["barcode"],
                    f"{x['issued_at']:%d %b %y}",
                    f"{x['due_on']:%d %b %y}",
                    status(x),
                ),
                lambda x: "bad" if x["days_overdue"] and not x["returned_at"] else "",
            )
        self.subtitle_label.configure(text=f"{len(self.rows)} record(s)")

    def _one(self) -> dict:
        chosen = self.table.selected()
        if not chosen:
            raise ShelfwiseError("Select a row first.")
        return chosen[0]

    def give_back(self):
        result = self.services.circulation.return_copy(self.user, self._one()["barcode"])
        text = f"Returned '{result['title']}'"
        if result["held_for"]:
            text += f". Keep it for {result['held_for']['full_name']}"
        self.app.toast(text, "good")
        self.refresh()

    def renew(self):
        loan = self.services.circulation.renew(self.user, self._one()["id"])
        self.app.toast(f"Renewed until {loan['due_on']:%d %b}", "good")
        self.refresh()

    def settle(self, waive: bool):
        self.services.circulation.settle_fine(self.user, self._one()["id"], waive=waive)
        self.app.toast("Fine waived" if waive else "Fine collected", "good")
        self.refresh()

    def cancel(self):
        self.services.circulation.cancel_reservation(self.user, self._one()["id"])
        self.app.toast("Reservation cancelled", "good")
        self.refresh()

    def export(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            initialfile=f"{self.view.lower()}.csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if not path or not self.rows:
            return
        keys = [k for k in self.rows[0] if k not in ("copy_id", "member_id", "book_id")]
        write_csv(path, keys, [[r[k] for k in keys] for r in self.rows])
        self.app.toast(f"Exported {len(self.rows)} rows", "good")
