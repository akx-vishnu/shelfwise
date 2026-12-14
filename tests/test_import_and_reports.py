import csv

import pytest

from shelfwise.services import ShelfwiseError, documents, lookup
from shelfwise.services.importer import safe_cell, write_template
from shelfwise.services.isbn import normalise


def test_isbn_checksums():
    assert normalise("0-14-143951-3") == "9780141439518"
    assert normalise("978-0141439518") == "9780141439518"
    assert normalise("  ") is None
    with pytest.raises(ShelfwiseError):
        normalise("9780141439519")


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_import_previews_then_commits(app, admin, tmp_path, newline):
    path = tmp_path / "books.csv"
    lines = [
        "isbn,title,authors,genre,year,copies",
        "9780141439518,Pride and Prejudice,Jane Austen,Classic,1813,2",
        ",Ender's Game,Orson Scott Card,Sci-Fi,1985,1",
        ",,Nobody,Classic,,1",
        "",
    ]
    path.write_bytes(("﻿" + newline.join(lines) + newline).encode())
    rows = app.importer.preview(admin, path)
    assert [r.action for r in rows] == ["new", "new", "error"]
    assert app.db.scalar("SELECT COUNT(*) FROM books") == 0, "preview must not write"
    assert app.importer.commit(admin, rows) == (2, 3)
    again = app.importer.preview(admin, path)
    assert [r.action for r in again[:2]] == ["add copies", "add copies"]


def test_template_is_importable_and_formulas_are_defused(app, admin, tmp_path):
    write_template(tmp_path / "t.csv")
    assert app.importer.preview(admin, tmp_path / "t.csv")[0].action == "new"
    assert safe_cell("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    with open(tmp_path / "t.csv", encoding="utf-8-sig", newline="") as handle:
        assert next(csv.reader(handle))[:2] == ["isbn", "title"]


def test_import_needs_its_columns(app, admin, tmp_path):
    (tmp_path / "bad.csv").write_text("name\nx\n", encoding="utf-8")
    with pytest.raises(ShelfwiseError, match="Missing column"):
        app.importer.preview(admin, tmp_path / "bad.csv")


def test_analytics(app, admin, make_book, make_member):
    dune, (a,) = make_book()
    emma, (b,) = make_book("Emma")
    alice = make_member("alice")
    app.circulation.issue(admin, a, alice.member_code)
    app.circulation.issue(admin, b, alice.member_code)
    assert app.insights.kpis(admin)["on_loan"] == 2
    assert app.insights.daily_loans(admin, weeks=4)[-1][1] == 2
    assert app.insights.monthly(admin)[-1]["loans"] == 2
    assert app.insights.genres(admin) == [("Sci-Fi", 2)]
    assert app.insights.top_members(admin) == [("Alice", 2)]
    assert [x["title"] for x in app.catalog.also_borrowed(dune)] == ["Emma"]
    assert app.insights.activity(admin)


def test_pdfs(tmp_path):
    copies = [{"barcode": f"SW{i:06d}", "title": "Ünïcode — ₹ title"} for i in range(30)]
    member = {"full_name": "Alice", "member_code": "M00001"}
    for path in (
        documents.labels_pdf(copies, tmp_path / "labels.pdf"),
        documents.member_card_pdf(member, "Library", tmp_path / "card.pdf"),
        documents.receipt_pdf("Issue", "Library", [("Book", "Dune")], tmp_path / "r.pdf"),
    ):
        assert path.read_bytes().startswith(b"%PDF")


def test_isbn_lookup_parses_open_library():
    reply = (
        b'{"ISBN:9780141439518": {"title": "Pride and Prejudice", '
        b'"authors": [{"name": "Jane Austen"}], "publish_date": "March 2002", '
        b'"subjects": [{"name": "Courtship"}], "cover": {"large": "https://x/c.jpg"}}}'
    )
    result = lookup.lookup("9780141439518", fetch=lambda url: reply if "api" in url else b"img")
    assert result["authors"] == "Jane Austen" and result["year"] == "2002"
    assert result["cover"] == b"img"
    with pytest.raises(ShelfwiseError, match="no book"):
        lookup.lookup("9780141439518", fetch=lambda url: b"{}")
