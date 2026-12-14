"""Tests run against a real MySQL server. Set SHELFWISE_TEST_* to point at one.

The database `shelfwise_test` is dropped and recreated, so never point this at real data.
"""

import os
from datetime import datetime, timedelta

import pytest

from shelfwise.config import DbConfig
from shelfwise.db import Database
from shelfwise.db.provision import provision
from shelfwise.services import Services

TEST_DB = "shelfwise_test"
TABLES = "audit_log reservations loans copies book_authors books authors genres users".split()


class Clock:
    def __init__(self):
        self.value = datetime(2026, 3, 2, 10, 0)

    def __call__(self):
        return self.value

    def forward(self, **delta):
        self.value += timedelta(**delta)


@pytest.fixture(scope="session")
def admin_config():
    password = os.environ.get("SHELFWISE_TEST_PASSWORD")
    if password is None:
        pytest.skip("set SHELFWISE_TEST_PASSWORD to run database tests")
    return DbConfig(
        os.environ.get("SHELFWISE_TEST_HOST", "127.0.0.1"),
        int(os.environ.get("SHELFWISE_TEST_PORT", "3306")),
        TEST_DB,
        os.environ.get("SHELFWISE_TEST_USER", "root"),
        password,
    )


@pytest.fixture(scope="session")
def app_config(admin_config):
    """The least-privilege account the application itself runs as."""
    server = Database(admin_config, use_database=False)
    server.execute(f"DROP DATABASE IF EXISTS {TEST_DB}")
    server.close()
    return provision(admin_config, save=False)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def app(app_config, clock):
    db = Database(app_config)
    db.execute("SET FOREIGN_KEY_CHECKS = 0")
    for table in TABLES:
        db.execute(f"DELETE FROM {table}")
    db.execute("SET FOREIGN_KEY_CHECKS = 1")
    db.execute("UPDATE settings SET value = '14' WHERE name = 'loan_days'")
    db.execute("UPDATE settings SET value = '2.00' WHERE name = 'fine_per_day'")
    db.execute("UPDATE settings SET value = '50.00' WHERE name = 'fine_block'")
    services = Services(db, clock)
    yield services
    db.close()


@pytest.fixture
def admin(app):
    return app.accounts.create_first_admin("admin", "Ada Admin", "correct-horse-1")


@pytest.fixture
def make_member(app, admin):
    def make(name: str):
        user, _ = app.accounts.create_user(admin, username=name, full_name=name.title())
        return user

    return make


@pytest.fixture
def make_book(app, admin):
    def make(title="Dune", copies=1, **extra):
        data = {"title": title, "authors": "Frank Herbert", "genre": "Sci-Fi", **extra}
        book_id = app.catalog.save_book(admin, data, copies=copies)
        return book_id, [c["barcode"] for c in app.catalog.copies(book_id)]

    return make
