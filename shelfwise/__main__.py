"""`python -m shelfwise`."""

import logging
import sys
from logging.handlers import RotatingFileHandler

from .config import home_dir


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            RotatingFileHandler(
                home_dir() / "shelfwise.log", maxBytes=500_000, backupCount=2, encoding="utf-8"
            )
        ],
    )
    if sys.argv[1:2] == ["--self-test"]:
        from .selftest import run

        sys.exit(run(with_mysql="--with-mysql" in sys.argv))
    from .config import load_db_config
    from .db.local_server import LocalServer
    from .ui.app import App

    app = App()
    app.mainloop()
    server = LocalServer()
    if server.manages(load_db_config()):  # the private MySQL stops with the app
        if app.db:
            app.db.close()
        server.stop_if_unused()


if __name__ == "__main__":
    main()
