"""CSV import (preview first, then all-or-nothing) and export."""

import csv
from dataclasses import dataclass, field
from pathlib import Path

from .base import STAFF, User, require
from .catalog import Catalog
from .errors import ShelfwiseError

COLUMNS = ["isbn", "title", "authors", "genre", "year", "publisher", "copies", "shelf"]
REQUIRED = {"title", "authors", "genre"}
MAX_ROWS = 2000


@dataclass
class ImportRow:
    line: int
    data: dict
    error: str = ""
    action: str = "new"  # new | add copies | error
    book_id: int | None = None
    copies: int = 1
    values: dict = field(default_factory=dict)


def _read(path: Path) -> list[list[str]]:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            with open(path, newline="", encoding=encoding) as handle:
                return list(csv.reader(handle))
        except UnicodeDecodeError:
            continue
        except (OSError, csv.Error) as exc:
            raise ShelfwiseError(f"Couldn't read the file: {exc}") from None
    raise ShelfwiseError("Couldn't read the file's text encoding. Save it as UTF-8.")


class Importer:
    def __init__(self, catalog: Catalog):
        self.catalog = catalog

    def preview(self, actor: User, path: str | Path) -> list[ImportRow]:
        """Validate every row without writing anything."""
        require(actor, *STAFF)
        lines = _read(Path(path))
        if not lines:
            raise ShelfwiseError("The file is empty.")
        header = [h.strip().lower() for h in lines[0]]
        header = ["authors" if h == "author" else h for h in header]
        if missing := REQUIRED - set(header):
            raise ShelfwiseError(f"Missing column(s): {', '.join(sorted(missing))}.")
        rows: list[ImportRow] = []
        seen: set = set()
        for number, cells in enumerate(lines[1:], start=2):
            if not any(c.strip() for c in cells):
                continue
            data = {name: (cells[i] if i < len(cells) else "") for i, name in enumerate(header)}
            rows.append(self._check(number, data, seen))
            if len(rows) > MAX_ROWS:
                raise ShelfwiseError(f"Import at most {MAX_ROWS} rows at a time.")
        if not rows:
            raise ShelfwiseError("The file has no data rows.")
        return rows

    def _check(self, number: int, data: dict, seen: set) -> ImportRow:
        row = ImportRow(number, data)
        try:
            row.values = self.catalog.validate(data)
            copies = str(data.get("copies") or "1").strip()
            if not copies.isdigit() or not 1 <= int(copies) <= 50:
                raise ShelfwiseError("Copies must be 1-50.")
            row.copies = int(copies)
            if len(str(data.get("shelf") or "").strip()) > 20:
                raise ShelfwiseError("Shelf must be at most 20 characters.")
            code = row.values["isbn"]
            key = code or (row.values["title"].lower(), row.values["authors"][0].lower())
            if key in seen:
                raise ShelfwiseError("Duplicate of an earlier row.")
            seen.add(key)
            if code:
                existing = self.catalog.db.one(
                    "SELECT id, deleted_at FROM books WHERE isbn = %s", (code,)
                )
                if existing and existing["deleted_at"]:
                    raise ShelfwiseError("This ISBN belongs to a removed book.")
            else:
                existing = self.catalog.db.one(
                    "SELECT id, deleted_at FROM v_books "
                    "WHERE title = %s AND FIND_IN_SET(%s, REPLACE(authors, ', ', ',')) "
                    "AND deleted_at IS NULL LIMIT 1",
                    (row.values["title"], row.values["authors"][0]),
                )
            if existing:
                row.action, row.book_id = "add copies", existing["id"]
        except ShelfwiseError as exc:
            row.action, row.error = "error", str(exc)
        return row

    def commit(self, actor: User, rows: list[ImportRow]) -> tuple[int, int]:
        """Import the valid rows in one transaction. Returns (books, copies) added."""
        require(actor, *STAFF)
        books = copies = 0
        with self.catalog.db.transaction():
            for row in rows:
                if row.action == "error":
                    continue
                shelf = str(row.data.get("shelf") or "")
                if row.action == "new":
                    self.catalog.save_book(actor, row.data, copies=row.copies, shelf=shelf)
                    books += 1
                else:
                    self.catalog.add_copies(actor, row.book_id, row.copies, shelf)
                copies += row.copies
            self.catalog.log(actor, "import", f"Imported {books} book(s), {copies} copies")
        return books, copies


def safe_cell(value) -> str:
    """Stop spreadsheet programs treating exported text as a formula."""
    text = "" if value is None else str(value)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def write_csv(path: str | Path, header: list[str], rows: list[list]) -> None:
    try:
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(header)
            writer.writerows([[safe_cell(v) for v in row] for row in rows])
    except OSError as exc:
        raise ShelfwiseError(f"Couldn't save the file: {exc}") from None


def write_template(path: str | Path) -> None:
    example = ["9780141439518", "Pride and Prejudice", "Jane Austen", "Classic", "1813"]
    write_csv(path, COLUMNS, [[*example, "Penguin", "2", "A-1"]])
