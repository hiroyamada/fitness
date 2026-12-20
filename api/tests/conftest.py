import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

# Point the app at a throwaway DB *before* anything imports overload_api.db.
# OVERLOAD_TEST_DB_URL runs the suite against another database, e.g. a Postgres test schema.
_tmp = Path(tempfile.mkdtemp()) / "test.db"
os.environ["OVERLOAD_DB_URL"] = os.environ.get("OVERLOAD_TEST_DB_URL") or f"sqlite:///{_tmp}"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from overload_api import models  # noqa: E402, F401
from overload_api.db import Base, SessionLocal, engine  # noqa: E402
from overload_api.main import app  # noqa: E402
from overload_api.services.catalog import seed_exercises  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db() -> Iterator[None]:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed_exercises(db)
    yield


@pytest.fixture
def db() -> Iterator[Session]:
    with SessionLocal() as s:
        yield s


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
