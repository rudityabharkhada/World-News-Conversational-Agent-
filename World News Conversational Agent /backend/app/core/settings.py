import os
from urllib.parse import quote_plus

from dotenv import load_dotenv

load_dotenv()


def _bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)

    if value is None:
        return default

    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _csv_env(name: str, default: str = "") -> list[str]:
    value = os.getenv(name, default)

    return [item.strip() for item in value.split(",") if item.strip()]


# ---------------------------------------------------------------------------
# App config
# ---------------------------------------------------------------------------
APP_NAME = os.getenv("APP_NAME", "World News Agent")
APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
DEBUG = _bool_env("DEBUG", True)


# ---------------------------------------------------------------------------
# NewsData.io config
# ---------------------------------------------------------------------------
NEWS_API_KEY = os.getenv("NEWS_API_KEY", "")
NEWS_API_BASE_URL = os.getenv("NEWS_API_BASE_URL", "https://newsdata.io/api/1").strip()

# Remove accidental wrong endings like /latest? from .env
NEWS_API_BASE_URL = NEWS_API_BASE_URL.replace("/latest?", "").replace("/latest", "").rstrip("/")


# ---------------------------------------------------------------------------
# PostgreSQL persistent memory database
# ---------------------------------------------------------------------------
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")
POSTGRES_DB = os.getenv("POSTGRES_DB", "world_news_agent")
POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "postgres")

_ENCODED_POSTGRES_USER = quote_plus(POSTGRES_USER)
_ENCODED_POSTGRES_PASSWORD = quote_plus(POSTGRES_PASSWORD)

DATABASE_URL = os.getenv("DATABASE_URL") or (
    f"postgresql+psycopg://{_ENCODED_POSTGRES_USER}:{_ENCODED_POSTGRES_PASSWORD}"
    f"@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"
)


# ---------------------------------------------------------------------------
# Gemini / LLM config
# ---------------------------------------------------------------------------
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL_NAME = os.getenv("GEMINI_MODEL_NAME", "gemini-2.5-flash")
GEMINI_BASE_URL = os.getenv("GEMINI_BASE_URL", "").strip()


# ---------------------------------------------------------------------------
# Groq fallback LLM config
#
# Used automatically whenever the primary Gemini call fails (timeout, rate
# limit, auth error, empty response, etc). Leave GROQ_API_KEY blank to
# disable the fallback and go straight to each chain's deterministic
# fallback text.
# ---------------------------------------------------------------------------
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL_NAME = os.getenv("GROQ_MODEL_NAME", "llama-3.3-70b-versatile")


# ---------------------------------------------------------------------------
# Auth0 config
# ---------------------------------------------------------------------------
AUTH0_DOMAIN = os.getenv("AUTH0_DOMAIN", "").strip().replace("https://", "").replace("http://", "").rstrip("/")
AUTH0_CLIENT_ID = os.getenv("AUTH0_CLIENT_ID", "")
AUTH0_CLIENT_SECRET = os.getenv("AUTH0_CLIENT_SECRET", "")

# Supports both names:
# AUTH0_AUDIENCE is used by our backend
# API_AUDIENCE is what you currently have in .env
AUTH0_AUDIENCE = (os.getenv("AUTH0_AUDIENCE") or os.getenv("API_AUDIENCE", "")).strip()

AUTH0_ROLE_NAMESPACE = os.getenv("AUTH0_ROLE_NAMESPACE", "https://stateful-agent.com").rstrip("/")
AUTH0_ROLES_CLAIM = os.getenv(
    "AUTH0_ROLES_CLAIM",
    f"{AUTH0_ROLE_NAMESPACE}/roles",
)

AUTH0_ALGORITHMS = ["RS256"]
ALGORITHMS = os.getenv("ALGORITHMS", "RS256")

# For local testing, keep AUTH0_DOMAIN and AUTH0_AUDIENCE blank.
# If both are filled, backend expects Bearer token from frontend.
AUTH0_ALLOW_DEV_FALLBACK = _bool_env("AUTH0_ALLOW_DEV_FALLBACK", True)
AUTH_DEV_MODE = not (AUTH0_DOMAIN and AUTH0_AUDIENCE)


# ---------------------------------------------------------------------------
# Langfuse config
# ---------------------------------------------------------------------------
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY", "").strip().strip('"')
LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip().strip('"')

# Supports both names:
# LANGFUSE_HOST is used by code
# LANGFUSE_BASE_URL is what you currently have in .env
LANGFUSE_HOST = (
    os.getenv("LANGFUSE_HOST")
    or os.getenv("LANGFUSE_BASE_URL")
    or "https://cloud.langfuse.com"
).strip().strip('"')

LANGFUSE_ENABLED = bool(LANGFUSE_SECRET_KEY and LANGFUSE_PUBLIC_KEY)


# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------
CORS_ORIGINS = _csv_env(
    "CORS_ORIGINS",
    "http://localhost:5173,http://localhost:3000",
)


# ---------------------------------------------------------------------------
# Agent behaviour defaults
# ---------------------------------------------------------------------------
DEFAULT_LANGUAGE = os.getenv("DEFAULT_LANGUAGE", "en")
DEFAULT_LOCAL_COUNTRY = os.getenv("DEFAULT_LOCAL_COUNTRY", "in").lower()
DEFAULT_COUNTRY_CODE = os.getenv("DEFAULT_COUNTRY_CODE", DEFAULT_LOCAL_COUNTRY).lower()

SESSION_TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", "21600"))

MIN_ARTICLES_LIMIT = 5
MAX_ARTICLES_LIMIT = 10
DEFAULT_ARTICLES_LIMIT = int(os.getenv("DEFAULT_ARTICLES_LIMIT", "5"))


# ---------------------------------------------------------------------------
# UI preference choices
# ---------------------------------------------------------------------------
TOPIC_CHOICES = [
    "Business",
    "Crime",
    "Domestic",
    "Education",
    "Entertainment",
    "Environment",
    "Food",
    "Finance",
    "Health",
    "Lifestyle",
    "Politics",
    "Science",
    "Sports",
    "Technology",
    "Top",
    "Tourism",
    "World",
]

SUMMARY_STYLE_CHOICES = [
    "Simple",
    "Detailed",
    "Bullet-Point",
]

LIMIT_CHOICES = [5, 6, 7, 8, 9, 10]


# ---------------------------------------------------------------------------
# NewsData category choices
# ---------------------------------------------------------------------------
CATEGORY_CHOICES = [
    "business",
    "crime",
    "domestic",
    "education",
    "entertainment",
    "environment",
    "food",
    "health",
    "lifestyle",
    "politics",
    "science",
    "sports",
    "technology",
    "top",
    "tourism",
    "world",
]

TOPIC_TO_CATEGORY = {
    "Business": "business",
    "Crime": "crime",
    "Domestic": "domestic",
    "Education": "education",
    "Entertainment": "entertainment",
    "Environment": "environment",
    "Food": "food",
    "Finance": "business",
    "Health": "health",
    "Lifestyle": "lifestyle",
    "Politics": "politics",
    "Science": "science",
    "Sports": "sports",
    "Technology": "technology",
    "Top": "top",
    "Tourism": "tourism",
    "World": "world",
}


# ---------------------------------------------------------------------------
# Supported countries for globe click and preferences
# ---------------------------------------------------------------------------
COUNTRY_CHOICES = [
    {"code": "", "name": "World", "lat": 0.0, "lng": 0.0},
    {"code": "in", "name": "India", "lat": 20.5937, "lng": 78.9629},
    {"code": "us", "name": "United States", "lat": 37.0902, "lng": -95.7129},
    {"code": "gb", "name": "United Kingdom", "lat": 55.3781, "lng": -3.4360},
    {"code": "ca", "name": "Canada", "lat": 56.1304, "lng": -106.3468},
    {"code": "au", "name": "Australia", "lat": -25.2744, "lng": 133.7751},
    {"code": "fr", "name": "France", "lat": 46.2276, "lng": 2.2137},
    {"code": "de", "name": "Germany", "lat": 51.1657, "lng": 10.4515},
    {"code": "jp", "name": "Japan", "lat": 36.2048, "lng": 138.2529},
    {"code": "ir", "name": "Iran", "lat": 32.4279, "lng": 53.6880},
    {"code": "ae", "name": "United Arab Emirates", "lat": 23.4241, "lng": 53.8478},
    {"code": "cn", "name": "China", "lat": 35.8617, "lng": 104.1954},
    {"code": "ru", "name": "Russia", "lat": 61.5240, "lng": 105.3188},
    {"code": "br", "name": "Brazil", "lat": -14.2350, "lng": -51.9253},
    {"code": "sg", "name": "Singapore", "lat": 1.3521, "lng": 103.8198},
]

COUNTRY_CODES = [country["code"] for country in COUNTRY_CHOICES]

COUNTRY_CODE_TO_NAME = {
    country["code"]: country["name"]
    for country in COUNTRY_CHOICES
}

COUNTRY_NAME_TO_CODE = {
    country["name"].lower(): country["code"]
    for country in COUNTRY_CHOICES
}