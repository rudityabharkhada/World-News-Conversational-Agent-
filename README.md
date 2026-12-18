[README.md](https://github.com/user-attachments/files/36563616/README.md)
# World News Conversational Agent - Local Full Stack

This package is built for **local localhost execution without Docker Compose**.

It includes:

- FastAPI backend
- Existing LCEL/LangChain agent logic
- PostgreSQL persistent conversation memory
- React + Vite frontend
- ChatGPT-style previous-chat sidebar
- 3D globe UI using `react-globe.gl`
- Globe country click → fetch country news
- Iran included in country list
- Region removed from new UI and preference flow
- Local logging to `backend/logs/news_agent.log`
- Optional Auth0 and Langfuse support

## Folder structure

```text
world_news_agent_fullstack_local/
  backend/
    app/
      routers/
      schemas/
      services/
      core/
      database.py
      models.py
      main.py
    .env.example
    requirements.txt
    pyproject.toml

  frontend/
    src/
      App.jsx
      data/countries.js
      services/api.js
      styles.css
    .env.example
    package.json
    vite.config.js

  .env.example
  README.md
  CHANGES_FULLSTACK.md
```

## 1. PostgreSQL local setup

Install PostgreSQL locally and create one database:

```text
world_news_agent
```

You can create it using pgAdmin or psql:

```sql
CREATE DATABASE world_news_agent;
```

Tables are created automatically by the FastAPI backend on startup.

## 2. Backend environment

Go to backend folder and create `.env`:

```bash
cd backend
copy .env.example .env
```

On Mac/Linux:

```bash
cp .env.example .env
```

Fill your credentials:

```env
NEWS_API_KEY=your_api_key_here
GEMINI_API_KEY=your_gemini_api_key_here
POSTGRES_PASSWORD=your_postgres_password_here
```

Auth0 can stay blank for local testing. If Auth0 values are blank, backend runs in dev mode and treats requests as a demo authenticated User.

## 3. Backend run

From `backend/`:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

On Mac/Linux activation:

```bash
source .venv/bin/activate
```

Open Swagger:

```text
http://localhost:8000/docs
```

## 4. Frontend environment

Open another terminal:

```bash
cd frontend
copy .env.example .env
npm install
npm run dev
```

Open:

```text
http://localhost:5173
```

## Backend env template

```env
# --- Existing NewsData.io / app config (unchanged) ---
NEWS_API_KEY=your_api_key_here
NEWS_API_BASE_URL=https://newsdata.io/api/1
APP_NAME=World News Agent
APP_VERSION=1.0.0
DEBUG=True

# --- PostgreSQL persistent memory database ---
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=world_news_agent
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your_postgres_password_here

# Optional direct connection string. If DATABASE_URL is provided, it takes priority.
# DATABASE_URL=postgresql+psycopg://postgres:your_postgres_password_here@localhost:5432/world_news_agent

# --- GEMINI (LLM) ---
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL_NAME=gemini-3.5-flash
GEMINI_BASE_URL=

# --- Auth0 ---
AUTH0_DOMAIN=
AUTH0_CLIENT_ID=
AUTH0_CLIENT_SECRET=
AUTH0_AUDIENCE=
AUTH0_ROLES_CLAIM=https://world-news-agent.app/roles

# --- Langfuse ---
LANGFUSE_SECRET_KEY=
LANGFUSE_PUBLIC_KEY=
LANGFUSE_HOST=https://cloud.langfuse.com

# --- CORS ---
CORS_ORIGINS=http://localhost:5173

# --- Agent behaviour defaults ---
DEFAULT_LANGUAGE=en
DEFAULT_LOCAL_COUNTRY=in
SESSION_TTL_SECONDS=21600
```

## Main endpoints

```text
POST   /conversations
GET    /conversations
GET    /conversations/{conversation_id}
PATCH  /conversations/{conversation_id}/preferences
POST   /conversations/{conversation_id}/chat
POST   /conversations/{conversation_id}/globe-click
DELETE /conversations/{conversation_id}
```

## Persistent memory behavior

PostgreSQL is the permanent memory. The existing LangChain runtime history is rebuilt from PostgreSQL whenever an old conversation is opened.

```text
PostgreSQL messages → runtime LangChain history → LCEL pipeline → new messages saved to PostgreSQL
```

## Globe behavior

Clicking a country marker does this:

```text
country selected → preference saved → country news fetched → user/assistant messages saved → UI updated
```

Iran is included with country code:

```text
ir
```

## Logging

Logs are written here:

```text
backend/logs/news_agent.log
```

Logging covers API requests, session/conversation events, preferences, globe clicks, user/bot messages, intent classification, tool selection, news API request/response, article count, LCEL chain wrapping, LLM latency, and token usage when returned by the provider.
