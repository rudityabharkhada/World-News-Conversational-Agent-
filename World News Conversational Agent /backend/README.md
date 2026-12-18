# Backend - World News Agent

FastAPI backend with LCEL/LangChain news agent logic, PostgreSQL persistent memory, logging, Langfuse hooks, and optional Auth0.

## Local start

```bash
copy .env.example .env
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Mac/Linux:

```bash
cp .env.example .env
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

## PostgreSQL

Create a local database first:

```sql
CREATE DATABASE world_news_agent;
```

Then fill `.env`:

```env
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=world_news_agent
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your_postgres_password_here
```

Tables are created automatically on backend startup.

## Auth0

Auth0 is optional. Leave Auth0 values blank for local dev mode.

## Swagger

```text
http://localhost:8000/docs
```
