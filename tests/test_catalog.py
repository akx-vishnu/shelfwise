import io

import pytest
from PIL import Image

from shelfwise.services import ShelfwiseError


def test_search_matches_literally(app, make_book):
    make_book("100% Proof", authors="A. Writer")
    make_book("Ender's Game", authors="Orson Scott Card")
    assert [b["title"] for b in app.catalog.search("100%")[0]] == ["100% Proof"]
    assert app.catalog.search("' OR '1'='1")[1] == 0
    assert app.catalog.search("ender's")[1] == 1
    assert app.catalog.search("card", sort="title; DROP TABLE books")[1] == 1


def test_search_by_barcode_genre_and_availability(app, admin, make_book, make_member):
    _, (barcode,) = make_book("Dune")
    make_book("Emma", genre="Classic")
    assert app.catalog.search(barcode)[0][0]["title"] == "Dune"
    assert app.catalog.search(genre="Classic")[1] == 1
    app.circulation.issue(admin, barcode, make_member("alice").member_code)
    assert [b["title"] for b in app.catalog.search(available_only=True)[0]] == ["Emma"]


def test_invalid_book_saves_nothing(app, admin):
    with pytest.raises(ShelfwiseError, match="Title"):
        app.catalog.save_book(admin, {"title": " ", "authors": "x", "genre": "y"}, copies=2)
    assert app.db.scalar("SELECT COUNT(*) FROM copies") == 0


def test_delete_is_undoable_and_refused_while_on_loan(app, admin, make_book, make_member):
    book_id, (barcode,) = make_book()
    app.circulation.issue(admin, barcode, make_member("alice").member_code)
    with pytest.raises(ShelfwiseError, match="on loan or reserved"):
        app.catalog.delete_books(admin, [book_id])
    app.circulation.return_copy(admin, barcode)
    app.catalog.delete_books(admin, [book_id])
    assert app.catalog.search()[1] == 0
    app.catalog.restore_books(admin, [book_id])
    assert app.catalog.search()[1] == 1


def test_lost_copy_is_not_issuable(app, admin, make_book, make_member):
    book_id, (barcode,) = make_book()
    copy_id = app.catalog.copies(book_id)[0]["id"]
    app.catalog.set_copy_status(admin, copy_id, "lost")
    assert app.catalog.get(book_id)["total_copies"] == 0
    with pytest.raises(ShelfwiseError, match="lost"):
        app.circulation.issue(admin, barcode, make_member("alice").member_code)


def test_covers_are_reencoded_and_junk_is_refused(app, admin, make_book):
    book_id, _ = make_book()
    source = io.BytesIO()
    Image.new("RGBA", (2000, 3000), "red").save(source, "PNG")
    app.catalog.set_cover(admin, book_id, source.getvalue())
    stored = Image.open(io.BytesIO(app.catalog.cover(book_id)))
    assert stored.format == "JPEG" and stored.width <= 320
    with pytest.raises(ShelfwiseError):
        app.catalog.set_cover(admin, book_id, b"not an image")
