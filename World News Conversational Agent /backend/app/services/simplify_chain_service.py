from __future__ import annotations

from typing import Any, AsyncGenerator, Optional

from langchain_core.runnables import Runnable, RunnableConfig, RunnableLambda

from app.services.llm_service import ainvoke_text_with_fallback, astream_text_with_fallback
from app.services.observability_logger import log_event, short_text
from app.services.prompts_service import get_simplify_prompt


def _content(message: Any) -> str:
    if isinstance(message, dict):
        return message.get("content") or ""
    return getattr(message, "content", "") or ""


def _role(message: Any) -> str:
    if isinstance(message, dict):
        return message.get("role") or ""

    message_type = getattr(message, "type", "")

    if message_type in {"ai", "assistant"}:
        return "assistant"

    if message_type in {"human", "user"}:
        return "user"

    return ""


def _intent(message: Any) -> str:
    if isinstance(message, dict):
        return message.get("intent") or ""
    return getattr(message, "intent", "") or ""


def _metadata(message: Any) -> dict:
    if isinstance(message, dict):
        return message.get("metadata") or message.get("message_metadata") or {}
    return getattr(message, "metadata", {}) or {}


def _articles_to_text(articles: list[dict]) -> str:
    lines = []

    for index, article in enumerate(articles[:10], start=1):
        title = article.get("title") or "Untitled"
        source = article.get("source_name") or article.get("source") or "Unknown source"
        published = article.get("pubDate") or article.get("published_date") or ""
        description = article.get("description") or ""

        lines.append(
            f"{index}. {title} — {source}"
            + (f" | Published: {published}" if published else "")
            + (f"\n   {description}" if description else "")
        )

    return "\n\n".join(lines)


def _latest_context(payload: dict) -> str:
    for message in reversed(payload.get("context_messages") or []):
        if _role(message) != "assistant":
            continue

        intent = _intent(message)
        metadata = _metadata(message)
        content = _content(message)

        if intent == "fetch_news":
            articles = metadata.get("articles") or []

            if articles:
                return _articles_to_text(articles)

            if content:
                return content

    for message in reversed(payload.get("context_messages") or []):
        if _role(message) == "assistant" and _intent(message) in {"summarize", "digest"}:
            content = _content(message)

            if content:
                return content

    return ""


def _fallback_simplification(topic: str) -> str:
    if not topic.strip():
        return (
            "I do not have enough previous content to simplify yet. "
            "Please fetch news first or ask about a specific topic."
        )

    return (
        "Here is a beginner-friendly explanation:\n\n"
        "1. What it means:\n"
        f"{topic[:500]}\n\n"
        "2. Why it matters:\n"
        "This matters because it may affect people, businesses, markets, governments, or public life.\n\n"
        "3. Simple takeaway:\n"
        "The main point is that this news is showing a change, risk, decision, or trend that people should watch."
    )


async def _simplify(payload: dict, config: Optional[RunnableConfig] = None) -> dict:
    user_message = payload.get("message") or ""

    topic = _latest_context(payload)

    if not topic:
        topic = user_message

    prompt = get_simplify_prompt()

    variables = {
        "input": topic,
        "message": user_message,
        "history": payload.get("history", []),
        "topic": topic,
    }

    try:
        reply, provider = await ainvoke_text_with_fallback(
            prompt,
            variables,
            config=config,
            temperature=0.25,
            stage="simplify_topic",
        )

        if len(reply.strip()) < 20:
            raise ValueError("Simplification response was too short")

        log_event(
            "simplification_success",
            provider=provider,
            topic_preview=short_text(topic),
            reply_preview=short_text(reply),
        )

    except Exception as exc:
        reply = _fallback_simplification(topic)

        log_event(
            "simplification_fallback_used",
            error=str(exc),
            reply_preview=short_text(reply),
        )

    return {
        "intent": "simplify",
        "reply": reply,
        "articles": None,
        "trending": None,
    }


def build_simplify_chain() -> Runnable:
    log_event(
        "lcel_chain_wrapped",
        chain="simplify_chain",
        lcel="RunnableLambda(_simplify)",
        internal_lcel="simplify: ChatPromptTemplate | LLM (Gemini, Groq fallback) | astream",
    )

    return RunnableLambda(_simplify)


async def stream_simplify(
    payload: dict,
    config: Optional[RunnableConfig] = None,
) -> AsyncGenerator[dict, None]:
    """SSE variant of `_simplify`; see `stream_chitchat` for the event protocol."""
    user_message = payload.get("message") or ""

    topic = _latest_context(payload)

    if not topic:
        topic = user_message

    prompt = get_simplify_prompt()

    variables = {
        "input": topic,
        "message": user_message,
        "history": payload.get("history", []),
        "topic": topic,
    }

    reply = ""
    provider = None
    sent_any = False

    async for event in astream_text_with_fallback(
        prompt,
        variables,
        config=config,
        temperature=0.25,
        stage="simplify_topic",
        min_length=20,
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
        reply = _fallback_simplification(topic)

        yield {"type": "replace" if sent_any else "chunk", "text": reply}

        log_event(
            "simplification_fallback_used",
            reply_preview=short_text(reply),
        )
    else:
        log_event(
            "simplification_success",
            provider=provider,
            topic_preview=short_text(topic),
            reply_preview=short_text(reply),
        )

    yield {
        "type": "done",
        "intent": "simplify",
        "reply": reply,
        "articles": None,
        "trending": None,
    }