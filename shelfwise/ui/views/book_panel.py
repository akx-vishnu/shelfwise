"""The side panel describing one book, shared by staff and members."""

import customtkinter as ctk

from .. import theme, widgets

STATE_COLORS = {
    "available": theme.GOOD,
    "loaned": theme.WARN,
    "held": theme.ACCENT,
    "lost": theme.BAD,
    "withdrawn": theme.MUTED,
}


def availability(book: dict) -> tuple[str, tuple]:
    if book["available_copies"]:
        return f"{book['available_copies']} of {book['total_copies']} available", theme.GOOD
    if not book["total_copies"]:
        return "No copies", theme.MUTED
    waiting = f" · {book['waiting']} waiting" if book["waiting"] else ""
    return f"All out{waiting}", theme.WARN


class BookPanel(ctk.CTkFrame):
    WIDTH = 330

    def __init__(self, master, app, page):
        super().__init__(
            master,
            width=self.WIDTH,
            fg_color=theme.SURFACE,
            corner_radius=14,
            border_width=1,
            border_color=theme.BORDER,
        )
        self.app, self.page = app, page
        self.pack_propagate(False)
        self.book_id = None

    def show(self, book_id: int) -> None:
        services, user = self.app.services, self.app.user
        book = services.catalog.get(book_id)
        self.book_id = book_id
        widgets.clear(self)
        bar = widgets.row(self)
        bar.pack(fill="x", padx=8, pady=(8, 0))
        widgets.button(bar, "✕", self.page.close_panel, "ghost", width=30, height=28).pack(
            side="right"
        )
        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=(8, 4), pady=(0, 8))
        ctk.CTkLabel(body, text="", image=self.app.cover(book, 130)).pack(pady=(0, 10))
        center = dict(anchor="center", justify="center", wraplength=270)
        widgets.label(body, book["title"], 17, "bold", **center).pack(fill="x")
        widgets.label(body, book["authors"], 13, color=theme.MUTED, **center).pack(fill="x")
        facts = " · ".join(str(x) for x in (book["genre"], book["year"], book["publisher"]) if x)
        widgets.label(body, facts, 11, color=theme.MUTED, **center).pack(fill="x", pady=(2, 6))
        text, color = availability(book)
        widgets.pill(body, text, color).pack(pady=(0, 8))
        if book["description"]:
            widgets.label(body, book["description"], 12, wraplength=270).pack(fill="x", pady=4)
        if user.is_staff:
            self._staff(body, book)
        else:
            self._member(body, book)
        self._similar(body, book_id)

    def _section(self, body, title: str) -> None:
        widgets.label(body, title, 12, "bold", theme.MUTED).pack(fill="x", pady=(14, 4))

    def _member(self, body, book):
        widgets.button(
            body,
            "Borrow or reserve",
            lambda: self.page.reserve(book["id"]),
            "primary",
            width=260,
            height=40,
        ).pack(pady=(6, 0))
        note = (
            "A copy will be held at the desk for you."
            if book["available_copies"]
            else "You'll join the queue and get the next free copy."
        )
        widgets.label(body, note, 11, color=theme.MUTED, anchor="center", wraplength=260).pack(
            fill="x", pady=4
        )

    def _staff(self, body, book):
        page, book_id = self.page, book["id"]
        actions = widgets.row(body)
        actions.pack(pady=4)
        for i, (text, command, kind) in enumerate(
            (
                ("Edit", lambda: page.edit_book(book_id), "primary"),
                ("Add copies", lambda: page.add_copies(book_id), "secondary"),
                ("Cover image", lambda: page.choose_cover(book_id), "secondary"),
                ("Print labels", lambda: page.print_labels([book_id]), "secondary"),
                ("Reserve for…", lambda: page.reserve_for(book_id), "secondary"),
                ("Remove", lambda: page.delete([book_id]), "danger"),
            )
        ):
            widgets.button(actions, text, command, kind, width=126, height=32).grid(
                row=i // 2, column=i % 2, padx=3, pady=3
            )
        self._section(body, "COPIES")
        for copy in self.app.services.catalog.copies(book_id):
            line = widgets.row(body)
            line.pack(fill="x", pady=1)
            widgets.label(line, copy["barcode"], 12, "bold").pack(side="left")
            detail = copy["holder"] or copy["shelf"]
            widgets.label(line, f"  {detail[:14]}", 11, color=theme.MUTED).pack(side="left")
            state = copy["state"]
            if state in ("available", "lost", "withdrawn"):
                menu = widgets.option(
                    line,
                    ["available", "lost", "withdrawn"],
                    lambda v, c=copy["id"]: page.set_copy_status(c, v),
                    width=108,
                )
                menu.configure(height=26, font=theme.font(11))
                menu.set(state)
                menu.pack(side="right")
            else:
                widgets.pill(line, state, STATE_COLORS[state]).pack(side="right")
        history = self.app.services.catalog.history(self.app.user, book_id, 6)
        if history:
            self._section(body, "RECENT LOANS")
            for loan in history:
                when = "out now" if not loan["returned_at"] else f"{loan['returned_at']:%d %b %y}"
                widgets.label(body, f"{loan['member']}  ·  {when}", 12, height=20).pack(fill="x")

    def _similar(self, body, book_id):
        similar = self.app.services.catalog.also_borrowed(book_id)
        if not similar:
            return
        self._section(body, "READERS ALSO BORROWED")
        for other in similar:
            title = other["title"]
            ctk.CTkButton(
                body,
                text=title if len(title) <= 36 else title[:35] + "…",
                anchor="w",
                height=28,
                fg_color="transparent",
                hover_color=theme.SURFACE_2,
                text_color=theme.ACCENT,
                font=theme.font(12),
                command=lambda i=other["id"]: self.app.run(self.page.show_book, i),
            ).pack(fill="x")
