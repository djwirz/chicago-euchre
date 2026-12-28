"""Entry point for `uvicorn chicago_euchre_server.main:app`."""

import os

from .app import KEEP_DAYS, create_app
from .store_postgres import PostgresStore
from .tables import Tables

# Unset, which is how the live service runs today: tables are kept in memory only.
url = os.environ.get("DATABASE_URL")
app = create_app(
    tables=Tables(store=PostgresStore(url)) if url else None,
    keep_days=int(os.environ.get("CHICAGO_KEEP_DAYS", KEEP_DAYS)),
)
