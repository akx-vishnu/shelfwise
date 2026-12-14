"""A small wrapper around PyMySQL: parameterised queries and nestable transactions."""

from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor

from ..config import DbConfig


class Database:
    def __init__(self, cfg: DbConfig, *, use_database: bool = True):
        self._conn = pymysql.connect(
            host=cfg.host,
            port=cfg.port,
            user=cfg.user,
            password=cfg.password,
            database=cfg.name if use_database else None,
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=True,
            # Each statement must see what other desks committed before we took our locks.
            init_command="SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED",
            connect_timeout=8,
        )
        self._depth = 0

    def _ensure_open(self) -> None:
        """Reconnect after an idle timeout, but never in the middle of a transaction."""
        if self._depth == 0 and not self._conn.open:
            self._conn.connect()

    def _run(self, sql: str, args=None):
        self._ensure_open()
        cursor = self._conn.cursor()
        cursor.execute(sql, args)
        return cursor

    def query(self, sql: str, args=None) -> list[dict]:
        with self._run(sql, args) as cur:
            return list(cur.fetchall())

    def one(self, sql: str, args=None) -> dict | None:
        rows = self.query(sql, args)
        return rows[0] if rows else None

    def scalar(self, sql: str, args=None):
        row = self.one(sql, args)
        return next(iter(row.values())) if row else None

    def execute(self, sql: str, args=None) -> int:
        """Run a write and return the number of affected rows."""
        with self._run(sql, args) as cur:
            return cur.rowcount

    def insert(self, sql: str, args=None) -> int:
        """Run an INSERT and return the new primary key."""
        with self._run(sql, args) as cur:
            return cur.lastrowid

    @contextmanager
    def transaction(self):
        """All-or-nothing block. A nested block is a savepoint inside the outer one."""
        savepoint = f"sp{self._depth}" if self._depth else ""
        if savepoint:
            self.execute(f"SAVEPOINT {savepoint}")
        else:
            self._ensure_open()
            self._conn.begin()
        self._depth += 1
        try:
            yield self
        except BaseException:
            self._depth -= 1
            if self._conn.open:
                if savepoint:
                    self.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                else:
                    self._conn.rollback()
            raise
        self._depth -= 1
        if savepoint:
            self.execute(f"RELEASE SAVEPOINT {savepoint}")
        else:
            self._conn.commit()

    def close(self) -> None:
        if self._conn.open:
            self._conn.close()
