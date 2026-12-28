"""A Postgres store for a test, in a schema of its own.

`CHICAGO_TEST_DATABASE_URL` names a throwaway database, reached directly (not through a
pooler). Without it these tests are skipped, except in CI, where it must be set.
"""

import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import psycopg
import pytest

from chicago_euchre_server.store_postgres import PostgresStore


def database_url() -> str:
    url = os.environ.get("CHICAGO_TEST_DATABASE_URL")
    if url:
        return url
    if os.environ.get("CI"):
        pytest.fail("CI must set CHICAGO_TEST_DATABASE_URL")
    pytest.skip("set CHICAGO_TEST_DATABASE_URL to run the Postgres tests")


@asynccontextmanager
async def postgres_store(
    kind: type[PostgresStore] = PostgresStore,
) -> AsyncIterator[PostgresStore]:
    url = database_url()
    schema = f"test_{secrets.token_hex(8)}"
    store = kind(url, schema=schema)
    await store.open()
    try:
        yield store
    finally:
        await store.close()
        async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
            await conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
