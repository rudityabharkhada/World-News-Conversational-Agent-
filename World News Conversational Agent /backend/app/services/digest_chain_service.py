"""
Digest creation chain.
"""

import json
import math
import time
from typing import AsyncGenerator, List, Optional

from langchain_core.runnables import Runnable, RunnableConfig, RunnableLambda

from app.core.settings import MAX_ARTICLES_LIMIT, MIN_ARTICLES_LIMIT, TOPIC_TO_CATEGORY
from app.services.llm_service import ainvoke_text_with_fallback, astream_text_with_fallback
from app.services.news_tools_service import TOOLS_BY_NAME
from app.services.observability_logger import (
    count_articles_from_result,
    log_event,
    short_text,
)
from app.services.prompts_service import get_digest_prompt
from app.services.style_utils import resolve_style


_CANONICAL_TOPICS = {
    topic.lower(): topic
    for topic in TOPIC_TO_CATEGORY
}


def _canonicalize_topics(topics: List[str]) -> List[str]:
    canonical = []

    for topic in topics or []:
        match = _CANONICAL_TOPICS.get(str(topic).strip().lower())

        if match and match not in canonical:
            canonical.append(match)

    return canonical


def _resolve_topics(payload: dict) -> List[str]:
    intent = payload["intent"]

    explicit = _canonicalize_topics(
        getattr(intent, "digest_topics", None) or []
    )

    if explicit:
        return explicit

    favorites = _canonicalize_topics(
        payload.get("preferences", {}).get("topics") or []
    )

    if favorites:
        return favorites

    return ["Technology", "Politics"]


async def _fetch_topics(payload: dict, config: Optional[RunnableConfig] = None) -> dict:
    preferences = payload.get("preferences") or {}

    topics = _resolve_topics(payload)

    total_limit = preferences.get("limit") or MIN_ARTICLES_LIMIT

    per_topic_limit = max(
        1,
        min(
            MAX_ARTICLES_LIMIT,
            math.ceil(total_limit / max(1, len(topics))),
        ),
    )

    log_event(
        "digest_fetch_started",
        topics=topics,
        total_limit=total_limit,
        per_topic_limit=per_topic_limit,
    )

    country_code = preferences.get("country_code")

    if country_code:
        category_tool = TOOLS_BY_NAME["fetch_news_by_country_and_category"]
    else:
        category_tool = TOOLS_BY_NAME["fetch_news_by_category"]

    digest_data = {}
    flattened_articles = []

    for topic in topics:
        category = TOPIC_TO_CATEGORY[topic]

        if country_code:
            tool_args = {
                "country": country_code,
                "category": category,
                "limit": per_topic_limit,
            }
        else:
            tool_args = {
                "category": category,
                "limit": per_topic_limit,
            }

        started_at = time.perf_counter()

        result = await category_tool.ainvoke(tool_args, config=config)

        elapsed_ms = round((time.perf_counter() - started_at) * 1000, 2)

        articles = result.get("results", [])

        digest_data[topic] = [
            article.model_dump() if hasattr(article, "model_dump") else article
            for article in articles
        ]

        flattened_articles.extend(articles)

        log_event(
            "digest_topic_fetch_completed",
            topic=topic,
            category=category,
            country_code=country_code or "world",
            latency_ms=elapsed_ms,
            article_count=count_articles_from_result(result),
            status=result.get("status") if isinstance(result, dict) else "unknown",
        )

    log_event(
        "lcel_step_completed",
        step="digest_fetch_topics",
        topics=topics,
        total_articles=len(flattened_articles),
    )

    return {
        **payload,
        "topics": topics,
        "digest_data": digest_data,
        "flattened_articles": flattened_articles,
    }


def _fallback_digest(digest_data: dict, topics: list[str]) -> str:
    lines = ["Here is your personalized news digest:"]

    for topic in topics:
        lines.append(f"\n## {topic}")

        articles = digest_data.get(topic) or []

        if not articles:
            lines.append("- No fresh headlines found for this topic.")
            continue

        for article in articles:
            title = article.get("title") if isinstance(article, dict) else getattr(article, "title", "Untitled")
            source = article.get("source_name") if isinstance(article, dict) else getattr(article, "source_name", "Unknown source")

            lines.append(f"- {title} — {source}")

    return "\n".join(lines)


async def _compile_digest(payload: dict, config: Optional[RunnableConfig] = None) -> dict:
    intent = payload["intent"]
    preferences = payload.get("preferences") or {}

    style = resolve_style(
        payload.get("message", ""),
        preferences.get("summary_style"),
        explicit_override=getattr(intent, "digest_style_override", None),
    )

    digest_data = payload.get("digest_data") or {}
    topics = payload.get("topics") or []

    digest_json = json.dumps(digest_data)

    prompt = get_digest_prompt()

    variables = {
        "input": payload.get("message", ""),
        "message": payload.get("message", ""),
        "history": payload.get("history", []),
        "style": style,
        "summary_style": style,
        "topics": ", ".join(topics),
        "country": preferences.get("country") or "",
        "country_code": preferences.get("country_code") or "",
        "digest_json": digest_json,
        "news_items": digest_json,
    }

    try:
        reply, provider = await ainvoke_text_with_fallback(
            prompt,
            variables,
            config=config,
            temperature=0.4,
            stage="compile_digest",
        )

        log_event(
            "digest_generation_success",
            provider=provider,
            style=style,
            topics=topics,
            article_count=len(payload.get("flattened_articles", [])),
            reply_preview=short_text(reply),
        )

    except Exception as exc:
        reply = _fallback_digest(digest_data, topics)

        log_event(
            "digest_fallback_used",
            error=str(exc),
            reply_preview=short_text(reply),
        )

    return {
        "intent": "digest",
        "reply": reply,
        "articles": payload.get("flattened_articles", []),
        "trending": None,
    }


def build_digest_chain() -> Runnable:
    log_event(
        "lcel_chain_wrapped",
        chain="digest_chain",
        lcel="RunnableLambda(_fetch_topics) | RunnableLambda(_compile_digest)",
        internal_lcel="compile_digest: ChatPromptTemplate | LLM (Gemini, Groq fallback) | astream",
    )

    return RunnableLambda(_fetch_topics) | RunnableLambda(_compile_digest)


async def stream_digest(
    payload: dict,
    config: Optional[RunnableConfig] = None,
) -> AsyncGenerator[dict, None]:
    """SSE variant of `_fetch_topics` + `_compile_digest` combined."""
    fetched = await _fetch_topics(payload, config=config)

    intent = fetched["intent"]
    preferences = fetched.get("preferences") or {}

    style = resolve_style(
        fetched.get("message", ""),
        preferences.get("summary_style"),
        explicit_override=getattr(intent, "digest_style_override", None),
    )

    digest_data = fetched.get("digest_data") or {}
    topics = fetched.get("topics") or []
    flattened_articles = fetched.get("flattened_articles", [])

    digest_json = json.dumps(digest_data)

    prompt = get_digest_prompt()

    variables = {
        "input": fetched.get("message", ""),
        "message": fetched.get("message", ""),
        "style": style,
        "summary_style": style,
        "topics": ", ".join(topics),
        "country": preferences.get("country") or "",
        "country_code": preferences.get("country_code") or "",
        "digest_json": digest_json,
        "news_items": digest_json,
    }

    reply = ""
    provider = None
    sent_any = False

    async for event in astream_text_with_fallback(
        prompt,
        variables,
        config=config,
        temperature=0.4,
        stage="compile_digest",
        min_length=1,
    ):
        if event["type"] == "chunk":
            sent_any = True
            yield event
        elif event["type"] == "replace":
            sent_any = False
            yield event
        else:  # stream_result
            reply = event["text"]
            provider = event["provider"]

    if provider is None:
        reply = _fallback_digest(digest_data, topics)

        yield {"type": "replace" if sent_any else "chunk", "text": reply}

        log_event(
            "digest_fallback_used",
            reply_preview=short_text(reply),
        )
    else:
        log_event(
            "digest_generation_success",
            provider=provider,
            style=style,
            topics=topics,
            article_count=len(flattened_articles),
            reply_preview=short_text(reply),
        )

    yield {
        "type": "done",
        "intent": "digest",
        "reply": reply,
        "articles": flattened_articles,
        "trending": None,
    }