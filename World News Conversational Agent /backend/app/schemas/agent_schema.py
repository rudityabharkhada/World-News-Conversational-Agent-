from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class IntentCategory(str, Enum):
    fetch_news = "fetch_news"
    summarize = "summarize"
    simplify = "simplify"
    digest = "digest"
    chitchat = "chitchat"


class IntentResult(BaseModel):
    """Structured output of the intent-classification LLM call."""

    category: IntentCategory = Field(description="The single best-matching intent category.")
    digest_topics: List[str] = Field(
        default_factory=list,
        description=(
            "Only for category='digest': topics explicitly named in the user's message "
            "(e.g. 'Sports', 'Technology'). Leave empty to use the user's saved favorite topics."
        ),
    )
    digest_style_override: Optional[str] = Field(
        default=None,
        description=(
            "Only for category='digest': one of 'Simple' | 'Detailed' | 'Bullet-Point' if the "
            "user explicitly asked for a style in this message, else None."
        ),
    )
    article_or_topic_text: Optional[str] = Field(
        default=None,
        description=(
            "Only for category='summarize' or 'simplify': the article text/URL or the topic "
            "description copied from the user's message."
        ),
    )
