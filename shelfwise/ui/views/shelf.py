"""Search, filters, the cover grid and the side panel: the base of both book screens."""

import customtkinter as ctk

from .. import theme, widgets
from .book_panel import BookPanel, availability

PAGE_SIZE = 18
CARD_WIDTH = 162
SORT_CHOICES = {
    "Title": "title",
    "Author": "author",
    "Newest": "newest",
    "Year": "year",
    "Most available": "available",
}


class ShelfPage(widgets.Page):
    default_view = "Covers"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.offset = 0
        self.total = 0
        self.view = app.prefs.get("view", self.default_view) if app.user.is_staff else "Covers"
        self._pending = None
        self._columns = 0

        self.toolbar = widgets.row(self.body)
        self.toolbar.pack(fill="x", pady=(0, 12))
        self.search = widgets.entry(self.toolbar, "Search title, author, ISBN, barcode…", 300)
        self.search.pack(side="left")
        self.search.bind("<KeyRelease>", self._typed)
        self.genre = widgets.option(
            self.toolbar, ["All genres", *self.services.catalog.genres()], self._filtered, 150
        )
        self.genre.pack(side="left", padx=8)
        self.sort = widgets.option(self.toolbar, list(SORT_CHOICES), self._filtered, 138)
        self.sort.pack(side="left")
        self.available = ctk.CTkSwitch(
            self.toolbar,
            text="Available",
            command=self._filtered,
            font=theme.font(12),
            text_color=theme.TEXT,
            progress_color=theme.ACCENT,
        )
        self.available.pack(side="left", padx=12)

        self.area = widgets.row(self.body)
        self.area.pack(fill="both", expand=True)
        self.panel = BookPanel(self.area, app, self)
        self.main = widgets.row(self.area)
        self.main.pack(side="left", fill="both", expand=True)

        self.pager = widgets.row(self.main)
        self.pager.pack(side="bottom", fill="x", pady=(8, 0))
        self.results = widgets.row(self.main)
        self.results.pack(fill="both", expand=True)
        self.results.bind("<Configure>", self._resized)

    # ---- filtering and paging

    def _typed(self, _event=None):
        if self._pending:
            self.after_cancel(self._pending)
        self._pending = self.after(220, self._filtered)

    def _filtered(self, *_):
        self.offset = 0
        self.app.reload()

    def _resized(self, event):
        columns = self._fit(event.width)
        if self.view == "Covers" and self._columns and columns != self._columns:
            self.app.reload()

    def _fit(self, width: int) -> int:
        return max(2, int((width / theme.scaling(self) - 24) // (CARD_WIDTH + 12)))

    def page_size(self) -> int:
        return PAGE_SIZE if self.view == "Covers" else 500

    def find(self) -> list[dict]:
        genre = self.genre.get()
        books, self.total = self.services.catalog.search(
            self.search.get(),
            genre="" if genre == "All genres" else genre,
            available_only=bool(self.available.get()),
            sort=SORT_CHOICES[self.sort.get()],
            descending=self.sort.get() in ("Newest", "Year", "Most available"),
            limit=self.page_size(),
            offset=self.offset,
        )
        self.subtitle_label.configure(text=f"{self.total} title{'s' * (self.total != 1)}")
        return books

    # ---- rendering

    def refresh(self):
        books = self.find()
        self.show_results(books)
        self.draw_pager()
        if self.panel.winfo_ismapped() and self.panel.book_id:
            if any(b["id"] == self.panel.book_id for b in books):
                self.panel.show(self.panel.book_id)
            else:
                self.close_panel()

    def show_results(self, books):
        self.draw_grid(books)

    def draw_grid(self, books):
        widgets.clear(self.results)
        grid = ctk.CTkScrollableFrame(self.results, fg_color="transparent")
        grid.pack(fill="both", expand=True)
        if not books:
            widgets.label(
                grid, "No books match. Try fewer filters.", color=theme.MUTED, anchor="center"
            ).pack(pady=60)
            return
        self.update_idletasks()
        self._columns = self._fit(self.results.winfo_width())
        for i, book in enumerate(books):
            self._card(grid, book).grid(
                row=i // self._columns, column=i % self._columns, padx=6, pady=6, sticky="n"
            )

    def _card(self, grid, book):
        card = widgets.card(grid, width=CARD_WIDTH)
        picture = ctk.CTkLabel(card, text="", image=self.app.cover(book, 138))
        picture.pack(padx=12, pady=(12, 6))
        title = book["title"]
        name = widgets.label(
            card, title if len(title) <= 21 else title[:20] + "…", 13, "bold", width=138, height=20
        )
        name.pack(padx=12)
        author = book["authors"]
        by = widgets.label(
            card,
            author if len(author) <= 24 else author[:23] + "…",
            11,
            color=theme.MUTED,
            width=138,
            height=18,
        )
        by.pack(padx=12)
        text, color = availability(book)
        state = widgets.label(card, f"● {text}", 11, color=color, width=138, height=18)
        state.pack(padx=12, pady=(2, 10))
        for widget in (card, picture, name, by, state):
            widget.bind("<Button-1>", lambda _e, i=book["id"]: self.app.run(self.show_book, i))
            widget.configure(cursor="hand2")
        return card

    def draw_pager(self):
        widgets.clear(self.pager)
        size = self.page_size()
        if self.total <= size:
            return
        pages = (self.total - 1) // size + 1
        current = self.offset // size + 1

        def move(step):
            self.offset = max(0, min((pages - 1) * size, self.offset + step * size))
            self.app.reload()

        widgets.button(self.pager, "Next  ›", lambda: move(1), height=30).pack(side="right")
        widgets.label(self.pager, f"Page {current} of {pages}", 12, color=theme.MUTED).pack(
            side="right", padx=10
        )
        widgets.button(self.pager, "‹  Previous", lambda: move(-1), height=30).pack(side="right")

    # ---- side panel

    def show_book(self, book_id: int):
        if not self.panel.winfo_ismapped():
            self.panel.pack(side="right", fill="y", padx=(14, 0), before=self.main)
            self.update_idletasks()
            if self.view == "Covers":
                self.app.reload()
        self.panel.show(book_id)

    def close_panel(self):
        self.panel.pack_forget()
        self.panel.book_id = None
        self.update_idletasks()
        if self.view == "Covers":
            self.app.reload()
