from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ConversationCreateRequest(BaseModel):
    title: str | None = None


class MessageResponse(BaseModel):
    message_id: str
    conversation_id: str
    role: str
    content: str
    intent: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class ConversationSummary(BaseModel):
    conversation_id: str
    title: str
    selected_country: str | None = None
    selected_country_code: str | None = None
    preferences: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ConversationDetail(BaseModel):
    conversation_id: str
    title: str
    selected_country: str | None = None
    selected_country_code: str | None = None
    preferences: dict[str, Any] = Field(default_factory=dict)
    messages: list[MessageResponse] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ConversationListResponse(BaseModel):
    conversations: list[ConversationSummary] = Field(default_factory=list)


class ConversationPreferencesUpdateRequest(BaseModel):
    topics: list[str] | None = None
    summary_style: str | None = None
    country: str | None = None
    country_code: str | None = None
    limit: int | None = None


class ConversationPreferencesResponse(BaseModel):
    conversation_id: str
    preferences: dict[str, Any] = Field(default_factory=dict)
    ready: bool = False


class ConversationChatRequest(BaseModel):
    message: str


class ConversationChatResponse(BaseModel):
    conversation_id: str
    intent: str | None = None
    reply: str
    articles: list[Any] | None = None
    trending: list[Any] | None = None
    messages: list[MessageResponse] = Field(default_factory=list)


class GlobeClickRequest(BaseModel):
    country: str | None = None
    country_code: str | None = None
    lat: float | None = None
    lng: float | None = None


class GlobeClickResponse(BaseModel):
    conversation_id: str
    country: str | None = None
    country_code: str | None = None
    reply: str
    articles: list[Any] = Field(default_factory=list)
    messages: list[MessageResponse] = Field(default_factory=list)