from __future__ import annotations

import os
from urllib.parse import quote_plus

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

os.environ["AUTH0_DOMAIN"] = ""
os.environ["AUTH0_AUDIENCE"] = ""
os.environ["API_AUDIENCE"] = ""
os.environ["AUTH0_ALLOW_DEV_FALLBACK"] = "True"
os.environ["LANGFUSE_SECRET_KEY"] = ""
os.environ["LANGFUSE_PUBLIC_KEY"] = ""
os.environ["NEWS_API_KEY"] = "test-news-key"
os.environ["NEWS_API_BASE_URL"] = "https://newsdata.io/api/1"
os.environ["GEMINI_API_KEY"] = "test-gemini-key"
os.environ["GEMINI_MODEL_NAME"] = "gemini-2.5-flash"
os.environ["GEMINI_BASE_URL"] = ""

# Automated tests should run without requiring a local PostgreSQL service.
# If TEST_DATABASE_URL is provided, it is respected. Otherwise a local SQLite
# test database is used. Production/runtime still uses PostgreSQL from .env.
os.environ["DATABASE_URL"] = os.getenv(
    "TEST_DATABASE_URL",
    "sqlite+pysqlite:///./world_news_agent_test.sqlite3",
)

if "world_news_agent_test" not in os.environ["DATABASE_URL"]:
    raise RuntimeError("Tests must run only on a world_news_agent_test database.")

from app.database import engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402

TestingSessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    class_=Session,
)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(autouse=True)
def reset_test_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db_session():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def sample_articles():
    return [
        {
            "title": "India technology headline",
            "description": "A short description of a technology update.",
            "source_name": "Test Source",
            "link": "https://example.com/article-1",
            "pubDate": "2026-07-06 10:00:00",
            "image_url": None,
        },
        {
            "title": "Second technology headline",
            "description": "Another short description.",
            "source_name": "Another Source",
            "link": "https://example.com/article-2",
            "pubDate": "2026-07-06 11:00:00",
            "image_url": None,
        },
    ]
