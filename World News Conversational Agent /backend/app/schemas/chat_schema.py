from typing import List, Optional
from pydantic import BaseModel, Field

from app.schemas.news_schema import NewsArticle, TrendingTopic


class ChatMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, description="The user's chat message")


class ChatMessageResponse(BaseModel):
    status: str = "success"
    intent: str
    reply: str
    articles: Optional[List[NewsArticle]] = None
    trending: Optional[List[TrendingTopic]] = None


class ChatHistoryTurn(BaseModel):
    role: str
    content: str


class ChatHistoryResponse(BaseModel):
    session_id: str
    history: List[ChatHistoryTurn]
