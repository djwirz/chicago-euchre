"""Entry point for `uvicorn chicago_euchre_server.main:app`."""

from .app import create_app

app = create_app()
