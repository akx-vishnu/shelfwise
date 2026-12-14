"""First-run setup: create the database, a least-privilege app user and the schema."""

import re
import secrets

from ..config import DbConfig, save_db_config
from .connection import Database
from .migrate import migrate

NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,27}$")


def provision(admin: DbConfig, *, save: bool = True) -> DbConfig:
    """Use `admin` credentials once; return (and save) the limited account the app runs as."""
    if not NAME_RE.match(admin.name):
        raise ValueError("Database name: letters, digits and _ only, starting with a letter.")
    server = Database(admin, use_database=False)
    try:
        # Identifiers cannot be bound as parameters, hence the strict pattern above.
        server.execute(f"CREATE DATABASE IF NOT EXISTS `{admin.name}` CHARACTER SET utf8mb4")
        client_host = server.scalar("SELECT SUBSTRING_INDEX(USER(), '@', -1)")
        app = DbConfig(
            admin.host,
            admin.port,
            admin.name,
            f"sw_{admin.name}"[:32],
            secrets.token_urlsafe(24),
        )
        account = (app.user, client_host)
        server.execute("CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s", (*account, app.password))
        server.execute("ALTER USER %s@%s IDENTIFIED BY %s", (*account, app.password))
        server.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE, SHOW VIEW ON `{admin.name}`.* TO %s@%s",
            account,
        )
    finally:
        server.close()
    schema = Database(admin)
    try:
        migrate(schema)
    finally:
        schema.close()
    if save:
        save_db_config(app)
    return app
