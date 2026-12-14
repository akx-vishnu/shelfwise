"""Two desks, two database connections, one copy."""

import threading

from shelfwise.db import Database
from shelfwise.services import Services, ShelfwiseError


def race(app_config, clock, calls):
    """Run each call on its own connection at the same moment."""
    barrier = threading.Barrier(len(calls))
    results: list = []

    def run(call):
        db = Database(app_config)
        try:
            services = Services(db, clock)
            barrier.wait(timeout=30)
            call(services)
            results.append("ok")
        except ShelfwiseError:
            results.append("refused")
        except Exception as exc:  # anything else is a bug worth seeing
            results.append(repr(exc))
        finally:
            db.close()

    threads = [threading.Thread(target=run, args=(c,)) for c in calls]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    return sorted(results)


def test_one_copy_is_lent_once(app, admin, app_config, clock, make_book, make_member):
    members = [make_member(n) for n in ("alice", "bob", "carol", "dan")]
    for round_ in range(3):
        _, (barcode,) = make_book(f"Book {round_}")
        calls = [
            lambda s, m=m, b=barcode: s.circulation.issue(admin, b, m.member_code) for m in members
        ]
        assert race(app_config, clock, calls) == ["ok", "refused", "refused", "refused"]


def test_loan_limit_holds_across_desks(app, admin, app_config, clock, make_book, make_member):
    app.accounts.update_settings(admin, {"max_loans": "1"})
    alice = make_member("alice")
    books = [make_book(f"Book {i}")[1][0] for i in range(4)]
    calls = [lambda s, b=b: s.circulation.issue(admin, b, alice.member_code) for b in books]
    assert race(app_config, clock, calls) == ["ok", "refused", "refused", "refused"]
    app.accounts.update_settings(admin, {"max_loans": "5"})
