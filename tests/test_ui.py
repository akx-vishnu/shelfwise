"""Drives the real window. Needs a display (CI uses xvfb) and the test database."""

import os
import time
import traceback as traceback_module

import pytest

tkinter = pytest.importorskip("tkinter")


@pytest.fixture
def ui(app, app_config, clock, tmp_path, monkeypatch):
    monkeypatch.setenv("SHELFWISE_HOME", str(tmp_path))
    from shelfwise.ui.app import App

    try:
        window = App(app.db, clock)
    except tkinter.TclError as exc:
        pytest.skip(f"no display: {exc}")
    if window.zoom_job:
        window.after_cancel(window.zoom_job)
    window.errors = []

    def record(exc_type, exc, traceback):
        window.errors.append("".join(traceback_module.format_exception(exc_type, exc, traceback)))

    window.report_callback_exception = record
    window.messages = []
    show = window.toast

    def toast(message, kind="info", action=None):
        window.messages.append((kind, message, action))
        show(message, kind, action)

    window.toast = toast
    yield window
    assert window.errors == [], "a callback raised"
    for job in window.tk.call("after", "info"):
        window.tk.call("after", "cancel", job)
    window.destroy()


def pump(window, seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        window.update()


def bad(window):
    return [m for kind, m, _ in window.messages if kind == "bad"]


def sign_in(window, name, password):
    window.show_login()
    screen = window.winfo_children()[-1]
    screen.fields["username"].insert(0, name)
    screen.fields["password"].insert(0, password)
    screen.submit()
    pump(window)
    assert window.user, f"sign-in failed for {name}"


@pytest.fixture
def library(app, admin, make_member, make_book):
    alice = make_member("alice")
    dune = make_book("Dune", copies=2)
    emma = make_book("Emma", authors="Jane Austen", genre="Classic")
    return alice, dune, emma


def test_every_staff_page_renders_in_both_themes(ui, app, library):
    alice, (dune, barcodes), _ = library
    app.circulation.issue(
        ui.services.accounts.login("admin", "correct-horse-1"), barcodes[0], alice.member_code
    )
    sign_in(ui, "admin", "correct-horse-1")
    for _ in range(2):
        for key, *_rest in ui.pages:
            ui.go(key)
            pump(ui, 0.15)
        ui.toggle_theme()
    ui.go("books").set_view("Table")
    ui.page.show_book(dune)
    ui.go("members").show_member(alice.id)
    for view in ("Overdue", "Returned", "Fines", "Reservations", "Open"):
        ui.go("loans", view=view)
    pump(ui)
    assert bad(ui) == []


def test_desk_lends_and_returns_from_scans(ui, app, library):
    alice, (_, barcodes), _ = library
    sign_in(ui, "admin", "correct-horse-1")
    desk = ui.go("desk")

    def scan(code):
        desk.scan.delete(0, "end")
        desk.scan.insert(0, code)
        desk.submit()
        pump(ui, 0.2)

    scan(barcodes[0])  # book first: remembered until a member is scanned
    assert app.db.scalar("SELECT COUNT(*) FROM loans") == 0
    scan(alice.member_code)
    assert app.db.scalar("SELECT COUNT(*) FROM loans WHERE returned_at IS NULL") == 1
    scan(barcodes[0])
    assert app.db.scalar("SELECT COUNT(*) FROM loans WHERE returned_at IS NULL") == 0
    assert bad(ui) == []
    scan("nonsense")
    assert bad(ui) == ["No member matches 'nonsense'."]


def test_add_book_form_validates_then_saves(ui, app, admin):
    sign_in(ui, "admin", "correct-horse-1")
    ui.go("books").edit_book()
    form = ui.modals[-1]
    form.submit(lambda: ui.services.catalog.save_book(ui.user, form.values()))
    assert form.error.cget("text") == "Author is required."
    form.close()
    ui.page.edit_book()
    form = ui.modals[-1]
    for key, value in (("title", "Kim"), ("authors", "Rudyard Kipling"), ("genre", "Classic")):
        form.widgets[key].insert(0, value)
    form.widgets["title"].event_generate("<Return>", when="now")
    if ui.modals:  # no keyboard focus under a virtual display
        form.widgets["copies"].focus_force()
        _press(form, "Save")
    pump(ui)
    assert app.db.scalar("SELECT COUNT(*) FROM copies") == 1
    assert ui.modals == [] and bad(ui) == []


def _press(widget, text):
    for child in widget.winfo_children():
        if getattr(child, "cget", None) and child.__class__.__name__ == "CTkButton":
            if child.cget("text") == text:
                child.invoke()
                return True
        if _press(child, text):
            return True
    return False


def test_delete_can_be_undone_from_the_toast(ui, app, library):
    _, _, (emma, _) = library
    sign_in(ui, "admin", "correct-horse-1")
    ui.go("books").delete([emma])
    assert app.catalog.search()[1] == 1
    _, _, (label, undo) = ui.messages[-1]
    assert label == "Undo"
    undo()
    assert app.catalog.search()[1] == 2


def test_csv_import_and_export(ui, app, admin, tmp_path, monkeypatch):
    source = tmp_path / "in.csv"
    source.write_text("title,authors,genre,copies\nKim,Rudyard Kipling,Classic,2\n", "utf-8")
    from shelfwise.ui.views import catalog

    monkeypatch.setattr(catalog.filedialog, "askopenfilename", lambda **_: str(source))
    target = str(tmp_path / "out.csv")
    monkeypatch.setattr(catalog.filedialog, "asksaveasfilename", lambda **_: target)
    sign_in(ui, "admin", "correct-horse-1")
    ui.go("books").import_csv()
    modal = ui.modals[-1]
    assert _press(modal, "Choose file…")
    assert _press(modal, "Import 1 rows")
    pump(ui)
    assert app.db.scalar("SELECT COUNT(*) FROM copies") == 2
    ui.page.export_csv()
    assert "Kim" in open(target, encoding="utf-8-sig").read()
    assert bad(ui) == []


def test_member_kiosk_reserves_renews_and_signs_out(ui, app, admin, library, monkeypatch):
    alice, (dune, barcodes), _ = library
    app.circulation.issue(admin, barcodes[0], alice.member_code)
    secret = app.accounts.reset_password(admin, alice.id)
    app.db.execute("UPDATE users SET must_change_password = FALSE WHERE id = %s", (alice.id,))
    sign_in(ui, alice.member_code, secret)
    assert [p[0] for p in ui.pages] == ["discover", "mine", "account"]
    emma = app.catalog.search("Emma")[0][0]["id"]
    ui.page.show_book(emma)
    ui.page.reserve(emma)
    assert app.circulation.reservations(alice)[0]["status"] == "ready"
    ui.go("mine").renew(app.circulation.loans(alice)[0]["id"])
    assert app.circulation.loans(alice)[0]["renewals"] == 1
    ui.go("account")
    ui.open_palette()
    ui.palette._fill("du")
    ui.palette._choose(0)
    pump(ui)
    assert bad(ui) == []
    monkeypatch.setattr("shelfwise.ui.app.KIOSK_IDLE_SECONDS", 1)
    ui._idle = 5
    ui._tick()
    assert ui.user is None


def test_temporary_password_must_be_changed(ui, app, admin, make_member):
    _, secret = app.accounts.create_user(admin, username="newbie", full_name="New Bie")
    sign_in(ui, "newbie", secret)
    screen = ui.winfo_children()[-1]
    for key, value in (
        ("current", secret),
        ("new", "my-own-password"),
        ("again", "my-own-password"),
    ):
        screen.fields[key].insert(0, value)
    screen.submit()
    pump(ui)
    assert ui.page_key == "discover"


def test_first_run_creates_admin_with_sample_data(ui, app):
    ui.show_login()
    ui.connected(app.db)  # no administrator yet
    screen = ui.winfo_children()[-1]
    for key, value in (
        ("full_name", "Ada"),
        ("username", "ada"),
        ("password", "correct-horse-1"),
        ("again", "correct-horse-1"),
    ):
        screen.fields[key].insert(0, value)
    screen.sample.select()
    screen.submit()
    pump(ui)
    assert _press(ui, "Explore the library")
    pump(ui)
    assert app.db.scalar("SELECT COUNT(*) FROM books") > 40
    assert app.db.scalar("SELECT COUNT(*) FROM loans") > 300
    assert ui.page_key == "home" and bad(ui) == []


def test_setup_screen_provisions_a_database(tmp_path, monkeypatch, admin_config):
    monkeypatch.setenv("SHELFWISE_HOME", str(tmp_path))
    for key in [k for k in os.environ if k.startswith("SHELFWISE_DB_")]:
        monkeypatch.delenv(key)
    from shelfwise.db import Database
    from shelfwise.ui.app import App

    try:
        window = App()
    except tkinter.TclError as exc:
        pytest.skip(f"no display: {exc}")
    name = "shelfwise_setup_test"
    try:
        screen = window.winfo_children()[-1]
        if screen.__class__.__name__ == "WelcomeScreen":
            assert _press(screen, "I already have a MySQL server")
            screen = window.winfo_children()[-1]
        values = {
            "host": admin_config.host,
            "port": str(admin_config.port),
            "name": name,
            "user": admin_config.user,
            "password": admin_config.password,
        }
        for key, value in values.items():
            screen.fields[key].delete(0, "end")
            screen.fields[key].insert(0, value)
        screen.submit()
        pump(window)
        assert screen.error is None or not screen.winfo_exists()
        assert window.winfo_children()[-1].__class__.__name__ == "FirstAdminScreen"
        saved = (tmp_path / ".env").read_text()
        assert f"SHELFWISE_DB_USER=sw_{name}"[:40] in saved
        assert admin_config.password not in saved
    finally:
        for job in window.tk.call("after", "info"):
            window.tk.call("after", "cancel", job)
        window.destroy()
        server = Database(admin_config, use_database=False)
        server.execute(f"DROP DATABASE IF EXISTS {name}")
        server.close()


def test_destroying_a_widget_cancels_its_timers(ui):
    import customtkinter as ctk

    from shelfwise.ui import widgets

    frame = ctk.CTkFrame(ui)
    inner = ctk.CTkFrame(frame)
    job = inner.after(60_000, lambda: None)
    assert job in ui.tk.call("after", "info")
    widgets.destroy(frame)
    assert job not in ui.tk.call("after", "info")


def test_credit_links_open_the_author_pages(ui, admin, monkeypatch):
    from shelfwise.ui import credit

    opened = []
    monkeypatch.setattr(credit.webbrowser, "open", opened.append)
    sign_in(ui, "admin", "correct-horse-1")
    for text in (f"Built by {credit.AUTHOR}", credit.GITHUB_USER):
        assert _press(ui, text)
    assert opened == [credit.WEBSITE, credit.GITHUB]


def test_setup_guides_the_first_account(ui, app):
    ui.show_login()
    ui.connected(app.db)
    screen = ui.winfo_children()[-1]
    assert screen.checks.cget("text").count("✓") == 0
    for key, value in (
        ("full_name", "Ada"),
        ("username", "ada"),
        ("password", "correct-horse-1"),
        ("again", "correct-horse-1"),
    ):
        screen.fields[key].insert(0, value)
    screen.check()
    assert screen.checks.cget("text").count("✓") == 3
    screen.reveal.toggle()
    assert screen.fields["password"].cget("show") == ""
    screen.submit()
    pump(ui)
    ready = ui.winfo_children()[-1]
    ready.add_member()
    pump(ui)
    assert ui.page_key == "members" and ui.modals
    assert bad(ui) == []


def test_setup_checklist_marks_progress(ui):
    from shelfwise.config import DbConfig
    from shelfwise.ui import theme
    from shelfwise.ui.views import auth

    screen = auth.LocalSetupScreen(ui, DbConfig())
    ui._screen(screen)
    screen.mark(2, "about a minute")
    assert [mark.cget("text") for mark, _, _ in screen.rows] == ["✓", "✓", "●", "○", "○"]
    screen.mark(2, "", failed=True)
    assert screen.rows[2][0].cget("text_color") == theme.BAD
