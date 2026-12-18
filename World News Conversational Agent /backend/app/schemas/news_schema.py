from typing import List, Optional
from pydantic import BaseModel


class NewsArticle(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    source_name: Optional[str] = None
    pubDate: Optional[str] = None
    image_url: Optional[str] = None
    link: Optional[str] = None


class NewsResponse(BaseModel):
    status: str
    totalResults: int
    results: List[NewsArticle]


class Country(BaseModel):
    code: str
    name: str


class Category(BaseModel):
    name: str


class TrendingTopic(BaseModel):
    keyword: str
    count: int


class TrendingResponse(BaseModel):
    status: str
    trending: List[TrendingTopic]


class ErrorResponse(BaseModel):
    status: str
    message: str