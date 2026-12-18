import re
from collections import Counter
from html import unescape
from urllib.parse import urlencode

import requests
from fastapi import HTTPException

from app.core.config import NEWS_API_KEY, NEWS_API_BASE_URL
from app.schemas.news_schema import (
    NewsArticle,
    Country,
    Category,
    TrendingTopic
)
from app.services.observability_logger import log_event


def _clean_html(value):
    if not value:
        return value
    text = unescape(str(value))
    text = re.sub(r"(?is)<script.*?>.*?</script>", " ", text)
    text = re.sub(r"(?is)<style.*?>.*?</style>", " ", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = text.replace("<![CDATA[", "").replace("]]>", "")
    return re.sub(r"\s+", " ", text).strip()


def _fetch_news(params: dict):
    params["apikey"] = NEWS_API_KEY
    safe_params = {**params, "apikey": "***masked***"}
    request_url = f"{NEWS_API_BASE_URL}/news?{urlencode(safe_params)}"
    log_event("news_api_request", request_url=request_url, params=safe_params)

    try:
        response = requests.get(
            f"{NEWS_API_BASE_URL}/news",
            params=params,
            timeout=10
        )
        log_event(
            "news_api_response",
            status_code=response.status_code,
            reason=response.reason,
            request_url=request_url,
        )
        response.raise_for_status()

        data = response.json()

        articles = [
            NewsArticle(
                title=_clean_html(item.get("title")),
                description=_clean_html(item.get("description")),
                source_name=_clean_html(item.get("source_name")),
                pubDate=item.get("pubDate"),
                image_url=item.get("image_url"),
                link=item.get("link")
            )
            for item in data.get("results", [])
        ]

        log_event(
            "news_articles_fetched",
            article_count=len(articles),
            request_url=request_url,
            status="success",
        )

        return {
            "status": "success",
            "totalResults": len(articles),
            "results": articles
        }

    except requests.exceptions.Timeout:
        log_event("news_api_error", error_type="timeout", request_url=request_url)
        raise HTTPException(status_code=504, detail="News service request timed out.")

    except requests.exceptions.HTTPError as e:
        log_event("news_api_error", error_type="http_error", request_url=request_url, error=str(e))
        raise HTTPException(status_code=502, detail=f"News API returned an error: {str(e)}")

    except requests.exceptions.RequestException as e:
        log_event("news_api_error", error_type="request_exception", request_url=request_url, error=str(e))
        raise HTTPException(status_code=500, detail=f"Unable to connect to News API: {str(e)}")


def get_supported_countries():
    return [
        Country(code="", name="World"),
        Country(code="in", name="India"),
        Country(code="us", name="United States"),
        Country(code="gb", name="United Kingdom"),
        Country(code="ca", name="Canada"),
        Country(code="au", name="Australia"),
        Country(code="fr", name="France"),
        Country(code="de", name="Germany"),
        Country(code="jp", name="Japan"),
        Country(code="ir", name="Iran"),
        Country(code="ae", name="United Arab Emirates"),
        Country(code="cn", name="China"),
        Country(code="ru", name="Russia"),
        Country(code="br", name="Brazil"),
        Country(code="sg", name="Singapore")
    ]


def get_supported_categories():
    return [
        Category(name="business"),
        Category(name="crime"),
        Category(name="domestic"),
        Category(name="education"),
        Category(name="entertainment"),
        Category(name="environment"),
        Category(name="food"),
        Category(name="health"),
        Category(name="lifestyle"),
        Category(name="politics"),
        Category(name="science"),
        Category(name="sports"),
        Category(name="technology"),
        Category(name="top"),
        Category(name="tourism"),
        Category(name="world")
    ]


def get_top_news(language="en"):
    return _fetch_news({
        "language": language,
        "size": 5
    })


def get_latest_news(language="en", limit=10):
    return _fetch_news({
        "language": language,
        "size": limit
    })


def search_news(query, language="en", limit=10):
    return _fetch_news({
        "q": query,
        "language": language,
        "size": limit
    })


def get_news_by_category(category, language="en", limit=10):
    return _fetch_news({
        "category": category,
        "language": language,
        "size": limit
    })


def get_news_by_country(country, language="en", limit=10):
    return _fetch_news({
        "country": country,
        "language": language,
        "size": limit
    })


def get_news_by_country_category(country, category, language="en", limit=10):
    return _fetch_news({
        "country": country,
        "category": category,
        "language": language,
        "size": limit
    })


def get_news_by_source(source, language="en", limit=10):
    return _fetch_news({
        "domain": source,
        "language": language,
        "size": limit
    })


def filter_news(
    country=None,
    category=None,
    query=None,
    source=None,
    language="en",
    limit=10
):
    params = {
        "language": language,
        "size": limit
    }

    if country:
        params["country"] = country

    if category:
        params["category"] = category

    if query:
        params["q"] = query

    if source:
        params["domain"] = source

    return _fetch_news(params)


def get_trending_topics(language="en", limit=10):
    news = get_top_news(language)
    articles = news.get("results", [])

    stop_words = {
        "the", "and", "for", "with", "from", "this", "that",
        "into", "over", "after", "have", "will", "about",
        "their", "they", "said", "news", "latest", "new",
        "its", "his", "her"
    }

    words = []

    for article in articles:
        title = article.title or ""
        title_words = re.findall(r"[A-Za-z]+", title)

        words.extend(
            word.title()
            for word in title_words
            if len(word) > 3 and word.lower() not in stop_words
        )

    counter = Counter(words)

    trending = [
        TrendingTopic(keyword=word, count=count)
        for word, count in counter.most_common(limit)
    ]

    return {
        "status": "success",
        "trending": trending
    }