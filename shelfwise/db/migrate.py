"""Apply numbered `.sql` files that have not been applied yet."""

from pathlib import Path

from .connection import Database

MIGRATIONS = Path(__file__).with_name("migrations")


def _statements(text: str):
    """Split on semicolons that end a line, ignoring `--` comment lines."""
    buffer: list[str] = []
    for line in text.splitlines():
        if line.lstrip().startswith("--"):
            continue
        buffer.append(line)
        if line.rstrip().endswith(";"):
            yield "\n".join(buffer).strip().rstrip(";")
            buffer = []
    if "".join(buffer).strip():
        yield "\n".join(buffer).strip()


def pending(db: Database) -> list[Path]:
    exists = db.scalar(
        "SELECT COUNT(*) FROM information_schema.tables "
        "WHERE table_schema = DATABASE() AND table_name = 'schema_migrations'"
    )
    done = {r["name"] for r in db.query("SELECT name FROM schema_migrations")} if exists else set()
    return [p for p in sorted(MIGRATIONS.glob("*.sql")) if p.name not in done]


def migrate(db: Database) -> list[str]:
    todo = pending(db)
    db.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "name VARCHAR(100) PRIMARY KEY, applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)"
    )
    for path in todo:
        for statement in _statements(path.read_text(encoding="utf-8")):
            db.execute(statement)
        db.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
    return [p.name for p in todo]
