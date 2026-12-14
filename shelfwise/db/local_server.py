"""A private MySQL for people who don't have one: download, set up, start and stop (Windows).

Everything lives in `<home>/mysql`: the server, its data, `my.ini` and the root password.
The server only listens on 127.0.0.1, on a port of its own.
"""

import ctypes
import hashlib
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath

import pymysql

from ..config import DbConfig, home_dir
from .provision import provision

log = logging.getLogger("shelfwise.mysql")

VERSION = "8.4.13"
ARCHIVE = "mysql-8.4.13.1-winx64.zip"
# Oracle moves a release to the archive address once a newer one is out.
URLS = (
    f"https://cdn.mysql.com/Downloads/MySQL-8.4/{ARCHIVE}",
    f"https://cdn.mysql.com/archives/mysql-8.4/{ARCHIVE}",
)
ARCHIVE_SIZE = 281_355_352
ARCHIVE_MD5 = "d05e97a33b1bb0f49d88f09447bc3f9c"
NEEDED_BYTES = 2_000_000_000
FIRST_PORT = 33306
VC_RUNTIME_URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"

STAGES = (
    "Download MySQL",
    "Unpack it",
    "Prepare the database",
    "Start MySQL",
    "Create your library",
)
Progress = Callable[[int, float | None, str], None]  # stage, fraction done, detail


class LocalServerError(Exception):
    """Something the user can read and act on."""


def _quiet(_stage: int, _fraction: float | None, _detail: str) -> None:
    pass


class LocalServer:
    def __init__(self, root: Path | None = None, binaries: Path | None = None):
        self.root = root or home_dir() / "mysql"
        self.binaries = binaries or self.root / "server"
        self.data = self.root / "data"
        self.ini = self.root / "my.ini"
        self.secret = self.root / "root-password.txt"
        self.ready = self.root / "ready"
        self.log_file = self.root / "mysql.log"

    # ---- state

    @property
    def mysqld(self) -> Path:
        return self.binaries / "bin" / "mysqld.exe"

    @property
    def installed(self) -> bool:
        return self.ready.exists() and self.mysqld.exists()

    @property
    def port(self) -> int:
        for line in self.ini.read_text(encoding="utf-8").splitlines():
            if line.startswith("port="):
                return int(line[5:])
        raise LocalServerError(f"No port in {self.ini}.")

    def manages(self, cfg: DbConfig) -> bool:
        """Is `cfg` an account on this private server?"""
        return self.installed and cfg.host == "127.0.0.1" and cfg.port == self.port

    def admin_config(self, name: str = "shelfwise") -> DbConfig:
        password = self.secret.read_text(encoding="utf-8").strip()
        return DbConfig("127.0.0.1", self.port, name, "root", password)

    def _connect(self) -> pymysql.connections.Connection:
        cfg = self.admin_config()
        return pymysql.connect(
            host=cfg.host, port=cfg.port, user=cfg.user, password=cfg.password, connect_timeout=2
        )

    def running(self) -> bool:
        try:
            self._connect().close()
        except (pymysql.MySQLError, OSError):
            return False
        return True

    # ---- first-time setup

    def setup(self, progress: Progress = _quiet, name: str = "shelfwise") -> DbConfig:
        """Do everything a first run needs and return the app's limited account."""
        if sys.platform != "win32":
            raise LocalServerError("Automatic setup is only available on Windows.")
        self.root.mkdir(parents=True, exist_ok=True)
        if not self.installed:
            self._check_machine()
            if not self.mysqld.exists():
                archive = self._download(progress)
                progress(1, None, "")
                self._unpack(archive)
                archive.unlink()
            progress(2, None, "about a minute")
            self._initialise()
        progress(3, None, "")
        self.start()
        progress(4, None, "")
        return provision(self.admin_config(name))

    def _check_machine(self) -> None:
        system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        missing = [d for d in ("vcruntime140_1.dll", "msvcp140.dll") if not (system / d).exists()]
        if missing:
            raise LocalServerError(
                "MySQL needs the Microsoft Visual C++ Redistributable. Install it from "
                f"{VC_RUNTIME_URL} and try again."
            )
        if not self.mysqld.exists() and shutil.disk_usage(self.root).free < NEEDED_BYTES:
            raise LocalServerError("Not enough disk space: about 2 GB free is needed.")

    def _download(self, progress: Progress) -> Path:
        target = self.root / ARCHIVE
        if target.exists() and self._matches(target):
            return target
        part = self.root / (ARCHIVE + ".part")
        error: Exception | None = None
        for url in URLS:
            try:
                self._fetch(url, part, progress)
                break
            except (urllib.error.URLError, OSError) as exc:
                log.warning("Download from %s failed: %s", url, exc)
                error = exc
        else:
            part.unlink(missing_ok=True)
            raise LocalServerError(
                f"Couldn't download MySQL. Check your internet connection. ({error})"
            )
        if not self._matches(part):
            part.unlink()
            raise LocalServerError("The download was damaged. Please try again.")
        part.replace(target)
        return target

    @staticmethod
    def _fetch(url: str, target: Path, progress: Progress) -> None:
        request = urllib.request.Request(url, headers={"User-Agent": "Shelfwise/1.0"})
        with urllib.request.urlopen(request, timeout=60) as response, target.open("wb") as out:
            total = int(response.headers.get("Content-Length") or ARCHIVE_SIZE)
            done = 0
            while chunk := response.read(1 << 18):
                out.write(chunk)
                done += len(chunk)
                detail = f"{done // 10**6} of {total // 10**6} MB"
                progress(0, done / total, detail)

    @staticmethod
    def _matches(path: Path) -> bool:
        if path.stat().st_size != ARCHIVE_SIZE:
            return False
        digest = hashlib.md5(usedforsecurity=False)
        with path.open("rb") as handle:
            while chunk := handle.read(1 << 20):
                digest.update(chunk)
        return digest.hexdigest() == ARCHIVE_MD5

    def _unpack(self, archive: Path) -> None:
        """Extract what a server needs (no debug symbols, headers or static libraries)."""
        staging = self.root / "unpacking"
        shutil.rmtree(staging, ignore_errors=True)
        with zipfile.ZipFile(archive) as bundle:
            for member in bundle.infolist():
                parts = PurePosixPath(member.filename).parts[1:]  # drop the top folder
                if member.is_dir() or not parts or not _wanted(parts):
                    continue
                target = staging.joinpath(*parts)
                if ".." in parts or not target.resolve().is_relative_to(staging.resolve()):
                    raise LocalServerError("The downloaded archive is not what was expected.")
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(member) as source, target.open("wb") as out:
                    shutil.copyfileobj(source, out)
        shutil.rmtree(self.binaries, ignore_errors=True)
        staging.replace(self.binaries)

    def _initialise(self) -> None:
        shutil.rmtree(self.data, ignore_errors=True)  # left over from an interrupted setup
        password = secrets.token_urlsafe(24)
        self.secret.write_text(password, encoding="utf-8")
        self.ini.write_text(
            "[mysqld]\n"
            f'basedir="{self.binaries.as_posix()}"\n'
            f'datadir="{self.data.as_posix()}"\n'
            f"port={free_port()}\n"
            "bind-address=127.0.0.1\n"
            "mysqlx=OFF\n"
            "skip-log-bin\n"
            "performance-schema=OFF\n"
            "innodb-buffer-pool-size=128M\n"
            f'log-error="{self.log_file.as_posix()}"\n',
            encoding="utf-8",
        )
        init = self.root / "init.sql"
        init.write_text(
            f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{password}';\n", encoding="utf-8"
        )
        try:
            done = self._spawn("--initialize-insecure", f"--init-file={init.as_posix()}", wait=True)
        finally:
            init.unlink(missing_ok=True)
        if done.returncode:
            raise LocalServerError(f"MySQL setup failed. Details are in {self.log_file}.")
        self.ready.write_text(VERSION, encoding="utf-8")

    # ---- running

    def _spawn(self, *options: str, wait: bool = False):
        command = [str(self.mysqld), f"--defaults-file={self.ini}", *options]
        settings = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
        }
        # A packaged app points DLL loading at its own folder; MySQL must not inherit that.
        bundled = getattr(sys, "_MEIPASS", None)
        if bundled:
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            if wait:
                return subprocess.run(command, timeout=600, check=False, **settings)
            return subprocess.Popen(command, **settings)
        finally:
            if bundled:
                ctypes.windll.kernel32.SetDllDirectoryW(bundled)

    def start(self, timeout: float = 120) -> None:
        if self.running():
            return
        process = self._spawn()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.running():
                return
            if process.poll() is not None:
                break
            time.sleep(0.5)
        raise LocalServerError(f"MySQL didn't start. Details are in {self.log_file}.")

    def stop_if_unused(self) -> bool:
        """Shut the server down unless another Shelfwise window is still using it."""
        try:
            connection = self._connect()
        except (pymysql.MySQLError, OSError):
            return False
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM information_schema.processlist WHERE user LIKE 'sw\\_%'"
            )
            if cursor.fetchone()[0]:
                connection.close()
                return False
            cursor.execute("SHUTDOWN")
        return True


def _wanted(parts: tuple[str, ...]) -> bool:
    if parts[0] in ("LICENSE", "README"):
        return True
    if parts[0] not in ("bin", "lib", "share") or "debug" in parts:
        return False
    return not parts[-1].lower().endswith((".pdb", ".lib"))


def free_port(first: int = FIRST_PORT) -> int:
    for port in range(first, first + 50):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise LocalServerError("No free network port for MySQL.")
