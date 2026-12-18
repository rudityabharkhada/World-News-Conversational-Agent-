# World News Agent - Automated Test Report

## Objective

Validate the backend functionality of the World News Agent, including persistent conversation memory, preference handling, globe-based country news selection, mocked agent routing, and health APIs.

## Testing Tools

- pytest
- pytest-cov
- FastAPI TestClient
- PostgreSQL test database
- monkeypatch mocking for external NewsData/Gemini flows

## Test Database

Use a separate PostgreSQL database:

```text
world_news_agent_test
```

The test setup drops and recreates tables only in this test database.

## Run Tests

```bash
cd backend
uv sync --group dev
uv run pytest -q
```

## Generate Coverage Report

```bash
uv run pytest --cov=app --cov-report=term-missing --cov-report=html
```

Open:

```text
backend/htmlcov/index.html
```

Coverage above 90% can be shown if achieved, but it is not a hard condition in this project package.
