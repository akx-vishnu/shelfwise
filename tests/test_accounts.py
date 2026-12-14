import pytest

from shelfwise.services import NotAllowed, ShelfwiseError


def test_password_is_hashed_and_login_works(app, admin):
    stored = app.db.scalar("SELECT password_hash FROM users WHERE id = %s", (admin.id,))
    assert stored.startswith("scrypt$") and "correct-horse-1" not in stored
    assert app.accounts.login("ADMIN", "correct-horse-1").id == admin.id
    with pytest.raises(ShelfwiseError, match="Wrong username or password"):
        app.accounts.login("admin", "nope")


def test_account_locks_after_five_failures(app, admin, clock):
    for _ in range(5):
        with pytest.raises(ShelfwiseError):
            app.accounts.login("admin", "nope")
    with pytest.raises(ShelfwiseError, match="Too many attempts"):
        app.accounts.login("admin", "correct-horse-1")
    clock.forward(minutes=6)
    assert app.accounts.login("admin", "correct-horse-1")


@pytest.mark.parametrize("username", ["", "ab", "has space", "x'; DROP TABLE users;--"])
def test_bad_usernames_are_rejected(app, admin, username):
    with pytest.raises(ShelfwiseError, match="Username"):
        app.accounts.create_user(admin, username=username, full_name="Someone")


def test_names_with_quotes_are_just_text(app, admin):
    user, secret = app.accounts.create_user(admin, username="obrien", full_name="Miles O'Brien")
    assert user.full_name == "Miles O'Brien" and user.member_code.startswith("M")
    assert app.accounts.login("obrien", secret).must_change_password


def test_duplicate_username_and_second_first_admin(app, admin, make_member):
    make_member("alice")
    with pytest.raises(ShelfwiseError, match="already taken"):
        make_member("ALICE")
    with pytest.raises(ShelfwiseError, match="already exists"):
        app.accounts.create_first_admin("other", "Other", "long-enough-1")


def test_roles_are_enforced_in_the_service_layer(app, admin, make_member, make_book):
    member = make_member("alice")
    book_id, (barcode,) = make_book()
    for call in (
        lambda: app.accounts.members(member),
        lambda: app.catalog.delete_books(member, [book_id]),
        lambda: app.circulation.issue(member, barcode, member.member_code),
        lambda: app.insights.kpis(member),
    ):
        with pytest.raises(NotAllowed):
            call()
    librarian, _ = app.accounts.create_user(
        admin, username="lib", full_name="Lee", role="librarian"
    )
    with pytest.raises(NotAllowed):
        app.accounts.create_user(librarian, username="boss", full_name="Boss", role="admin")
    with pytest.raises(NotAllowed):
        app.accounts.reset_password(librarian, admin.id)


def test_settings_are_validated(app, admin):
    with pytest.raises(ShelfwiseError):
        app.accounts.update_settings(admin, {"loan_days": "0"})
    with pytest.raises(ShelfwiseError):
        app.accounts.update_settings(admin, {"fine_per_day": "NaN"})
    app.accounts.update_settings(admin, {"loan_days": "7", "fine_per_day": "1.5"})
    assert app.accounts.settings()["fine_per_day"] == "1.50"


def test_members_can_sign_in_with_their_card_code(app, admin, make_member):
    alice = make_member("alice")
    with pytest.raises(ShelfwiseError):
        app.accounts.login(alice.member_code, "wrong-password")
    secret = app.accounts.reset_password(admin, alice.id)
    assert app.accounts.login(alice.member_code, secret).id == alice.id
