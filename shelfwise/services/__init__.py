"""Business rules and SQL. The UI talks to the database only through these classes."""

from collections.abc import Callable
from datetime import datetime

from ..db import Database
from .accounts import Accounts
from .base import User
from .catalog import Catalog
from .circulation import Circulation
from .errors import NotAllowed, ShelfwiseError
from .importer import Importer
from .insights import Insights


class Services:
    def __init__(self, db: Database, clock: Callable[[], datetime] = datetime.now):
        self.db = db
        self.circulation = Circulation(db, clock)
        self.accounts = Accounts(db, clock, self.circulation)
        self.catalog = Catalog(db, clock, self.circulation)
        self.importer = Importer(self.catalog)
        self.insights = Insights(db, clock)


__all__ = ["NotAllowed", "Services", "ShelfwiseError", "User"]
