"""
Base SQLite en mémoire par défaut. Pour tester sur PostgreSQL :
    TEST_DATABASE_URL=postgresql+psycopg2://... pytest
"""

import os

os.environ["API_KEY"] = "cle-de-test-assez-longue"
os.environ["ADMIN_API_KEY"] = "cle-admin-de-test-longue"
os.environ["BLUELINK_IMPL"] = "mock"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.services.telematics import get_provider
from app.services.telematics.demo import DemoProvider

API_HEADERS = {"X-API-Key": "cle-de-test-assez-longue"}
ADMIN_HEADERS = {"X-API-Key": "cle-admin-de-test-longue"}


@pytest.fixture
def session_factory():
    url = os.getenv("TEST_DATABASE_URL")
    engine = (
        create_engine(url)
        if url
        else create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    )
    if not url:
        # Comme PostgreSQL : clés étrangères vérifiées, suppressions en cascade.
        event.listen(
            engine, "connect", lambda c, _: c.execute("PRAGMA foreign_keys=ON").close()
        )
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def provider():
    return DemoProvider()


@pytest.fixture
def client(session_factory, provider):
    def _db():
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_provider] = lambda: provider
    with TestClient(app, base_url="http://test/api/v1", headers=API_HEADERS) as c:
        yield c
    app.dependency_overrides.clear()
