"""
LangChain Tool declarations for every NewsData.io call the agent can make.

These wrap the existing, untouched functions in `app.services.news_service`
(the original capstone deliverable) so that an OpenAI chat model can select
and call them via LangChain's standard tool-calling (`bind_tools`) inside an
LCEL pipeline, per the requirement: "Calls to NewsData.io should be declared
as a tool, and tools and LLM should be called from LCEL pipeline."

`news_service.get_top_news()` hard-codes `size=5` and isn't parameterizable,
so `world_top_news` below reuses the module's private `_fetch_news` helper
directly to offer a real "Top N (max 10)" version without editing the
protected `news_service.py` file.
"""
from typing import Optional

from langchain_core.tools import tool

from app.services import news_service
from app.services.news_service import _fetch_news
from app.core.settings import MAX_ARTICLES_LIMIT, MIN_ARTICLES_LIMIT, DEFAULT_LANGUAGE


def _clamp_limit(limit: Optional[int]) -> int:
    if not limit:
        return MIN_ARTICLES_LIMIT
    return max(MIN_ARTICLES_LIMIT, min(int(limit), MAX_ARTICLES_LIMIT))


def world_top_news(language: str = DEFAULT_LANGUAGE, limit: int = MIN_ARTICLES_LIMIT) -> dict:
    """Server-side helper (Top-N variant of news_service.get_top_news)."""
    return _fetch_news({"language": language, "size": _clamp_limit(limit)})


@tool
def fetch_world_top_news(language: str = DEFAULT_LANGUAGE, limit: int = MIN_ARTICLES_LIMIT) -> dict:
    """Fetch the latest top world news headlines (no country/category filter).
    Use this for generic requests like 'give me the top world news' or
    'what's happening in the world today'.

    Args:
        language: ISO language code, e.g. 'en', 'hi', 'fr'.
        limit: number of articles to return (1-10).
    """
    return world_top_news(language=language, limit=_clamp_limit(limit))


@tool
def fetch_trending_topics(language: str = DEFAULT_LANGUAGE, limit: int = MIN_ARTICLES_LIMIT) -> dict:
    """Fetch currently trending news keywords/topics derived from top headlines.
    Use this when the user asks for 'trending topics' or 'what's trending'.

    Args:
        language: ISO language code, e.g. 'en', 'hi', 'fr'.
        limit: number of trending keywords to return (1-10).
    """
    return news_service.get_trending_topics(language=language, limit=_clamp_limit(limit))


@tool
def fetch_latest_news(language: str = DEFAULT_LANGUAGE, limit: int = MIN_ARTICLES_LIMIT) -> dict:
    """Fetch the latest general news headlines, in reverse-chronological order,
    with no topic/country filter. Use this for 'latest news headlines' style
    requests that don't mention a specific topic, country, or source.

    Args:
        language: ISO language code, e.g. 'en', 'hi', 'fr'.
        limit: number of articles to return (1-10).
    """
    return news_service.get_latest_news(language=language, limit=_clamp_limit(limit))


@tool
def fetch_news_by_source(source: str, language: str = DEFAULT_LANGUAGE, limit: int = MIN_ARTICLES_LIMIT) -> dict:
    """Fetch news headlines published by a specific source/domain (e.g. 'bbc', 'cnn').
    Use this when the user names a specific outlet.

    Args:
        source: the news source/domain name, e.g. 'bbc'.
        language: ISO language code, e.g. 'en', 'hi', 'fr'.
        limit: number of articles to return (1-10).
    """
    return news_service.get_news_by_source(source, language=language, limit=_clamp_limit(limit))


@tool
def fetch_news_filtered(
    query: Optional[str] = None,
    country: Optional[str] = None,
    category: Optional[str] = None,
    source: Optional[str] = None,
    language: str = DEFAULT_LANGUAGE,
    limit: int = MIN_ARTICLES_LIMIT,
) -> dict:
    """Fetch news using any combination of a free-text query, country, category
    and source filters together. Use this when the user's request mixes two
    or more of those filters (e.g. 'technology news from India about AI').

    Args:
        query: free-form search keywords, or None.
        country: ISO country code (e.g. 'in', 'us'), or None.
        category: one of the supported news categories, or None.
        source: news source/domain name, or None.
        language: ISO language code, e.g. 'en'.
        limit: number of articles to return (1-10).
    """
    return news_service.filter_news(
        country=country,
        category=category,
        query=query,
        source=source,
        language=language,
        limit=_clamp_limit(limit),
    )


@tool
def search_news_by_query(query: str, language: str = DEFAULT_LANGUAGE, limit: int = MIN_ARTICLES_LIMIT) -> dict:
    """Fetch news matching a single free-form search query, with no other filters.
    Use this for simple keyword searches (e.g. 'news about the stock market').

    Args:
        query: free-form search keywords.
        language: ISO language code, e.g. 'en'.
        limit: number of articles to return (1-10).
    """
    return news_service.search_news(query, language=language, limit=_clamp_limit(limit))


@tool
def fetch_news_by_category(category: str, language: str = DEFAULT_LANGUAGE, limit: int = MIN_ARTICLES_LIMIT) -> dict:
    """Fetch news filtered by a single category, e.g. 'sports', 'technology',
    'business', 'politics', 'environment'.

    Args:
        category: one of the supported news categories.
        language: ISO language code, e.g. 'en'.
        limit: number of articles to return (1-10).
    """
    return news_service.get_news_by_category(category, language=language, limit=_clamp_limit(limit))


@tool
def fetch_news_by_country(country: str, language: str = DEFAULT_LANGUAGE, limit: int = MIN_ARTICLES_LIMIT) -> dict:
    """Fetch news filtered by a single country, with no category filter.

    Args:
        country: ISO country code, e.g. 'in', 'us', 'gb'.
        language: ISO language code, e.g. 'en'.
        limit: number of articles to return (1-10).
    """
    return news_service.get_news_by_country(country, language=language, limit=_clamp_limit(limit))


@tool
def fetch_news_by_country_and_category(
    country: str, category: str, language: str = DEFAULT_LANGUAGE, limit: int = MIN_ARTICLES_LIMIT
) -> dict:
    """Fetch news filtered by both a country and a category together.

    Args:
        country: ISO country code, e.g. 'in', 'us', 'gb'.
        category: one of the supported news categories.
        language: ISO language code, e.g. 'en'.
        limit: number of articles to return (1-10).
    """
    return news_service.get_news_by_country_category(
        country, category, language=language, limit=_clamp_limit(limit)
    )


ALL_NEWS_TOOLS = [
    fetch_world_top_news,
    fetch_trending_topics,
    fetch_latest_news,
    fetch_news_by_source,
    fetch_news_filtered,
    search_news_by_query,
    fetch_news_by_category,
    fetch_news_by_country,
    fetch_news_by_country_and_category,
]

TOOLS_BY_NAME = {t.name: t for t in ALL_NEWS_TOOLS}
