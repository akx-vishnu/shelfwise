"""`shelfwise --self-test`: prove a packaged build carries everything it needs."""

import logging
import tempfile
from pathlib import Path


def run(with_mysql: bool = False) -> int:
    """`with_mysql` also does the whole private-MySQL setup (a 280 MB download on a new PC)."""
    try:
        from .db.migrate import MIGRATIONS
        from .services import artwork, documents
        from .ui.app import App  # noqa: F401 - imports every screen

        assert len(list(MIGRATIONS.glob("*.sql"))) >= 2, "migrations are missing"
        import customtkinter

        root = customtkinter.CTk()
        root.withdraw()
        customtkinter.CTkButton(root, text="ok").pack()
        root.update()
        root.destroy()
        artwork.generate_cover("Self test", "Shelfwise")
        with tempfile.TemporaryDirectory() as folder:
            documents.member_card_pdf(
                {"full_name": "Test", "member_code": "M00001"}, "Test", Path(folder) / "c.pdf"
            )
        if with_mysql:
            _private_mysql()
    except Exception:
        logging.getLogger("shelfwise").exception("Self-test failed")
        return 1
    logging.getLogger("shelfwise").info("Self-test passed")
    return 0


def _private_mysql() -> None:
    from .db import Database
    from .db.local_server import LocalServer

    server = LocalServer()
    account = server.setup()
    try:
        database = Database(account)
        database.scalar("SELECT COUNT(*) FROM books")
        database.close()
    finally:
        assert server.stop_if_unused(), "MySQL did not stop"
    logging.getLogger("shelfwise").info("Private MySQL set up, used and stopped")
