import random
from collections.abc import Iterator

import pytest
from chicago_euchre import Settings
from starlette.testclient import TestClient

from chicago_euchre_server.app import create_app
from chicago_euchre_server.tables import Tables


@pytest.fixture
def tables() -> Tables:
    return Tables(settings=Settings(winning_score=10), rng=random.Random(7))


@pytest.fixture
def tc(tables: Tables) -> Iterator[TestClient]:
    with TestClient(create_app(tables=tables)) as client:
        yield client


@pytest.fixture
def fast_tc(tables: Tables) -> Iterator[TestClient]:
    """No rate limit: scripted phones play far faster than people."""
    with TestClient(create_app(tables=tables, burst=10**9, per_second=1e9)) as client:
        yield client
