from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.settings import (
    COUNTRY_CODES,
    COUNTRY_CODE_TO_NAME,
    DEFAULT_ARTICLES_LIMIT,
    TOPIC_TO_CATEGORY,
)
from app.database import get_db
from app.schemas.conversation_schema import (
    ConversationChatRequest,
    ConversationChatResponse,
    ConversationCreateRequest,
    ConversationDetail,
    ConversationListResponse,
    ConversationPreferencesResponse,
    ConversationPreferencesUpdateRequest,
    ConversationSummary,
    GlobeClickRequest,
    GlobeClickResponse,
    MessageResponse,
)
from app.services import memory_service, news_service, persistence_service
from app.services.auth_service import CurrentUser, require_role
from app.services.langfuse_service import get_trace_config
from app.services.news_tools_service import _clamp_limit
from app.services.observability_logger import (
    count_articles_from_result,
    log_event,
    short_text,
)
from app.services.orchestrator_service import run_pipeline, set_history_from_dicts, stream_pipeline
from app.services.fetch_news_chain_service import _article_to_dict, _rerank_and_filter
from app.utils.helpers import sse_event
from app.utils.logger import logger


router = APIRouter(prefix="/conversations", tags=["Persistent Conversations"])

_chat_user = require_role("User")


def _validate_country_code(code: str | None) -> None:
    """
    Validate country code selected from globe/frontend.

    Empty string is allowed for World / Global news.
    """
    if code is not None and code not in COUNTRY_CODES:
        raise HTTPException(status_code=400, detail=f"Unsupported country code: {code}")


def _validate_preferences(updates: dict) -> None:
    """
    Validate preference updates before saving them in PostgreSQL.
    """
    from app.core.settings import LIMIT_CHOICES, SUMMARY_STYLE_CHOICES, TOPIC_CHOICES

    if "topics" in updates and updates["topics"] is not None:
        invalid = [topic for topic in updates["topics"] if topic not in TOPIC_CHOICES]

        if invalid:
            raise HTTPException(status_code=400, detail=f"Invalid topic(s): {invalid}")

    if "summary_style" in updates and updates["summary_style"] is not None:
        if updates["summary_style"] not in SUMMARY_STYLE_CHOICES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid summary style: {updates['summary_style']}",
            )

    if "country_code" in updates:
        _validate_country_code(updates.get("country_code"))

    if "limit" in updates and updates["limit"] is not None:
        if int(updates["limit"]) not in LIMIT_CHOICES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid article count: {updates['limit']}",
            )


def _message_response(message) -> MessageResponse:
    return MessageResponse(**persistence_service.serialize_message(message))


def _conversation_summary(conversation) -> ConversationSummary:
    return ConversationSummary(
        **persistence_service.serialize_conversation_summary(conversation)
    )


def _conversation_detail(conversation) -> ConversationDetail:
    return ConversationDetail(
        **persistence_service.serialize_conversation_detail(conversation)
    )


def _sync_runtime_from_db(db: Session, conversation, user: CurrentUser) -> dict:
    """
    PostgreSQL is permanent memory.
    Runtime LangChain memory is rebuilt from PostgreSQL whenever an old chat is opened.
    """
    preferences = persistence_service.runtime_preferences(
        persistence_service.serialize_preferences(conversation.preferences)
    )

    ready = persistence_service.preferences_ready(preferences)

    memory_service.restore_session(
        session_id=conversation.conversation_id,
        user_sub=user.sub,
        username=user.username,
        role=user.role,
        preferences=preferences,
        ready=ready,
    )

    history = persistence_service.get_messages_for_history(
        db,
        conversation.conversation_id,
    )

    set_history_from_dicts(conversation.conversation_id, history)

    log_event(
        "runtime_history_loaded_from_postgres",
        session_id=conversation.conversation_id,
        message_count=len(history),
    )

    return preferences


def _get_article_field(article, field_name: str, default=None):
    """
    News articles are usually Pydantic objects, but this also supports dictionaries.
    """
    if isinstance(article, dict):
        return article.get(field_name, default)

    return getattr(article, field_name, default)


def _extract_articles(result: dict) -> list:
    if not isinstance(result, dict):
        return []

    articles = result.get("results", []) or []

    if not isinstance(articles, list):
        return []

    return articles


def _jsonable_articles(articles: list) -> list[dict]:
    """Convert article objects/Pydantic models/dicts into clean plain dictionaries."""
    return [_article_to_dict(article) for article in (articles or [])]


def _preferred_category_from_preferences(preferences: dict) -> str | None:
    """Return the first selected topic as a NewsData category for preference-based fetching."""
    topics = preferences.get("topics") or []

    if not topics:
        return None

    first_topic = str(topics[0]).strip()
    category = TOPIC_TO_CATEGORY.get(first_topic)

    if category in {"world"}:
        return None

    return category


def _category_label(category: str | None) -> str:
    if not category:
        return ""
    return category.replace("_", " ").strip()


def _format_country_news_reply(country: str, articles: list, limit: int, category: str | None = None) -> str:
    """Create a structured assistant reply for globe-click/preference country news."""
    category_text = _category_label(category)
    topic_part = f" {category_text}" if category_text else ""

    if not articles:
        target = f"{country}{topic_part}".strip()
        return (
            f"I could not find clearly relevant fresh headlines for {target} right now.\n\n"
            "I avoided showing unrelated results. Try another topic/domain, another country, or fewer filters."
        )

    shown_count = len(articles[:limit])

    if shown_count < limit:
        lines = [
            f"I found {shown_count} relevant {topic_part.strip() + ' ' if category_text else ''}headline"
            f"{'s' if shown_count != 1 else ''} from {country}. "
            f"You selected {limit}, but I am showing only the {shown_count} relevant result"
            f"{'s' if shown_count != 1 else ''} instead of filling with unrelated news."
        ]
    else:
        lines = [f"Here are the latest {shown_count}{topic_part} headlines from {country}:"]

    for index, article in enumerate(articles[:limit], start=1):
        title = _get_article_field(article, "title", "Untitled headline")
        source = _get_article_field(article, "source_name", "Unknown source")
        pub_date = _get_article_field(article, "pubDate") or "Not available"
        description = _get_article_field(article, "description") or "No description available."
        link = _get_article_field(article, "link") or "Not available"

        lines.append(
            f"{index}. {title}\n"
            f"Source: {source}\n"
            f"Published: {pub_date}\n"
            f"Description: {description[:420]}\n"
            f"URL: {link}"
        )

    return "\n\n".join(lines)


def _fetch_articles_for_globe_click(
    country_code: str | None,
    country_name: str | None,
    category: str | None,
    limit: int,
):
    """
    Preference-aware country fetch for globe/fetch button compatibility.

    This now respects selected country + selected topic/domain + selected article count.
    It never pads the response with unrelated articles just to reach the requested count.
    """
    attempts = []
    # Fetch the maximum allowed candidate count, then trim after filtering.
    fetch_limit = max(limit, 10)

    category_text = _category_label(category)
    query = None

    if country_name and country_code and category_text:
        query = f"{country_name} {category_text} latest news"
    elif country_name and country_code:
        query = f"{country_name} latest news"
    elif category_text:
        query = f"{category_text} latest news"

    if country_code and category and query:
        attempts.append((
            "country_category_query",
            lambda: news_service.filter_news(query=query, country=country_code, category=category, language="en", limit=fetch_limit),
            query,
            True,
        ))

    if country_code and query:
        attempts.append((
            "country_query",
            lambda: news_service.filter_news(query=query, country=country_code, language="en", limit=fetch_limit),
            query,
            bool(category),
        ))

    if country_code and category:
        attempts.append((
            "country_category",
            lambda: news_service.get_news_by_country_category(country_code, category, language="en", limit=fetch_limit),
            query,
            True,
        ))

    if category and not country_code:
        attempts.append((
            "category_only",
            lambda: news_service.get_news_by_category(category, language="en", limit=fetch_limit),
            query,
            True,
        ))

    if country_code and not category:
        attempts.append((
            "country_only",
            lambda: news_service.get_news_by_country(country_code, language="en", limit=fetch_limit),
            None,
            False,
        ))

    if not country_code and not category:
        attempts.append((
            "latest_world",
            lambda: news_service.get_latest_news(language="en", limit=fetch_limit),
            None,
            False,
        ))

    last_result = {"status": "success", "totalResults": 0, "results": []}
    collected: list[dict] = []

    for attempt_name, fetcher, attempt_query, strict in attempts:
        try:
            result = fetcher()
            articles = _extract_articles(result)
            json_articles = _jsonable_articles(articles)
            last_result = result
            collected.extend(json_articles)

            if strict and json_articles:
                json_articles = _rerank_and_filter(
                    json_articles,
                    attempt_query,
                    category,
                    country_code,
                    limit,
                    strict=True,
                )

            log_event(
                "globe_click_fetch_attempt_v4_preferences",
                attempt=attempt_name,
                country_code=country_code,
                country=country_name,
                category=category,
                limit=limit,
                article_count=len(json_articles),
            )

            if len(json_articles) >= limit:
                return result, json_articles[:limit], attempt_name

        except Exception as exc:
            log_event(
                "globe_click_fetch_attempt_failed",
                attempt=attempt_name,
                country_code=country_code,
                category=category,
                limit=limit,
                error=str(exc),
            )

    if collected and category:
        combined = _rerank_and_filter(collected, query, category, country_code, limit, strict=True)
        if combined:
            return last_result, combined[:limit], "combined_relevance_filtered"

    if collected and not category:
        return last_result, collected[:limit], "combined_unfiltered_country_latest"

    return last_result, [], "no_articles"


@router.post(
    "",
    response_model=ConversationDetail,
    summary="Create a persistent conversation",
)
def create_conversation(
    body: ConversationCreateRequest | None = None,
    user: CurrentUser = Depends(_chat_user),
    db: Session = Depends(get_db),
):
    conversation = persistence_service.create_conversation(
        db,
        user.sub,
        user.username,
        user.email,
        user.role,
    )

    if body and body.title:
        conversation.title = body.title
        db.commit()
        db.refresh(conversation)

    memory_service.restore_session(
        conversation.conversation_id,
        user.sub,
        user.username,
        user.role,
        preferences={},
        ready=False,
    )

    log_event(
        "persistent_conversation_created",
        conversation_id=conversation.conversation_id,
        user_sub=user.sub,
        title=conversation.title,
    )

    return _conversation_detail(conversation)


@router.get(
    "",
    response_model=ConversationListResponse,
    summary="List previous conversations",
)
def list_conversations(
    user: CurrentUser = Depends(_chat_user),
    db: Session = Depends(get_db),
):
    persistence_service.ensure_user(
        db,
        user.sub,
        user.username,
        user.email,
        user.role,
    )

    db.commit()

    conversations = persistence_service.list_conversations(db, user.sub)

    return ConversationListResponse(
        conversations=[_conversation_summary(item) for item in conversations]
    )


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetail,
    summary="Open one old conversation",
)
def get_conversation(
    conversation_id: str,
    user: CurrentUser = Depends(_chat_user),
    db: Session = Depends(get_db),
):
    conversation = persistence_service.get_conversation_or_404(
        db,
        conversation_id,
        user.sub,
    )

    _sync_runtime_from_db(db, conversation, user)

    return _conversation_detail(conversation)


@router.patch(
    "/{conversation_id}/preferences",
    response_model=ConversationPreferencesResponse,
    summary="Update conversation preferences",
)
def update_conversation_preferences(
    conversation_id: str,
    body: ConversationPreferencesUpdateRequest,
    user: CurrentUser = Depends(_chat_user),
    db: Session = Depends(get_db),
):
    conversation = persistence_service.get_conversation_or_404(
        db,
        conversation_id,
        user.sub,
    )

    updates = body.model_dump(exclude_unset=True)

    if updates.get("country_code") is not None and not updates.get("country"):
        updates["country"] = COUNTRY_CODE_TO_NAME.get(
            updates["country_code"],
            updates["country_code"],
        )

    _validate_preferences(updates)

    preferences = persistence_service.update_preferences(
        db,
        conversation,
        updates,
    )

    prefs_dict = persistence_service.serialize_preferences(preferences)
    ready = persistence_service.preferences_ready(prefs_dict)

    memory_service.restore_session(
        conversation_id,
        user.sub,
        user.username,
        user.role,
        prefs_dict,
        ready=ready,
    )

    log_event(
        "persistent_preferences_updated",
        conversation_id=conversation_id,
        preferences=prefs_dict,
        ready=ready,
    )

    return ConversationPreferencesResponse(
        conversation_id=conversation_id,
        preferences=prefs_dict,
        ready=ready,
    )


@router.post(
    "/{conversation_id}/chat",
    response_model=ConversationChatResponse,
    summary="Continue an old/new conversation",
)
async def chat_in_conversation(
    conversation_id: str,
    body: ConversationChatRequest,
    user: CurrentUser = Depends(_chat_user),
    db: Session = Depends(get_db),
):
    conversation = persistence_service.get_conversation_or_404(
        db,
        conversation_id,
        user.sub,
    )

    preferences = _sync_runtime_from_db(db, conversation, user)

    user_message = persistence_service.add_message(
        db,
        conversation_id,
        "user",
        body.message,
    )

    log_event(
        "persistent_user_message_received",
        conversation_id=conversation_id,
        user_sub=user.sub,
        message=short_text(body.message),
    )

    # Exclude the just-saved user message because RunnableWithMessageHistory
    # adds the current user message itself.
    runtime_history = persistence_service.get_messages_for_history(
        db,
        conversation_id,
    )[:-1]

    # Rich PostgreSQL memory with role/content/intent/metadata.
    # Used for follow-up questions like "summarize above".
    context_messages = persistence_service.get_messages_for_context(
        db,
        conversation_id,
    )[:-1]

    set_history_from_dicts(conversation_id, runtime_history)

    config = get_trace_config(
        session_id=conversation_id,
        user_id=user.sub,
        run_name="persistent_news_agent_chat",
        tags=["chat", "postgres-memory"],
    )

    try:
        result = await run_pipeline(
            conversation_id,
            body.message,
            preferences,
            config,
            context_messages=context_messages,
        )

    except Exception as exc:
        logger.error(
            f"Persistent agent pipeline failed for conversation {conversation_id}: {exc}"
        )

        log_event(
            "persistent_agent_pipeline_failed",
            conversation_id=conversation_id,
            error=str(exc),
        )

        reply = (
            "Sorry, something went wrong while processing that request. "
            "Please check the backend logs and try again."
        )

        assistant_message = persistence_service.add_message(
            db,
            conversation_id,
            "assistant",
            reply,
            intent="error",
            metadata={
                "article_count": 0,
                "articles": [],
                "trending": [],
                "error": str(exc),
            },
        )

        return ConversationChatResponse(
            conversation_id=conversation_id,
            intent="error",
            reply=reply,
            articles=[],
            trending=[],
            messages=[
                _message_response(user_message),
                _message_response(assistant_message),
            ],
        )

    intent = str(result.get("intent", "unknown"))
    reply = result.get("reply", "")

    result_articles = _jsonable_articles(result.get("articles") or [])
    result_trending = result.get("trending") or []

    article_count = len(result_articles)

    if article_count == 0:
        article_count = count_articles_from_result(result)

    assistant_message = persistence_service.add_message(
        db,
        conversation_id,
        "assistant",
        reply,
        intent=intent,
        metadata={
            "article_count": article_count,
            "articles": result_articles,
            "trending": result_trending,
            "query": result.get("query"),
            "winning_query": result.get("winning_query") or result.get("query"),
            "tool_name": result.get("tool_name"),
            "last_user_query": result.get("last_user_query") or body.message,
            "country_code": result.get("country_code"),
            "category": result.get("category"),
        },
    )

    log_event(
        "persistent_bot_reply_generated",
        conversation_id=conversation_id,
        intent=intent,
        article_count=article_count,
        reply=short_text(reply),
    )

    return ConversationChatResponse(
        conversation_id=conversation_id,
        intent=intent,
        reply=reply,
        articles=result_articles,
        trending=result_trending,
        messages=[
            _message_response(user_message),
            _message_response(assistant_message),
        ],
    )


@router.post(
    "/{conversation_id}/chat/stream",
    summary="Continue an old/new conversation, streamed progressively via SSE",
)
async def chat_in_conversation_stream(
    conversation_id: str,
    body: ConversationChatRequest,
    user: CurrentUser = Depends(_chat_user),
    db: Session = Depends(get_db),
):
    """
    Same behaviour as `POST /{conversation_id}/chat`, but the reply is
    streamed to the client as Server-Sent Events instead of returned as
    one JSON blob, so the UI can render it progressively as it arrives.
    The user/assistant messages are still persisted to PostgreSQL exactly
    as the non-streaming endpoint does, once the final reply is known.

    Event types:
      - meta:    {"intent": "..."} — sent once, right after classification
      - chunk:   {"text": "..."}   — append this text to the reply so far
      - replace: {"text": "..."}   — discard the reply so far, start over
                 with this text (used only if a fallback kicks in mid-stream)
      - saved:   {"messages": [MessageResponse, MessageResponse]} — final
                 event on success, with the persisted user + assistant rows
      - error:   {"message": "..."} — unrecoverable server-side failure
                 (an "error"-intent assistant message is still persisted)
    """
    conversation = persistence_service.get_conversation_or_404(
        db,
        conversation_id,
        user.sub,
    )

    preferences = _sync_runtime_from_db(db, conversation, user)

    user_message = persistence_service.add_message(
        db,
        conversation_id,
        "user",
        body.message,
    )

    log_event(
        "persistent_user_message_received",
        conversation_id=conversation_id,
        user_sub=user.sub,
        message=short_text(body.message),
    )

    runtime_history = persistence_service.get_messages_for_history(
        db,
        conversation_id,
    )[:-1]

    context_messages = persistence_service.get_messages_for_context(
        db,
        conversation_id,
    )[:-1]

    set_history_from_dicts(conversation_id, runtime_history)

    config = get_trace_config(
        session_id=conversation_id,
        user_id=user.sub,
        run_name="persistent_news_agent_chat_stream",
        tags=["chat", "postgres-memory", "stream"],
    )

    async def event_generator():
        final_event: dict | None = None

        try:
            async for event in stream_pipeline(
                conversation_id,
                body.message,
                preferences,
                config,
                context_messages=context_messages,
            ):
                if event["type"] == "done":
                    final_event = event

                yield sse_event(event["type"], event)

        except Exception as exc:
            logger.error(
                f"Streaming persistent agent pipeline failed for conversation {conversation_id}: {exc}"
            )

            log_event(
                "persistent_agent_pipeline_failed",
                conversation_id=conversation_id,
                error=str(exc),
            )

            reply = (
                "Sorry, something went wrong while processing that request. "
                "Please check the backend logs and try again."
            )

            assistant_message = persistence_service.add_message(
                db,
                conversation_id,
                "assistant",
                reply,
                intent="error",
                metadata={
                    "article_count": 0,
                    "articles": [],
                    "trending": [],
                    "error": str(exc),
                },
            )

            yield sse_event("error", {"message": reply})
            yield sse_event(
                "saved",
                {
                    "messages": [
                        persistence_service.serialize_message(user_message),
                        persistence_service.serialize_message(assistant_message),
                    ]
                },
            )
            return

        if final_event is None:
            return

        intent = str(final_event.get("intent", "unknown"))
        reply = final_event.get("reply", "")

        result_articles = _jsonable_articles(final_event.get("articles") or [])
        result_trending = final_event.get("trending") or []

        article_count = len(result_articles)

        if article_count == 0:
            article_count = count_articles_from_result(final_event)

        assistant_message = persistence_service.add_message(
            db,
            conversation_id,
            "assistant",
            reply,
            intent=intent,
            metadata={
                "article_count": article_count,
                "articles": result_articles,
                "trending": result_trending,
                "query": final_event.get("query"),
                "winning_query": final_event.get("winning_query") or final_event.get("query"),
                "tool_name": final_event.get("tool_name"),
                "last_user_query": final_event.get("last_user_query") or body.message,
                "country_code": final_event.get("country_code"),
                "category": final_event.get("category"),
            },
        )

        log_event(
            "persistent_bot_reply_generated",
            conversation_id=conversation_id,
            intent=intent,
            article_count=article_count,
            reply=short_text(reply),
        )

        yield sse_event(
            "saved",
            {
                "messages": [
                    persistence_service.serialize_message(user_message),
                    persistence_service.serialize_message(assistant_message),
                ]
            },
        )

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post(
    "/{conversation_id}/globe-click",
    response_model=GlobeClickResponse,
    summary="Fetch country news from a globe click",
)
def fetch_news_from_globe_click(
    conversation_id: str,
    body: GlobeClickRequest,
    user: CurrentUser = Depends(_chat_user),
    db: Session = Depends(get_db),
):
    """
    Called by React globe.

    The frontend sends selected country/country_code after a globe click.
    This endpoint:
    1. saves the click event,
    2. updates country preference,
    3. fetches country news with fallback,
    4. saves user + assistant messages in PostgreSQL,
    5. rebuilds runtime memory.
    """
    _validate_country_code(body.country_code)

    conversation = persistence_service.get_conversation_or_404(
        db,
        conversation_id,
        user.sub,
    )

    country_name = body.country or COUNTRY_CODE_TO_NAME.get(
        body.country_code,
        body.country_code,
    )

    display_country = country_name if body.country_code else "the world"

    persistence_service.save_globe_click(
        db,
        conversation_id,
        country_name,
        body.country_code,
        body.lat,
        body.lng,
    )

    preferences_record = persistence_service.update_preferences(
        db,
        conversation,
        {
            "country": country_name,
            "country_code": body.country_code,
        },
    )

    preferences = persistence_service.runtime_preferences(
        persistence_service.serialize_preferences(preferences_record)
    )

    limit = _clamp_limit(preferences.get("limit") or DEFAULT_ARTICLES_LIMIT)

    # V4: globe/preference fetch now respects selected topic/domain and count.
    # If fewer relevant articles exist, we show fewer honestly instead of padding.
    category = _preferred_category_from_preferences(preferences)

    result, articles, fetch_source = _fetch_articles_for_globe_click(
        body.country_code,
        country_name,
        category,
        limit,
    )

    json_articles = _jsonable_articles(articles)

    log_event(
        "globe_click_news_fetch_completed",
        conversation_id=conversation_id,
        country=country_name,
        country_code=body.country_code,
        category=category,
        fetch_source=fetch_source,
        article_count=len(json_articles),
    )

    reply = _format_country_news_reply(
        display_country,
        json_articles,
        limit,
        category,
    )

    category_for_text = _category_label(category)
    if category_for_text:
        user_text = f"Clicked {display_country} on the globe. Fetch {limit} latest {category_for_text} news."
    else:
        user_text = f"Clicked {display_country} on the globe. Fetch {limit} latest news."

    user_message = persistence_service.add_message(
        db,
        conversation_id,
        "user",
        user_text,
        intent="globe_click_fetch_news",
        metadata={
            "country": country_name,
            "country_code": body.country_code,
            "lat": body.lat,
            "lng": body.lng,
            "category": category,
        },
    )

    assistant_message = persistence_service.add_message(
        db,
        conversation_id,
        "assistant",
        reply,
        intent="fetch_news",
        metadata={
            "article_count": len(json_articles),
            "articles": json_articles,
            "country": country_name,
            "country_code": body.country_code,
            "category": category,
            "fetch_source": fetch_source,
            "news_api_status": result.get("status") if isinstance(result, dict) else None,
        },
    )

    memory_service.restore_session(
        conversation_id,
        user.sub,
        user.username,
        user.role,
        preferences,
        ready=True,
    )

    set_history_from_dicts(
        conversation_id,
        persistence_service.get_messages_for_history(db, conversation_id),
    )

    return GlobeClickResponse(
        conversation_id=conversation_id,
        country=country_name,
        country_code=body.country_code,
        reply=reply,
        articles=json_articles,
        messages=[
            _message_response(user_message),
            _message_response(assistant_message),
        ],
    )


@router.delete(
    "/{conversation_id}",
    status_code=204,
    summary="Soft-delete a conversation",
)
def delete_conversation(
    conversation_id: str,
    user: CurrentUser = Depends(_chat_user),
    db: Session = Depends(get_db),
):
    conversation = persistence_service.get_conversation_or_404(
        db,
        conversation_id,
        user.sub,
    )

    persistence_service.delete_conversation(db, conversation)
    memory_service.close_chat(conversation_id)

    log_event(
        "persistent_conversation_deleted",
        conversation_id=conversation_id,
        user_sub=user.sub,
    )

    return None