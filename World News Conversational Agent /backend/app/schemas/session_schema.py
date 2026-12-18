from typing import List, Literal, Optional, Union

from pydantic import BaseModel, Field

from app.core.settings import (
    COUNTRY_CHOICES,
    LIMIT_CHOICES,
    SUMMARY_STYLE_CHOICES,
    TOPIC_CHOICES,
)

PreferenceStep = Literal["topics", "summary_style", "country", "limit"]


class SessionCreateResponse(BaseModel):
    session_id: str
    username: str
    role: str


class WizardControl(BaseModel):
    step: PreferenceStep
    type: Literal["checkbox", "radio", "country"]
    options: List[Union[str, int, dict]]


class WizardMessage(BaseModel):
    message: str
    control: Optional[WizardControl] = None
    completed: bool = False


class NewChatResponse(BaseModel):
    session_id: str
    messages: List[WizardMessage]


class PreferenceUpdateRequest(BaseModel):
    step: PreferenceStep
    value: Union[List[str], str, int, dict]


class PreferencesBulkUpdateRequest(BaseModel):
    topics: Optional[List[str]] = None
    summary_style: Optional[str] = None
    country: Optional[str] = None
    country_code: Optional[str] = None
    limit: Optional[int] = None


class PreferenceUpdateResponse(BaseModel):
    session_id: str
    messages: List[WizardMessage]
    ready: bool


class Preferences(BaseModel):
    topics: List[str] = Field(default_factory=list)
    summary_style: Optional[str] = None
    country: Optional[str] = None
    country_code: Optional[str] = None
    limit: Optional[int] = None


class PreferencesResponse(BaseModel):
    session_id: str
    preferences: Preferences
    ready: bool


class SessionStateResponse(BaseModel):
    session_id: str
    username: str
    role: str
    ready: bool
    preferences: Preferences
    history_length: int


class CloseChatResponse(BaseModel):
    session_id: str
    message: str = "Session preferences and conversation history have been cleared."


class WizardOptions(BaseModel):
    topics: List[str] = Field(default_factory=lambda: TOPIC_CHOICES)
    summary_style: List[str] = Field(default_factory=lambda: SUMMARY_STYLE_CHOICES)
    countries: List[dict] = Field(default_factory=lambda: COUNTRY_CHOICES)
    limit: List[int] = Field(default_factory=lambda: LIMIT_CHOICES)