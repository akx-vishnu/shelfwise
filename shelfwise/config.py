"""Where Shelfwise keeps its files and how it finds the database."""

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values


def home_dir() -> Path:
    """Folder holding `.env` and generated documents."""
    if override := os.environ.get("SHELFWISE_HOME"):
        path = Path(override)
    elif getattr(sys, "frozen", False):
        path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Shelfwise"
    else:
        path = Path(__file__).resolve().parent.parent
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass(frozen=True)
class DbConfig:
    host: str = "127.0.0.1"
    port: int = 3306
    name: str = "shelfwise"
    user: str = ""
    password: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.user)


def load_db_config() -> DbConfig:
    """Read `SHELFWISE_DB_*` from `.env`; real environment variables win."""
    values = {**dotenv_values(home_dir() / ".env", interpolate=False), **os.environ}
    return DbConfig(
        host=values.get("SHELFWISE_DB_HOST") or "127.0.0.1",
        port=int(values.get("SHELFWISE_DB_PORT") or 3306),
        name=values.get("SHELFWISE_DB_NAME") or "shelfwise",
        user=values.get("SHELFWISE_DB_USER") or "",
        password=values.get("SHELFWISE_DB_PASSWORD") or "",
    )


def save_db_config(cfg: DbConfig) -> Path:
    path = home_dir() / ".env"
    path.write_text(
        f"SHELFWISE_DB_HOST={cfg.host}\n"
        f"SHELFWISE_DB_PORT={cfg.port}\n"
        f"SHELFWISE_DB_NAME={cfg.name}\n"
        f"SHELFWISE_DB_USER={cfg.user}\n"
        f"SHELFWISE_DB_PASSWORD={cfg.password}\n",
        encoding="utf-8",
    )
    return path
