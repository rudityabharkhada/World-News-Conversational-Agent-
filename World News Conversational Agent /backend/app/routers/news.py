from typing import List

from fastapi import APIRouter, Query

from app.schemas.news_schema import (
    NewsResponse,
    Country,
    Category,
    TrendingResponse
)

from app.services.news_service import (
    get_supported_countries,
    get_supported_categories,
    get_top_news,
    get_latest_news,
    search_news,
    get_news_by_category,
    get_news_by_country,
    get_news_by_country_category,
    get_news_by_source,
    filter_news,
    get_trending_topics
)

router = APIRouter(
    prefix="/news",
    tags=["News"]
)


@router.get(
    "/countries",
    response_model=List[Country],
    summary="Supported Countries"
)
def countries():
    return get_supported_countries()


@router.get(
    "/categories",
    response_model=List[Category],
    summary="Supported Categories"
)
def categories():
    return get_supported_categories()


@router.get(
    "/top5",
    response_model=NewsResponse,
    summary="Top 5 World News"
)
def top_news(
    language: str = Query(
        default="en",
        description="Language code (en, hi, fr, etc.)"
    )
):
    return get_top_news(language)


@router.get(
    "/trending",
    response_model=TrendingResponse,
    summary="Trending Topics"
)
def trending_topics(
    language: str = Query(
        default="en",
        description="Language code (en, hi, fr, etc.)"
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=20
    )
):
    return get_trending_topics(language, limit)


@router.get(
    "/latest",
    response_model=NewsResponse,
    summary="Latest News"
)
def latest_news(
    language: str = Query(
        default="en",
        description="Language code (en, hi, fr, etc.)"
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=20
    )
):
    return get_latest_news(language, limit)


@router.get(
    "/source/{source}",
    response_model=NewsResponse,
    summary="News by Source"
)
def source_news(
    source: str,
    language: str = Query(
        default="en",
        description="Language code (en, hi, fr, etc.)"
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=20
    )
):
    return get_news_by_source(source, language, limit)


@router.get(
    "/filter",
    response_model=NewsResponse,
    summary="Filter News"
)
def filter_news_endpoint(
    country: str | None = None,
    category: str | None = None,
    query: str | None = None,
    source: str | None = None,
    language: str = Query(
        default="en",
        description="Language code (en, hi, fr, etc.)"
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=20
    )
):
    return filter_news(
        country=country,
        category=category,
        query=query,
        source=source,
        language=language,
        limit=limit
    )


@router.get(
    "/search",
    response_model=NewsResponse,
    summary="Search News"
)
def search(
    query: str,
    language: str = Query(
        default="en",
        description="Language code (en, hi, fr, etc.)"
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=20
    )
):
    return search_news(query, language, limit)


@router.get(
    "/category/{category}",
    response_model=NewsResponse,
    summary="News by Category"
)
def category_news(
    category: str,
    language: str = Query(
        default="en",
        description="Language code (en, hi, fr, etc.)"
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=20
    )
):
    return get_news_by_category(category, language, limit)


@router.get(
    "/country/{country}",
    response_model=NewsResponse,
    summary="News by Country"
)
def country_news(
    country: str,
    language: str = Query(
        default="en",
        description="Language code (en, hi, fr, etc.)"
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=20
    )
):
    return get_news_by_country(country, language, limit)


@router.get(
    "/country/{country}/category/{category}",
    response_model=NewsResponse,
    summary="News by Country and Category"
)
def country_category_news(
    country: str,
    category: str,
    language: str = Query(
        default="en",
        description="Language code (en, hi, fr, etc.)"
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=20
    )
):
    return get_news_by_country_category(
        country,
        category,
        language,
        limit
    )