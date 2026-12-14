"""Ctrl+K: jump to any page, action, book or member by typing."""

import customtkinter as ctk

from . import theme, widgets

LIMIT = 8


class CommandPalette(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(
            app, fg_color=theme.SURFACE, corner_radius=14, border_width=2, border_color=theme.ACCENT
        )
        self.app = app
        self.items: list[tuple] = []
        self.index = 0
        self.place(relx=0.5, rely=0.14, anchor="n")
        self.lift()
        self.search = widgets.entry(self, "Type a page, book, author or member…", width=560)
        self.search.pack(padx=12, pady=(12, 6))
        self.list = widgets.row(self)
        self.list.pack(fill="x", padx=8, pady=(0, 10))
        self.search.bind("<KeyRelease>", self._key)
        self.search.bind("<Down>", lambda _e: self._move(1))
        self.search.bind("<Up>", lambda _e: self._move(-1))
        self.search.bind("<Return>", lambda _e: self._choose(self.index))
        self.after(60, self.search.focus_set)
        self._fill("")

    def _key(self, event) -> None:
        if event.keysym not in ("Up", "Down", "Return", "Escape"):
            self.app.run(self._fill, self.search.get())

    def _commands(self) -> list[tuple]:
        app = self.app
        out = [(f"Go to {name}", "page", lambda k=key: app.go(k)) for key, _, name, _ in app.pages]
        if app.user.is_staff:
            out += [
                ("Add a book", "action", lambda: app.go("books").edit_book()),
                ("Add a member", "action", lambda: app.go("members").add_member()),
                ("Import books from CSV", "action", lambda: app.go("books").import_csv()),
            ]
        out += [
            ("Switch light / dark theme", "action", app.toggle_theme),
            ("Sign out", "action", app.sign_out),
        ]
        return out

    def _fill(self, query: str) -> None:
        text = query.strip().casefold()
        found = [c for c in self._commands() if text in c[0].casefold()]
        if len(text) >= 2:
            app, services = self.app, self.app.services
            page = "books" if app.user.is_staff else "discover"
            books, _ = services.catalog.search(query, limit=5)
            found += [
                (
                    f"{b['title']}  —  {b['authors']}",
                    "book",
                    lambda i=b["id"]: app.go(page).show_book(i),
                )
                for b in books
            ]
            if app.user.is_staff:
                found += [
                    (
                        f"{m['full_name']}  ·  {m['member_code']}",
                        "member",
                        lambda i=m["id"]: app.go("members").show_member(i),
                    )
                    for m in services.accounts.members(app.user, query)[:4]
                ]
                found.sort(key=lambda c: c[1] in ("page", "action"))
        self.items, self.index = found[:LIMIT], 0
        self._show_items()

    def _show_items(self) -> None:
        widgets.clear(self.list)
        for i, (text, kind, _) in enumerate(self.items):
            line = ctk.CTkButton(
                self.list,
                text=f"{text[:64]}",
                anchor="w",
                height=34,
                corner_radius=8,
                fg_color=theme.ACCENT_SOFT if i == self.index else "transparent",
                hover_color=theme.SURFACE_2,
                text_color=theme.TEXT,
                font=theme.font(13),
                command=lambda n=i: self._choose(n),
            )
            line.pack(fill="x", padx=4)
            widgets.label(
                line, kind, 11, color=theme.MUTED, fg_color="transparent", height=18
            ).place(relx=1.0, rely=0.5, x=-10, anchor="e")
        if not self.items:
            widgets.label(self.list, "No matches", color=theme.MUTED).pack(padx=16, pady=8)

    def _move(self, step: int) -> str:
        if self.items:
            self.index = (self.index + step) % len(self.items)
            self._show_items()
        return "break"

    def _choose(self, index: int) -> None:
        if 0 <= index < len(self.items):
            action = self.items[index][2]
            self.close()
            self.app.run(action)

    def close(self) -> None:
        self.app.palette = None
        widgets.destroy(self)
