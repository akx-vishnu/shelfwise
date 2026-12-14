"""Staff catalogue: covers or table, editing, CSV import/export and labels."""

from pathlib import Path
from tkinter import filedialog

from ...services import ShelfwiseError, documents, lookup
from ...services.importer import write_csv, write_template
from .. import theme, widgets
from .pickers import pick_member
from .shelf import ShelfPage

CSV_TYPES = [("CSV files", "*.csv"), ("All files", "*.*")]
COLUMNS = [
    ("title", "Title", 250),
    ("authors", "Author", 180),
    ("genre", "Genre", 110),
    ("year", "Year", 60, "center"),
    ("isbn", "ISBN", 115),
    ("available", "Available", 80, "center"),
]


class CatalogPage(ShelfPage):
    title = "Catalogue"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.table = None
        widgets.button(self.actions, "+  Add book", self.edit_book, "primary").pack(side="right")
        widgets.button(self.actions, "Import CSV", self.import_csv).pack(side="right", padx=8)
        widgets.button(self.actions, "Export", self.export_csv).pack(side="right")
        switch = widgets.segmented(self.toolbar, ["Covers", "Table"], self.set_view)
        switch.set(self.view)
        switch.pack(side="right")

    def set_view(self, view: str):
        self.view = view
        self.app.prefs["view"] = view
        self.offset = 0
        widgets.clear(self.results)
        self.table = None
        self.app.reload()

    def show_results(self, books):
        if self.view == "Covers":
            self.table = None
            return self.draw_grid(books)
        if self.table is None or not self.table.winfo_exists():
            widgets.clear(self.results)
            bar = widgets.row(self.results)
            bar.pack(side="bottom", fill="x", pady=(8, 0))
            widgets.button(bar, "Print labels", self._labels_selected).pack(side="left")
            widgets.button(bar, "Remove selected", self._delete_selected, "danger").pack(
                side="left", padx=8
            )
            widgets.label(bar, "Ctrl or Shift-click selects several.", 11, color=theme.MUTED).pack(
                side="left"
            )
            self.table = widgets.Table(
                self.results,
                COLUMNS,
                multiple=True,
                on_select=self._selected,
                empty="No books match. Try fewer filters.",
            )
            self.table.pack(fill="both", expand=True)
        self.table.set_rows(
            books,
            lambda b: (
                b["title"],
                b["authors"],
                b["genre"],
                b["year"] or "",
                b["isbn"] or "",
                f"{b['available_copies']}/{b['total_copies']}",
            ),
            lambda b: "" if b["available_copies"] else "warn",
        )

    def _selected(self, rows):
        if len(rows) == 1 and rows[0]["id"] != self.panel.book_id:
            self.app.run(self.show_book, rows[0]["id"])

    def _ids(self) -> list[int]:
        ids = [b["id"] for b in self.table.selected()] if self.table else []
        if not ids:
            raise ShelfwiseError("Select one or more books first.")
        return ids

    def _labels_selected(self):
        self.print_labels(self._ids())

    def _delete_selected(self):
        self.delete(self._ids())

    # ---- create and edit

    def edit_book(self, book_id: int | None = None):
        catalog = self.services.catalog
        book = catalog.get(book_id) if book_id else {}
        cover: dict = {}
        fields = [
            ("isbn", "ISBN (optional)", "entry", book.get("isbn") or ""),
            ("year", "Year", "entry", book.get("year") or ""),
            ("title", "Title", "entry", book.get("title", "")),
            ("authors", "Author(s), separated by commas", "entry", book.get("authors", "")),
            ("genre", "Genre", "entry", book.get("genre", "")),
            ("publisher", "Publisher", "entry", book.get("publisher", "")),
            ("description", "Description", "text", book.get("description", "")),
        ]
        if not book_id:
            fields += [("copies", "Copies", "entry", 1), ("shelf", "Shelf", "entry", "")]

        def save(values):
            count = str(values.get("copies", "0")).strip()
            if not count.isdigit() or int(count) > 50:
                raise ShelfwiseError("Copies must be a number up to 50.")
            saved = catalog.save_book(
                self.user,
                values,
                book_id=book_id,
                copies=int(count),
                shelf=values.get("shelf", ""),
            )
            if cover.get("bytes"):
                catalog.set_cover(self.user, saved, cover["bytes"])
                self.app.forget_cover(saved)
            if not book_id:
                self.app.forget_cover(saved)
            self.app.toast("Book saved", "good")
            self.app.reload()
            self.show_book(saved)

        form = _BookForm(self.app, "Edit book" if book_id else "Add a book", fields, save)
        widgets.button(
            form.footer, "Fill from ISBN", lambda: self._lookup(form, cover), height=34
        ).pack(side="left")

    def _lookup(self, form, cover: dict):
        code = form.values()["isbn"]
        form.error.configure(
            text="Looking it up on Open Library…", text_color=theme.pick(theme.MUTED)
        )

        def done(result, error):
            if not form.winfo_exists():
                return
            form.error.configure(text="", text_color=theme.pick(theme.BAD))
            if error:
                message = str(error) if isinstance(error, ShelfwiseError) else "The lookup failed."
                form.error.configure(text=message)
                return
            cover["bytes"] = result.pop("cover")
            for key, value in result.items():
                if value and key in form.widgets:
                    form.widgets[key].delete(0, "end")
                    form.widgets[key].insert(0, value)

        self.app.background(lambda: lookup.lookup(code), done)

    def add_copies(self, book_id: int):
        def save(values):
            if not values["count"].isdigit():
                raise ShelfwiseError("Enter how many copies.")
            codes = self.services.catalog.add_copies(
                self.user, book_id, int(values["count"]), values["shelf"]
            )
            self.app.toast(f"Added {', '.join(codes[:3])}{'…' if len(codes) > 3 else ''}", "good")
            self.app.reload()

        widgets.Form(
            self.app,
            "Add copies",
            [("count", "How many", "entry", 1), ("shelf", "Shelf", "entry", "")],
            save,
            "Add",
        )

    def set_copy_status(self, copy_id: int, status: str):
        value = "in_service" if status == "available" else status
        self.app.run(self.services.catalog.set_copy_status, self.user, copy_id, value)
        self.app.reload()

    def choose_cover(self, book_id: int):
        path = filedialog.askopenfilename(
            title="Choose a cover image",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")],
        )
        if not path:
            return
        if Path(path).stat().st_size > 10_000_000:
            raise ShelfwiseError("Choose an image under 10 MB.")
        self.services.catalog.set_cover(self.user, book_id, Path(path).read_bytes())
        self.app.forget_cover(book_id)
        self.app.reload()

    def reserve_for(self, book_id: int):
        def chosen(member):
            result = self.services.circulation.reserve(self.user, book_id, member["id"])
            state = "ready to collect" if result["status"] == "ready" else "queued"
            self.app.toast(f"Reserved for {member['full_name']}: {state}", "good")
            self.app.reload()

        pick_member(self.app, chosen)

    # ---- removing, printing, CSV

    def delete(self, book_ids: list[int]):
        """No confirmation box: removal is reversible from the Undo button."""
        catalog = self.services.catalog
        catalog.delete_books(self.user, book_ids)
        if self.panel.book_id in book_ids:
            self.close_panel()
        self.app.reload()

        def undo():
            self.app.run(catalog.restore_books, self.user, book_ids, success="Restored")
            self.app.reload()

        count = len(book_ids)
        self.app.toast(f"Removed {count} book{'s' * (count != 1)}", "info", ("Undo", undo))

    def print_labels(self, book_ids: list[int]):
        catalog = self.services.catalog
        copies = []
        for book_id in book_ids:
            title = catalog.get(book_id)["title"]
            copies += [
                {**c, "title": title}
                for c in catalog.copies(book_id)
                if c["state"] not in ("lost", "withdrawn")
            ]
        path = self.app.documents_dir() / "labels.pdf"
        self.app.open_file(documents.labels_pdf(copies, path))

    def export_csv(self):
        path = filedialog.asksaveasfilename(
            title="Export catalogue",
            defaultextension=".csv",
            initialfile="catalogue.csv",
            filetypes=CSV_TYPES,
        )
        if not path:
            return
        books, _ = self.services.catalog.search(limit=100_000)
        write_csv(
            path,
            ["isbn", "title", "authors", "genre", "year", "publisher", "copies", "available"],
            [
                [
                    b["isbn"],
                    b["title"],
                    b["authors"],
                    b["genre"],
                    b["year"],
                    b["publisher"],
                    b["total_copies"],
                    b["available_copies"],
                ]
                for b in books
            ],
        )
        self.app.toast(f"Exported {len(books)} books", "good")

    def import_csv(self):
        modal = widgets.Modal(self.app, "Import books from CSV", 720)
        widgets.label(
            modal.body,
            "Required columns: title, authors, genre. Optional: isbn, year, publisher, "
            "copies, shelf. Nothing is saved until you confirm the preview.",
            12,
            color=theme.MUTED,
            wraplength=660,
        ).pack(fill="x")
        table = widgets.Table(
            modal.body,
            [
                ("line", "Row", 45, "center"),
                ("title", "Title", 220),
                ("authors", "Author", 140),
                ("status", "What will happen", 260),
            ],
            empty="Choose a file to preview it.",
            height=9,
        )
        table.pack(fill="both", expand=True, pady=10)
        state: dict = {}

        def choose():
            path = filedialog.askopenfilename(title="Choose a CSV file", filetypes=CSV_TYPES)
            if not path:
                return
            try:
                rows = self.services.importer.preview(self.user, path)
            except ShelfwiseError as exc:
                modal.error.configure(text=str(exc))
                return
            modal.error.configure(text="")
            state["rows"] = rows
            table.set_rows(
                [{"id": r.line, "row": r} for r in rows],
                lambda x: (
                    x["row"].line,
                    x["row"].data.get("title", ""),
                    x["row"].data.get("authors", ""),
                    f"Skip: {x['row'].error}"
                    if x["row"].error
                    else f"{x['row'].action.capitalize()} ({x['row'].copies} copies)",
                ),
                lambda x: "bad" if x["row"].error else "",
            )
            good = sum(r.action != "error" for r in rows)
            confirm.configure(text=f"Import {good} rows", state="normal" if good else "disabled")

        def commit():
            books, copies = self.services.importer.commit(self.user, state["rows"])
            self.app.toast(f"Imported {books} new books and {copies} copies", "good")
            self.app.go("books")

        def template():
            path = filedialog.asksaveasfilename(
                defaultextension=".csv", initialfile="books-template.csv", filetypes=CSV_TYPES
            )
            if path:
                write_template(path)

        confirm = widgets.button(
            modal.footer, "Import", lambda: modal.submit(commit), "primary", width=160
        )
        confirm.configure(state="disabled")
        confirm.pack(side="right")
        widgets.button(modal.footer, "Choose file…", choose).pack(side="right", padx=8)
        widgets.button(modal.footer, "Download template", template, "ghost").pack(side="left")


class _BookForm(widgets.Form):
    """The add/edit form in two columns, so it fits on a small screen."""

    def __init__(self, app, title, fields, on_submit):
        short = {"isbn", "genre", "publisher", "year", "copies", "shelf"}
        super().__init__(app, title, fields, on_submit, width=500)
        children = self.body.winfo_children()
        pairs = list(zip(children[::2], children[1::2], strict=True))
        for child in children:
            child.pack_forget()  # Tk cannot mix pack and grid in one frame
        line, column = 0, 0
        for (name, widget), (key, *_) in zip(pairs, fields, strict=True):
            span = 1 if key in short else 2
            if column and span == 2:
                line, column = line + 2, 0
            name.grid(row=line, column=column, columnspan=span, sticky="ew", padx=4, pady=(6, 1))
            widget.configure(width=200)
            widget.grid(row=line + 1, column=column, columnspan=span, sticky="ew", padx=4)
            column += span
            if column >= 2:
                line, column = line + 2, 0
        self.body.grid_columnconfigure((0, 1), weight=1, uniform="field")
