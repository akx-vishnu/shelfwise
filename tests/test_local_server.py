"""The private MySQL used by people who have none.

The last test sets up and runs a real server, so it only runs when asked:
SHELFWISE_TEST_LOCAL_MYSQL=download (fetches from Oracle) or the path of an unpacked server.
"""

import os
import sys
import zipfile
from pathlib import Path

import pytest

from shelfwise.config import DbConfig
from shelfwise.db import Database
from shelfwise.db import local_server as module
from shelfwise.db.local_server import LocalServer, LocalServerError

REAL = os.environ.get("SHELFWISE_TEST_LOCAL_MYSQL")


def make_zip(path, *names):
    with zipfile.ZipFile(path, "w") as bundle:
        for name in names:
            bundle.writestr(name, "x")
    return path


def test_unpack_keeps_only_what_the_server_needs(tmp_path):
    archive = make_zip(
        tmp_path / "a.zip",
        "mysql/bin/mysqld.exe",
        "mysql/bin/mysqld.pdb",
        "mysql/lib/plugin/auth.dll",
        "mysql/lib/plugin/debug/auth.dll",
        "mysql/lib/mysqlclient.lib",
        "mysql/include/mysql.h",
        "mysql/share/english/errmsg.sys",
        "mysql/LICENSE",
    )
    server = LocalServer(tmp_path / "home")
    server._unpack(archive)
    found = sorted(
        p.relative_to(server.binaries).as_posix() for p in server.binaries.rglob("*") if p.is_file()
    )
    assert found == ["LICENSE", "bin/mysqld.exe", "lib/plugin/auth.dll", "share/english/errmsg.sys"]


def test_unpack_refuses_paths_that_escape(tmp_path):
    archive = make_zip(tmp_path / "a.zip", "mysql/bin/../../../evil.dll")
    with pytest.raises(LocalServerError):
        LocalServer(tmp_path / "home")._unpack(archive)
    assert not (tmp_path / "evil.dll").exists()


def test_damaged_download_is_refused(tmp_path, monkeypatch):
    server = LocalServer(tmp_path)
    monkeypatch.setattr(
        server, "_fetch", lambda url, target, progress: target.write_bytes(b"not a zip")
    )
    with pytest.raises(LocalServerError, match="damaged"):
        server._download(module._quiet)
    assert list(tmp_path.iterdir()) == []


def test_only_its_own_accounts_are_treated_as_private(tmp_path):
    server = LocalServer(tmp_path)
    assert not server.manages(DbConfig(port=33306))  # nothing installed
    server.mysqld.parent.mkdir(parents=True)
    server.mysqld.touch()
    server.ready.touch()
    server.ini.write_text("[mysqld]\nport=33307\n")
    assert server.manages(DbConfig(port=33307))
    assert not server.manages(DbConfig(port=3306))
    assert not server.manages(DbConfig(host="db.example", port=33307))


@pytest.mark.skipif(not REAL or sys.platform != "win32", reason="SHELFWISE_TEST_LOCAL_MYSQL unset")
def test_sets_up_and_runs_a_real_server(tmp_path, monkeypatch):
    monkeypatch.setenv("SHELFWISE_HOME", str(tmp_path / "home"))
    binaries = None if REAL == "download" else Path(REAL)
    server = LocalServer(tmp_path / "home" / "my sql", binaries)  # a space in the path
    steps = []
    account = server.setup(lambda stage, _fraction, _detail: steps.append(stage))
    try:
        assert server.manages(account) and server.running()
        database = Database(account)
        assert database.scalar("SELECT COUNT(*) FROM users") == 0
        assert server.stop_if_unused() is False  # a window is still connected
        database.close()
        assert server.stop_if_unused() is True
        assert _wait_until_stopped(server)
        server.start()  # the next launch of the app
        Database(account).close()
    finally:
        server.stop_if_unused()
        _wait_until_stopped(server)
    assert not (server.root / "init.sql").exists()
    assert steps[-1] == len(module.STAGES) - 1


def _wait_until_stopped(server, seconds=60):
    import time

    end = time.time() + seconds
    while time.time() < end:
        if not server.running():
            time.sleep(3)  # let the process release its files
            return True
        time.sleep(0.5)
    return False
