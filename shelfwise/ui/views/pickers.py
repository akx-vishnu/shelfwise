"""Search-and-pick dialogs for when there is no scanner to hand."""

from .. import widgets


def _picker(app, title, placeholder, columns, find, values, on_pick):
    modal = widgets.Modal(app, title, 600)
    search = widgets.entry(modal.body, placeholder, 540)
    search.pack(fill="x")

    def choose(row):
        modal.submit(lambda: on_pick(row))

    table = widgets.Table(modal.body, columns, on_open=choose, empty="No matches.", height=8)
    table.pack(fill="both", expand=True, pady=10)

    def refresh(_event=None):
        table.set_rows(app.run(find, search.get()) or [], values)

    def first(_event=None):
        items = table.tree.get_children()
        if items:
            choose(table.rows[(table.tree.selection() or items)[0]])

    search.bind("<KeyRelease>", refresh)
    search.bind("<Return>", first)
    widgets.button(modal.footer, "Choose", first, "primary").pack(side="right")
    widgets.button(modal.footer, "Cancel", modal.close, "ghost").pack(side="right", padx=8)
    refresh()
    modal.after(80, lambda: search.winfo_exists() and search.focus_set())


def pick_member(app, on_pick):
    _picker(
        app,
        "Choose a member",
        "Name, member code, username or email",
        [("name", "Name", 220), ("code", "Code", 90), ("loans", "On loan", 80, "center")],
        lambda text: app.services.accounts.members(app.user, text)[:50],
        lambda m: (m["full_name"], m["member_code"], m["open_loans"]),
        on_pick,
    )


def pick_copy(app, on_pick):
    """Pick a book; its first free (or held) copy is used."""

    def chosen(book):
        copies = app.services.catalog.copies(book["id"])
        free = [c for c in copies if c["state"] == "available"] or [
            c for c in copies if c["state"] == "held"
        ]
        if free:
            on_pick(free[0]["barcode"])
        else:
            app.toast("Every copy of that book is out.", "bad")

    _picker(
        app,
        "Choose a book",
        "Title, author or ISBN",
        [("title", "Title", 250), ("authors", "Author", 160), ("free", "Free", 60, "center")],
        lambda text: app.services.catalog.search(text, limit=50)[0],
        lambda b: (b["title"], b["authors"], b["available_copies"]),
        chosen,
    )
