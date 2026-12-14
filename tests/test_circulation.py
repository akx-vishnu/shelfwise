from decimal import Decimal

import pymysql
import pytest

from shelfwise.services import ShelfwiseError


def state(app, book_id):
    return [c["state"] for c in app.catalog.copies(book_id)]


def test_issue_and_return(app, admin, make_book, make_member, clock):
    book_id, (barcode,) = make_book()
    loan = app.circulation.issue(admin, barcode, make_member("alice").member_code)
    assert (loan["due_on"] - clock().date()).days == 14
    assert state(app, book_id) == ["loaned"]
    with pytest.raises(ShelfwiseError, match="already on loan"):
        app.circulation.issue(admin, barcode, make_member("bob").member_code)
    assert app.circulation.return_copy(admin, barcode)["fine"] == 0
    assert state(app, book_id) == ["available"]
    with pytest.raises(ShelfwiseError, match="not on loan"):
        app.circulation.return_copy(admin, barcode)


def test_database_itself_refuses_two_open_loans(app, admin, make_book, make_member):
    _, (barcode,) = make_book()
    alice = make_member("alice")
    app.circulation.issue(admin, barcode, alice.member_code)
    with pytest.raises(pymysql.err.IntegrityError):
        app.db.execute(
            "INSERT INTO loans (copy_id, member_id, issued_by, issued_at, due_on) "
            "SELECT copy_id, member_id, issued_by, issued_at, due_on FROM loans"
        )


def test_late_return_charges_and_blocks(app, admin, make_book, make_member, clock):
    _, (first,) = make_book()
    _, (second,) = make_book("Emma")
    alice = make_member("alice")
    app.circulation.issue(admin, first, alice.member_code)
    clock.forward(days=44)  # 30 days late at 2.00 a day
    with pytest.raises(ShelfwiseError, match="overdue"):
        app.circulation.issue(admin, second, alice.member_code)
    result = app.circulation.return_copy(admin, first)
    assert result["fine"] == Decimal("60.00") and result["days_overdue"] == 30
    with pytest.raises(ShelfwiseError, match="owes"):
        app.circulation.issue(admin, second, alice.member_code)
    app.circulation.settle_fine(admin, result["id"])
    with pytest.raises(ShelfwiseError, match="no unpaid fine"):
        app.circulation.settle_fine(admin, result["id"])
    assert app.circulation.issue(admin, second, alice.member_code)


def test_loan_limit(app, admin, make_book, make_member):
    app.accounts.update_settings(admin, {"max_loans": "1"})
    alice = make_member("alice")
    app.circulation.issue(admin, make_book()[1][0], alice.member_code)
    with pytest.raises(ShelfwiseError, match="limit"):
        app.circulation.issue(admin, make_book("Emma")[1][0], alice.member_code)
    app.accounts.update_settings(admin, {"max_loans": "5"})


def test_returned_book_is_held_for_the_queue(app, admin, make_book, make_member):
    book_id, (barcode,) = make_book()
    alice, bob, carol = (make_member(n) for n in ("alice", "bob", "carol"))
    app.circulation.issue(admin, barcode, alice.member_code)
    assert app.circulation.reserve(bob, book_id)["status"] == "waiting"
    assert app.circulation.reserve(carol, book_id)["queue_position"] == 2
    result = app.circulation.return_copy(admin, barcode)
    assert result["held_for"]["full_name"] == "Bob"
    assert state(app, book_id) == ["held"]
    with pytest.raises(ShelfwiseError, match="held for another"):
        app.circulation.issue(admin, barcode, carol.member_code)
    app.circulation.issue(admin, barcode, bob.member_code)
    assert [r["member"] for r in app.circulation.reservations(admin)] == ["Carol"]


def test_uncollected_hold_expires_and_moves_on(app, admin, make_book, make_member, clock):
    book_id, _ = make_book()
    bob, carol = make_member("bob"), make_member("carol")
    assert app.circulation.reserve(bob, book_id)["status"] == "ready"
    app.circulation.reserve(carol, book_id)
    clock.forward(days=4)
    assert app.circulation.expire_holds() == 1
    (waiting,) = app.circulation.reservations(admin)
    assert waiting["member"] == "Carol" and waiting["status"] == "ready"


def test_cancelling_or_deactivating_releases_the_hold(app, admin, make_book, make_member):
    book_id, _ = make_book()
    bob, carol, dan = (make_member(n) for n in ("bob", "carol", "dan"))
    first = app.circulation.reserve(bob, book_id)
    app.circulation.reserve(carol, book_id)
    app.circulation.reserve(dan, book_id)
    app.circulation.cancel_reservation(bob, first["id"])
    assert app.circulation.reservations(carol)[0]["status"] == "ready"
    app.accounts.set_active(admin, carol.id, False)
    assert app.circulation.reservations(dan)[0]["status"] == "ready"


def test_borrowing_another_copy_frees_the_held_one(app, admin, make_book, make_member):
    book_id, (first,) = make_book()
    bob, carol = make_member("bob"), make_member("carol")
    app.circulation.reserve(bob, book_id)
    app.circulation.reserve(carol, book_id)
    (second,) = app.catalog.add_copies(admin, book_id, 1)
    app.circulation.issue(admin, second, carol.member_code)
    app.circulation.issue(admin, first, bob.member_code)
    assert state(app, book_id) == ["loaned", "loaned"]


def test_renewal_rules(app, admin, make_book, make_member, clock):
    book_id, (barcode,) = make_book()
    alice, bob = make_member("alice"), make_member("bob")
    loan = app.circulation.issue(admin, barcode, alice.member_code)
    assert app.circulation.renew(alice, loan["id"])["renewals"] == 1
    with pytest.raises(ShelfwiseError):
        app.circulation.renew(bob, loan["id"])
    app.circulation.reserve(bob, book_id)
    with pytest.raises(ShelfwiseError, match="waiting"):
        app.circulation.renew(alice, loan["id"])
    clock.forward(days=60)
    with pytest.raises(ShelfwiseError, match="Overdue"):
        app.circulation.renew(alice, loan["id"])


def test_members_only_see_their_own_records(app, admin, make_book, make_member):
    alice, bob = make_member("alice"), make_member("bob")
    app.circulation.issue(admin, make_book()[1][0], alice.member_code)
    assert app.circulation.loans(bob, member_id=alice.id) == []
    assert len(app.circulation.loans(alice)) == 1


def test_failed_transaction_leaves_nothing_behind(app, admin):
    with pytest.raises(RuntimeError):
        with app.db.transaction():
            app.catalog.save_book(admin, {"title": "T", "authors": "A", "genre": "G"}, copies=1)
            raise RuntimeError("boom")
    assert app.db.scalar("SELECT COUNT(*) FROM books") == 0


def test_nested_failure_rolls_back_only_the_inner_block(app, admin):
    with app.db.transaction():
        app.db.execute("INSERT INTO genres (name) VALUES ('kept')")
        with pytest.raises(RuntimeError):
            with app.db.transaction():
                app.db.execute("INSERT INTO genres (name) VALUES ('dropped')")
                raise RuntimeError("boom")
    assert app.catalog.genres() == ["kept"]
