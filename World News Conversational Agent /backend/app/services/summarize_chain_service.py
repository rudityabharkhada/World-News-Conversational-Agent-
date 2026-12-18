from __future__ import annotations

import asyncio
import re
from typing import Any, AsyncGenerator, Optional

from langchain_core.runnables import Runnable, RunnableConfig, RunnableLambda

from app.services.article_extraction_service import extract_url, fetch_article_text
from app.services.llm_service import ainvoke_text_with_fallback, astream_text_with_fallback
from app.services.observability_logger import log_event, short_text
from app.services.prompts_service import get_summarize_prompt


ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}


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


def _normalize_url(url: str) -> str:
    return (url or "").strip().rstrip("/").lower()


def _article_number(user_message: str) -> int | None:
    text = (user_message or "").lower()
    for word, number in ORDINALS.items():
        if re.search(rf"\b{word}\b", text):
            return number
    for pattern in [r"article\s*(?:number|no\.?|#)?\s*(\d+)", r"headline\s*(?:number|no\.?|#)?\s*(\d+)", r"news\s*(?:number|no\.?|#)?\s*(\d+)", r"number\s*(\d+)", r"#\s*(\d+)"]:
        match = re.search(pattern, text)
        if match:
            return int(match.group(1))
    if re.fullmatch(r"\d+", text.strip()):
        return int(text.strip())
    return None


def _article_to_text(article: dict, index: int) -> str:
    title = article.get("title") or "Untitled"
    source = article.get("source_name") or article.get("source") or "Unknown source"
    published = article.get("pubDate") or article.get("published_date") or "Not available"
    description = article.get("description") or "No description available"
    link = article.get("link") or article.get("url") or "Not available"
    return (
        f"{index}. Title: {title}\n"
        f"Source: {source}\n"
        f"Published: {published}\n"
        f"Description: {description}\n"
        f"URL: {link}"
    )


def _articles_to_text(articles: list[dict], user_message: str) -> str:
    if not articles:
        return ""
    requested_number = _article_number(user_message)
    if requested_number:
        index = requested_number - 1
        if 0 <= index < len(articles):
            return _article_to_text(articles[index], requested_number)
    return "\n\n".join(_article_to_text(article, index) for index, article in enumerate(articles[:10], start=1))


def _find_article_by_url(context_messages: list[dict], url: str) -> str:
    target = _normalize_url(url)
    if not target:
        return ""
    for message in reversed(context_messages or []):
        if _role(message) != "assistant":
            continue
        for index, article in enumerate((_metadata(message).get("articles") or []), start=1):
            article_url = article.get("link") or article.get("url") or ""
            if _normalize_url(article_url) == target:
                return _article_to_text(article, index)
    return ""


def _latest_fetch_articles_text(payload: dict, user_message: str) -> str:
    for message in reversed(payload.get("context_messages") or []):
        if _role(message) != "assistant":
            continue
        if _intent(message) == "fetch_news":
            articles = _metadata(message).get("articles") or []
            if articles:
                return _articles_to_text(articles, user_message)
            content = _content(message)
            if content:
                return content
    return ""


def _is_style_only_followup(user_message: str) -> bool:
    text = (user_message or "").lower()
    return bool(
        re.search(r"\b(detailed|detail|simple|short|bullet|points|summary|summarize|summarise|words?)\b", text)
        and not re.search(r"\b(article|headline|news|above|all|latest|top|fetch|new)\b", text)
    )


def _latest_summary_context(payload: dict) -> str:
    for message in reversed(payload.get("context_messages") or []):
        if _role(message) == "assistant" and _intent(message) == "summarize":
            content = _content(message)
            if content:
                return content
    return ""


def _latest_useful_context(payload: dict) -> str:
    user_message = payload.get("message") or ""

    # If the user asks for a style/length change after a specific article summary,
    # reuse the last summary instead of jumping back to the whole fetched list.
    if _is_style_only_followup(user_message):
        prior_summary = _latest_summary_context(payload)
        if prior_summary:
            return prior_summary

    articles_text = _latest_fetch_articles_text(payload, user_message)
    if articles_text:
        return articles_text

    prior_summary = _latest_summary_context(payload)
    if prior_summary:
        return prior_summary

    for message in reversed(payload.get("context_messages") or []):
        if _role(message) != "assistant":
            continue
        if _intent(message) in {"digest", "simplify"}:
            content = _content(message)
            if content:
                return content
    return ""


def _summary_style(user_message: str, preference_style: str | None) -> str:
    text = (user_message or "").lower()
    if any(word in text for word in ["bullet", "points", "highlights", "insights", "takeaways"]):
        return "Bullet-Point"
    if any(word in text for word in ["detailed", "detail", "deep", "full", "explain fully"]):
        return "Detailed"
    if any(word in text for word in ["simple", "short", "beginner", "quick"]):
        return "Simple"
    return preference_style or "Simple"


async def _prepare_content(payload: dict, config: Optional[RunnableConfig] = None) -> dict:
    user_message = payload.get("message") or ""
    url = extract_url(user_message)
    content = ""
    source = ""

    if url:
        fetched = await asyncio.to_thread(fetch_article_text, url)
        if fetched and len(fetched.strip()) > 180:
            content = fetched
            source = "url_extracted_article"
        else:
            matched_article = _find_article_by_url(payload.get("context_messages") or [], url)
            if matched_article:
                content = (
                    "Full article extraction was blocked or incomplete. "
                    "Summarize using this saved article metadata:\n\n" + matched_article
                )
                source = "saved_article_metadata"
            else:
                content = (
                    "Full article extraction was blocked or incomplete. "
                    "Only limited URL context is available, so summarize cautiously.\n\n"
                    f"URL: {url}\nUser request: {user_message}"
                )
                source = "url_only"
    else:
        content = _latest_useful_context(payload)
        if not content:
            content = user_message
        source = "previous_context" if content != user_message else "user_message"

    log_event("summarize_prepare_content", source=source, content_preview=short_text(content))
    return {
        **payload,
        "content": content,
        "summary_style": _summary_style(user_message, (payload.get("preferences") or {}).get("summary_style")),
    }


def _fallback_summary(content: str, style: str) -> str:
    content = (content or "").strip()
    if not content:
        return "I do not have enough news or article content to summarize yet. Please fetch news first or paste a news article."

    metadata_note = ""
    if "Full article extraction was blocked" in content or "Title:" in content:
        metadata_note = "This summary is based on the available title/description because the full article could not be extracted.\n\n"

    # Extract article blocks if present.
    blocks = re.split(r"\n\s*(?=\d+\.\s*Title:)", content)
    blocks = [b.strip() for b in blocks if b.strip()]

    if style == "Bullet-Point":
        lines = [metadata_note + "Here are the key bullet-point insights:"]
        if blocks and any("Title:" in b for b in blocks):
            for block in blocks[:8]:
                title = re.search(r"Title:\s*(.*)", block)
                desc = re.search(r"Description:\s*(.*)", block)
                source = re.search(r"Source:\s*(.*)", block)
                point = title.group(1).strip() if title else block.splitlines()[0][:160]
                if desc and desc.group(1).strip() and desc.group(1).strip().lower() != "no description available":
                    point += f" — {desc.group(1).strip()[:180]}"
                if source:
                    point += f" ({source.group(1).strip()})"
                lines.append(f"- {point}")
        else:
            for sentence in re.split(r"(?<=[.!?])\s+", content)[:8]:
                if sentence.strip():
                    lines.append(f"- {sentence.strip()[:260]}")
        return "\n".join(lines)

    def article_fields(block: str) -> dict:
        def grab(label: str) -> str:
            m = re.search(rf"{label}:\s*(.*)", block, re.I)
            return m.group(1).strip() if m else ""
        return {
            "title": grab("Title"),
            "source": grab("Source"),
            "published": grab("Published"),
            "description": grab("Description"),
            "url": grab("URL"),
        }

    metadata_blocks = [b for b in blocks if "Title:" in b or re.search(r"^\d+\.", b)]

    if style == "Detailed":
        lines = [metadata_note + "Here is a detailed summary based on the available news:"]
        if metadata_blocks:
            for block in metadata_blocks[:5]:
                fields = article_fields(block)
                title = fields["title"] or block.splitlines()[0].strip()
                source = fields["source"] or "the listed source"
                published = fields["published"]
                desc = fields["description"] or "No detailed description was available."
                pub_text = f" Published on {published}." if published else ""
                lines.append(
                    f"\n**{title}**\n"
                    f"This article from {source} reports that {desc}{pub_text} "
                    "Because only limited article metadata is available, this summary is restricted to the title and description and does not add outside details."
                )
            return "\n".join(lines)
        return metadata_note + "Here is a detailed summary based on the available news:\n\n" + content[:2200]

    if metadata_blocks:
        fields = article_fields(metadata_blocks[0])
        title = fields["title"] or metadata_blocks[0].splitlines()[0].strip()
        desc = fields["description"] or "No detailed description was available."
        source = fields["source"] or "the listed source"
        return metadata_note + f"Here is a simple summary: {title}. {desc} Source: {source}."

    return metadata_note + "Here is a simple summary based on the available news:\n\n" + content[:1100]


def _bad_llm_reply(reply: str, user_message: str, content: str) -> bool:
    text = (reply or "").strip().lower()
    if len(text) < 20:
        return True
    if text == (user_message or "").strip().lower():
        return True
    bad_phrases = [
        "which article would you like", "please provide the number", "cannot summarize",
        "could not be extracted fully. therefore", "i don't have enough information",
        "i cannot access", "i can't access",
    ]
    if content and any(p in text for p in bad_phrases):
        return True
    return False


async def _summarize(payload: dict, config: Optional[RunnableConfig] = None) -> dict:
    content = payload.get("content") or ""
    style = payload.get("summary_style") or "Simple"
    user_message = payload.get("message", "")
    prompt = get_summarize_prompt()
    variables = {
        "input": user_message,
        "message": user_message,
        "history": payload.get("history", []),
        "summary_style": style,
        "style": style,
        "article_text": content,
        "content": content,
    }
    try:
        reply, provider = await ainvoke_text_with_fallback(prompt, variables, config=config, temperature=0.22, stage="summarize_article")
        if _bad_llm_reply(reply, user_message, content):
            raise ValueError("LLM summary was incomplete/refusal/clarification despite content")
        log_event("summarization_success", provider=provider, style=style, content_chars=len(content), reply_preview=short_text(reply))
    except Exception as exc:
        reply = _fallback_summary(content, style)
        log_event("summarization_fallback_used", error=str(exc), style=style, reply_preview=short_text(reply))
    return {"intent": "summarize", "reply": reply, "articles": None, "trending": None}


def build_summarize_chain() -> Runnable:
    log_event("lcel_chain_wrapped", chain="summarize_chain", lcel="RunnableLambda(_prepare_content) | RunnableLambda(_summarize)")
    return RunnableLambda(_prepare_content) | RunnableLambda(_summarize)


async def stream_summarize(payload: dict, config: Optional[RunnableConfig] = None) -> AsyncGenerator[dict, None]:
    prepared = await _prepare_content(payload, config=config)
    content = prepared.get("content") or ""
    style = prepared.get("summary_style") or "Simple"
    user_message = prepared.get("message", "")
    prompt = get_summarize_prompt()
    variables = {
        "input": user_message,
        "message": user_message,
        "history": payload.get("history", []),
        "summary_style": style,
        "style": style,
        "article_text": content,
        "content": content,
    }
    reply = ""
    provider = None
    sent_any = False

    async for event in astream_text_with_fallback(prompt, variables, config=config, temperature=0.22, stage="summarize_article", min_length=40):
        if event["type"] == "chunk":
            sent_any = True
            yield event
        elif event["type"] == "replace":
            sent_any = False
            yield event
        else:
            reply = event["text"]
            provider = event["provider"]

    if provider is None or _bad_llm_reply(reply, user_message, content):
        reply = _fallback_summary(content, style)
        yield {"type": "replace" if sent_any else "chunk", "text": reply}
        log_event("summarization_fallback_used", error="stream reply invalid/unavailable", style=style, reply_preview=short_text(reply))
    else:
        log_event("summarization_success", provider=provider, style=style, content_chars=len(content), reply_preview=short_text(reply))

    yield {"type": "done", "intent": "summarize", "reply": reply, "articles": None, "trending": None}
