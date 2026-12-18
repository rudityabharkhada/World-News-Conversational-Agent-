from __future__ import annotations

import re
from typing import Optional

from langchain_core.runnables import RunnableConfig, RunnableLambda

from app.schemas.agent_schema import IntentCategory, IntentResult
from app.services.llm_service import ainvoke_structured_with_fallback
from app.services.observability_logger import log_event, short_text
from app.services.prompts_service import get_intent_prompt


def _looks_like_url(text: str) -> bool:
    return bool(re.search(r"https?://\S+", text or "", flags=re.IGNORECASE))


def _is_terminal_command(text: str) -> bool:
    lowered = (text or "").strip().lower()
    return lowered.startswith(("uv run", "uvicorn", "python ", "pip ", "npm ", "cd ", "git "))


def _role(message) -> str:
    if isinstance(message, dict):
        return message.get("role") or ""
    message_type = getattr(message, "type", "")
    if message_type == "human":
        return "user"
    if message_type in {"ai", "assistant"}:
        return "assistant"
    return ""


def _content(message) -> str:
    if isinstance(message, dict):
        return message.get("content") or ""
    return getattr(message, "content", "") or ""


def _intent(message) -> str:
    if isinstance(message, dict):
        return message.get("intent") or ""
    return getattr(message, "intent", "") or ""


def _history_has_recent_news(payload: dict) -> bool:
    for msg in reversed(payload.get("context_messages") or []):
        if _role(msg) == "assistant" and _intent(msg) == "fetch_news":
            return True
    for msg in reversed(payload.get("history") or []):
        if _role(msg) == "assistant" and any(x in _content(msg).lower() for x in ["here are the top", "here are the latest", "source:", "published:"]):
            return True
    return False


def _last_assistant_offered_fetch(payload: dict) -> bool:
    for msg in reversed(payload.get("context_messages") or []):
        if _role(msg) != "assistant":
            continue
        text = _content(msg).lower()
        return any(phrase in text for phrase in ["would you like", "i can try to fetch", "fetch the latest", "latest updates", "latest news"])
    return False


def _is_link_clarification(text: str) -> bool:
    lowered = (text or "").lower()
    return (
        not _looks_like_url(text)
        and "link" in lowered
        and any(word in lowered for word in ["shall", "should", "can i", "do you want", "able to", "if i give"])
    )


def _is_correction_request(text: str) -> bool:
    lowered = (text or "").lower()
    return any(phrase in lowered for phrase in [
        "not what i", "not what i had given", "not what i asked", "wrong result", "wrong results",
        "irrelevant", "unrelated", "this is not", "no no", "again properly", "not related",
    ])


def _has_fetch_terms(text: str) -> bool:
    lowered = (text or "").lower()
    fetch_keywords = [
        "news", "headline", "headlines", "latest", "top", "trending", "update", "updates",
        "world news", "global news", "country news", "business", "crime", "domestic",
        "education", "entertainment", "environment", "food", "health", "lifestyle",
        "politics", "science", "sports", "technology", "tourism", "rain", "rainfall",
        "weather", "monsoon", "imd", "flood", "storm", "cricket", "t20", "t20i", "odi",
        "match", "tournament", "score", "fixture", "squad", "conflict", "war",
        "election", "market", "stock", "shares", "company", "virat", "kohli", "suryavanshi",
        "palkhi", "wari", "pandharpur",
    ]
    return any(keyword in lowered for keyword in fetch_keywords)


def _deterministic_intent(payload: dict) -> IntentResult:
    """Context-aware rules that protect the app from wrong LLM classifications."""
    text = (payload.get("message") or "").strip()
    lowered = text.lower()

    if not lowered:
        return IntentResult(category=IntentCategory.chitchat)

    if _is_terminal_command(lowered):
        return IntentResult(category=IntentCategory.chitchat)

    if _is_link_clarification(text):
        return IntentResult(category=IntentCategory.chitchat)

    has_recent_news = _history_has_recent_news(payload)

    if _is_correction_request(text) and has_recent_news:
        return IntentResult(category=IntentCategory.fetch_news)

    if _looks_like_url(text) and any(word in lowered for word in ["summary", "summarize", "summarise", "explain", "bullet", "detailed"]):
        return IntentResult(category=IntentCategory.summarize, article_or_topic_text=text)

    # Short follow-ups after the agent has displayed or offered news.
    if lowered in {"yes", "yes please", "ok", "okay", "sure", "do it"} and _last_assistant_offered_fetch(payload):
        return IntentResult(category=IntentCategory.fetch_news)

    # Requests for more articles must fetch again, not summarize the previous list.
    if has_recent_news and any(phrase in lowered for phrase in [
        "more news", "more articles", "more article", "more headlines",
        "more updates", "fetch more", "give me more", "articles related",
        "news articles related", "related to this", "related to same",
        "based on this", "based on the match", "more news articles",
    ]):
        return IntentResult(category=IntentCategory.fetch_news)

    # Article-number or style-only follow-ups after fetched news are summaries.
    if has_recent_news and re.fullmatch(r"(article|headline|news|number|no\.?|#)?\s*\d+", lowered):
        return IntentResult(category=IntentCategory.summarize, article_or_topic_text=text)

    if has_recent_news and any(phrase in lowered for phrase in [
        "summarize", "summarise", "summary", "detailed", "detail", "bullet", "points",
        "highlight", "insight", "takeaway", "above", "this news", "previous news",
        "article", "headline", "number", "second", "third", "first", "explain more",
        "100 words", "word summary",
    ]):
        # If user explicitly asks to fetch or requests more articles, fetch first.
        if any(fetch_phrase in lowered for fetch_phrase in ["fetch", "news articles", "latest headlines", "latest news", "new articles", "more articles", "more news"]):
            return IntentResult(category=IntentCategory.fetch_news)
        if any(word in lowered for word in ["simple", "simplify", "easy", "beginner", "explain"]):
            return IntentResult(category=IntentCategory.simplify, article_or_topic_text=text)
        return IntentResult(category=IntentCategory.summarize, article_or_topic_text=text)

    digest_keywords = ["digest", "daily digest", "personalized digest", "roundup", "briefing", "news briefing", "today's update", "todays update"]
    if any(keyword in lowered for keyword in digest_keywords):
        return IntentResult(category=IntentCategory.digest)

    summarize_keywords = ["summarize", "summarise", "summary", "bullet", "bullet points", "highlights", "insights", "key points", "takeaways", "tl;dr", "tldr"]
    if any(keyword in lowered for keyword in summarize_keywords):
        # User wants fresh results + summary; route to fetch_news so stale context is not used.
        if _has_fetch_terms(lowered) or any(fetch_word in lowered for fetch_word in ["fetch", "news articles", "latest", "new articles", "more articles"]):
            return IntentResult(category=IntentCategory.fetch_news)
        return IntentResult(category=IntentCategory.summarize, article_or_topic_text=text)

    simplify_keywords = ["simplify", "explain", "simple words", "beginner", "meaning", "what does this mean", "make it easy", "easy language", "why it matters", "effect on", "impact on"]
    if any(keyword in lowered for keyword in simplify_keywords):
        # If the user asks for latest/news updates, fetch; otherwise explain conceptually.
        if any(word in lowered for word in ["latest", "news", "headline", "updates", "articles"]):
            return IntentResult(category=IntentCategory.fetch_news)
        return IntentResult(category=IntentCategory.simplify, article_or_topic_text=text)

    if _has_fetch_terms(lowered):
        return IntentResult(category=IntentCategory.fetch_news)

    greetings = {"hi", "hii", "hello", "hey", "good morning", "good afternoon", "good evening", "thanks", "thank you", "its good", "it's good", "how are you"}
    if lowered.replace("!", "").strip() in greetings:
        return IntentResult(category=IntentCategory.chitchat)

    return IntentResult(category=IntentCategory.chitchat)


def _prompt_variables(payload: dict) -> dict:
    preferences = payload.get("preferences") or {}
    message = payload.get("message") or ""
    return {
        **payload,
        "input": message,
        "message": message,
        "history": payload.get("history", []),
        "preferences": preferences,
        "topics": ", ".join(preferences.get("topics") or []),
        "summary_style": preferences.get("summary_style") or "Simple",
        "country": preferences.get("country") or "",
        "country_code": preferences.get("country_code") or "",
        "limit": preferences.get("limit") or 5,
    }


async def _invoke_intent_llm(payload: dict, config: Optional[RunnableConfig] = None) -> IntentResult:
    deterministic = _deterministic_intent(payload)

    # Strong deterministic classifications are returned immediately. This avoids
    # the LLM turning user corrections, "more articles", or sports queries into chitchat/summarize.
    if deterministic.category != IntentCategory.chitchat:
        log_event(
            "intent_deterministic_override_used",
            intent=deterministic.category.value,
            message=short_text(payload.get("message")),
        )
        return deterministic

    try:
        prompt = get_intent_prompt()
        parsed, provider = await ainvoke_structured_with_fallback(
            prompt,
            IntentResult,
            _prompt_variables(payload),
            config=config,
            temperature=0.0,
            stage="intent_classifier",
        )

        log_event(
            "lcel_step_completed",
            step="intent_chain",
            provider=provider,
            output_type=type(parsed).__name__,
            category=getattr(parsed.category, "value", str(parsed.category)),
        )
        return parsed

    except Exception as exc:
        log_event(
            "intent_classifier_fallback_used",
            error=str(exc),
            fallback_intent=deterministic.category.value,
            message=short_text(payload.get("message")),
        )
        return deterministic


def build_intent_chain():
    log_event(
        "lcel_chain_wrapped",
        chain="intent_chain",
        lcel="deterministic context router + optional Langfuse/LLM fallback",
    )
    return RunnableLambda(_invoke_intent_llm)


async def classify_intent(payload: dict, config: Optional[RunnableConfig] = None) -> IntentResult:
    return await _invoke_intent_llm(payload, config=config)
