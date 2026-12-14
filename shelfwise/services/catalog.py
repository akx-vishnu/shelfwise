"""Books, authors, genres, copies and covers."""

import io

from PIL import Image

from . import isbn as isbn_rules
from .base import STAFF, Service, User, clean, like, require
from .errors import ShelfwiseError

SORTS = {
    "title": "title",
    "author": "authors",
    "genre": "genre",
    "year": "year",
    "available": "available_copies",
    "newest": "created_at",
}
COVER_SIZE = (320, 480)


class Catalog(Service):
    def __init__(self, db, clock, circulation):
        super().__init__(db, clock)
        self.circulation = circulation

    # ---- reading

    def search(
        self,
        query: str = "",
        *,
        genre: str = "",
        available_only: bool = False,
        sort: str = "title",
        descending: bool = False,
        limit: int = 500,
        offset: int = 0,
    ) -> tuple[list[dict], int]:
        """Matching books and the total count before paging."""
        where, args = ["deleted_at IS NULL"], []
        if query.strip():
            where.append(
                "(title LIKE %s OR authors LIKE %s OR isbn LIKE %s OR genre LIKE %s "
                "OR id IN (SELECT book_id FROM copies WHERE barcode = %s))"
            )
            args += [like(query)] * 4 + [query.strip()]
        if genre:
            where.append("genre = %s")
            args.append(genre)
        if available_only:
            where.append("available_copies > 0")
        clause = " AND ".join(where)
        # Only whitelisted column names ever reach ORDER BY.
        order = f"{SORTS.get(sort, 'title')} {'DESC' if descending else 'ASC'}, id"
        total = self.db.scalar(f"SELECT COUNT(*) FROM v_books WHERE {clause}", args)
        rows = self.db.query(
            f"SELECT * FROM v_books WHERE {clause} ORDER BY {order} LIMIT %s OFFSET %s",
            [*args, int(limit), int(offset)],
        )
        return rows, total

    def get(self, book_id: int) -> dict:
        book = self.db.one("SELECT * FROM v_books WHERE id = %s", (book_id,))
        if not book:
            raise ShelfwiseError("That book no longer exists.")
        book["description"] = (
            self.db.scalar("SELECT description FROM books WHERE id = %s", (book_id,)) or ""
        )
        return book

    def copies(self, book_id: int) -> list[dict]:
        return self.db.query(
            "SELECT c.*, u.full_name AS holder FROM v_copies c "
            "LEFT JOIN users u ON u.id = c.member_id WHERE c.book_id = %s ORDER BY c.id",
            (book_id,),
        )

    def genres(self) -> list[str]:
        return [r["name"] for r in self.db.query("SELECT name FROM genres ORDER BY name")]

    def history(self, actor: User, book_id: int, limit: int = 20) -> list[dict]:
        require(actor, *STAFF)
        return self.db.query(
            "SELECT * FROM v_loans WHERE book_id = %s ORDER BY issued_at DESC LIMIT %s",
            (book_id, limit),
        )

    def also_borrowed(self, book_id: int, limit: int = 4) -> list[dict]:
        """Books borrowed by the people who borrowed this one, most shared readers first."""
        return self.db.query(
            "SELECT v.id, v.title, v.authors, x.readers FROM ("
            "  SELECT c2.book_id, COUNT(DISTINCT l2.member_id) AS readers"
            "  FROM loans l1"
            "  JOIN copies c1 ON c1.id = l1.copy_id AND c1.book_id = %s"
            "  JOIN loans l2 ON l2.member_id = l1.member_id"
            "  JOIN copies c2 ON c2.id = l2.copy_id AND c2.book_id <> %s"
            "  GROUP BY c2.book_id"
            ") x JOIN v_books v ON v.id = x.book_id AND v.deleted_at IS NULL "
            "ORDER BY x.readers DESC, v.title LIMIT %s",
            (book_id, book_id, limit),
        )

    def cover(self, book_id: int) -> bytes | None:
        return self.db.scalar("SELECT cover FROM books WHERE id = %s", (book_id,))

    # ---- writing

    def _named_id(self, table: str, name: str) -> int:
        """Find or create a row in `genres` or `authors` (table names are never user input)."""
        row = self.db.one(f"SELECT id FROM {table} WHERE name = %s", (name,))
        return (
            row["id"] if row else self.db.insert(f"INSERT INTO {table} (name) VALUES (%s)", (name,))
        )

    def validate(self, data: dict) -> dict:
        """Check and normalise book fields. `authors` is comma- or semicolon-separated."""
        raw_authors = str(data.get("authors") or "").replace(";", ",").split(",")
        authors = [clean(a, "Author", 120) for a in raw_authors if a.strip()]
        if not authors:
            raise ShelfwiseError("Author is required.")
        year_text = str(data.get("year") or "").strip()
        year = None
        if year_text:
            if not year_text.isdigit() or not 0 < int(year_text) <= self.today().year + 1:
                raise ShelfwiseError(f"Year '{year_text}' is not valid.")
            year = int(year_text)
        return {
            "isbn": isbn_rules.normalise(data.get("isbn", "")),
            "title": clean(data.get("title", ""), "Title", 200),
            "authors": authors,
            "genre": clean(data.get("genre", ""), "Genre", 60),
            "publisher": clean(data.get("publisher", ""), "Publisher", 120, required=False),
            "year": year,
            "description": str(data.get("description") or "").strip()[:4000],
        }

    def save_book(
        self,
        actor: User,
        data: dict,
        *,
        book_id: int | None = None,
        copies: int = 0,
        shelf: str = "",
    ) -> int:
        require(actor, *STAFF)
        book = self.validate(data)
        with self.db.transaction():
            if book["isbn"]:
                other = self.db.one(
                    "SELECT title FROM books WHERE isbn = %s AND id <> %s",
                    (book["isbn"], book_id or 0),
                )
                if other:
                    raise ShelfwiseError(f"That ISBN already belongs to '{other['title']}'.")
            values = (
                book["isbn"],
                book["title"],
                self._named_id("genres", book["genre"]),
                book["publisher"],
                book["year"],
                book["description"],
            )
            if book_id is None:
                book_id = self.db.insert(
                    "INSERT INTO books (isbn, title, genre_id, publisher, year, description, "
                    "created_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (*values, self.now()),
                )
                self.log(actor, "catalog", f"Added '{book['title']}'")
            else:
                self.db.execute(
                    "UPDATE books SET isbn = %s, title = %s, genre_id = %s, publisher = %s, "
                    "year = %s, description = %s WHERE id = %s",
                    (*values, book_id),
                )
                self.log(actor, "catalog", f"Edited '{book['title']}'")
            self.db.execute("DELETE FROM book_authors WHERE book_id = %s", (book_id,))
            for position, name in enumerate(book["authors"]):
                self.db.execute(
                    "INSERT IGNORE INTO book_authors (book_id, author_id, position) "
                    "VALUES (%s, %s, %s)",
                    (book_id, self._named_id("authors", name), position),
                )
            if copies:
                self.add_copies(actor, book_id, copies, shelf)
        return book_id

    def add_copies(self, actor: User, book_id: int, count: int, shelf: str = "") -> list[str]:
        require(actor, *STAFF)
        if not 1 <= count <= 50:
            raise ShelfwiseError("Add between 1 and 50 copies at a time.")
        shelf = clean(shelf, "Shelf", 20, required=False)
        barcodes = []
        with self.db.transaction():
            if not self.db.one("SELECT id FROM books WHERE id = %s", (book_id,)):
                raise ShelfwiseError("That book no longer exists.")
            for _ in range(count):
                # A unique placeholder first; the real barcode comes from the new id.
                copy_id = self.db.insert(
                    "INSERT INTO copies (book_id, barcode, shelf, added_at) "
                    "VALUES (%s, CONCAT('tmp', CONNECTION_ID()), %s, %s)",
                    (book_id, shelf, self.now()),
                )
                barcode = f"SW{copy_id:06d}"
                self.db.execute("UPDATE copies SET barcode = %s WHERE id = %s", (barcode, copy_id))
                barcodes.append(barcode)
                self.circulation.allocate_copy(copy_id)
            self.log(actor, "catalog", f"Added {count} copies of book {book_id}")
        return barcodes

    def set_copy_status(self, actor: User, copy_id: int, status: str) -> None:
        require(actor, *STAFF)
        if status not in ("in_service", "lost", "withdrawn"):
            raise ShelfwiseError("Unknown copy status.")
        with self.db.transaction():
            copy = self.db.one("SELECT * FROM copies WHERE id = %s FOR UPDATE", (copy_id,))
            if not copy:
                raise ShelfwiseError("That copy no longer exists.")
            if self.db.one("SELECT id FROM loans WHERE open_copy_id = %s", (copy_id,)):
                raise ShelfwiseError("Return this copy before changing its status.")
            self.db.execute("UPDATE copies SET status = %s WHERE id = %s", (status, copy_id))
            if status == "in_service":
                self.circulation.allocate_copy(copy_id)
            else:
                self.circulation.release_hold(copy_id)
            self.log(actor, "catalog", f"Copy {copy['barcode']} marked {status.replace('_', ' ')}")

    def delete_books(self, actor: User, book_ids: list[int]) -> int:
        """Hide books (undo with `restore_books`). Refuses anything on loan or reserved."""
        require(actor, *STAFF)
        with self.db.transaction():
            for book_id in book_ids:
                book = self.db.one(
                    "SELECT title FROM books WHERE id = %s AND deleted_at IS NULL FOR UPDATE",
                    (book_id,),
                )
                if not book:
                    raise ShelfwiseError("That book was already removed.")
                busy = self.db.scalar(
                    "SELECT (SELECT COUNT(*) FROM v_loans WHERE book_id = %s "
                    "AND returned_at IS NULL) + (SELECT COUNT(*) FROM reservations "
                    "WHERE book_id = %s AND status IN ('waiting', 'ready'))",
                    (book_id, book_id),
                )
                if busy:
                    raise ShelfwiseError(f"'{book['title']}' is on loan or reserved.")
                self.db.execute(
                    "UPDATE books SET deleted_at = %s WHERE id = %s", (self.now(), book_id)
                )
                self.log(actor, "catalog", f"Removed '{book['title']}'")
        return len(book_ids)

    def restore_books(self, actor: User, book_ids: list[int]) -> None:
        require(actor, *STAFF)
        with self.db.transaction():
            for book_id in book_ids:
                self.db.execute("UPDATE books SET deleted_at = NULL WHERE id = %s", (book_id,))
            self.log(actor, "catalog", f"Restored {len(book_ids)} book(s)")

    def set_cover(self, actor: User, book_id: int, raw: bytes) -> None:
        """Re-encode any image as a small JPEG before storing it."""
        require(actor, *STAFF)
        try:
            image = Image.open(io.BytesIO(raw)).convert("RGB")
        except (OSError, ValueError, Image.DecompressionBombError):
            raise ShelfwiseError("That file is not an image Shelfwise can read.") from None
        image.thumbnail(COVER_SIZE, Image.Resampling.LANCZOS)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=85)
        self.db.execute("UPDATE books SET cover = %s WHERE id = %s", (out.getvalue(), book_id))
