from __future__ import annotations

from typing import Any, AsyncGenerator

from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.runnables import RunnableBranch, RunnablePassthrough
from langchain_core.runnables.history import RunnableWithMessageHistory

from app.schemas.agent_schema import IntentCategory
from app.services.chitchat_chain_service import build_chitchat_chain, stream_chitchat
from app.services.digest_chain_service import build_digest_chain, stream_digest
from app.services.fetch_news_chain_service import build_fetch_news_chain, stream_fetch_news
from app.services.intent_service import build_intent_chain, classify_intent
from app.services.observability_logger import log_event, short_text
from app.services.simplify_chain_service import build_simplify_chain, stream_simplify
from app.services.summarize_chain_service import build_summarize_chain, stream_summarize


_HISTORY_STORE: dict[str, InMemoryChatMessageHistory] = {}


def get_session_history(session_id: str) -> InMemoryChatMessageHistory:
    if session_id not in _HISTORY_STORE:
        _HISTORY_STORE[session_id] = InMemoryChatMessageHistory()

    return _HISTORY_STORE[session_id]


def clear_session_history(session_id: str) -> None:
    _HISTORY_STORE.pop(session_id, None)


def get_history_as_dicts(session_id: str) -> list[dict[str, str]]:
    history = get_session_history(session_id)

    result = []

    for message in history.messages:
        role = "assistant"

        if message.type == "human":
            role = "user"

        result.append(
            {
                "role": role,
                "content": message.content,
            }
        )

    return result


def set_history_from_dicts(session_id: str, messages: list[dict[str, str]]) -> None:
    history = InMemoryChatMessageHistory()

    for message in messages:
        role = message.get("role")
        content = message.get("content") or ""

        if role == "user":
            history.add_user_message(content)

        elif role == "assistant":
            history.add_ai_message(content)

    _HISTORY_STORE[session_id] = history


def _intent_is(category: IntentCategory):
    def predicate(payload: dict[str, Any]) -> bool:
        return payload["intent"].category == category

    return predicate


def build_pipeline():
    log_event(
        "lcel_pipeline_build_started",
        wrapper="RunnableWithMessageHistory",
        base="RunnablePassthrough.assign(intent=intent_chain) | RunnableBranch",
        branches="fetch_news,summarize,simplify,digest,chitchat",
    )

    intent_chain = build_intent_chain()
    fetch_news_chain = build_fetch_news_chain()
    summarize_chain = build_summarize_chain()
    simplify_chain = build_simplify_chain()
    digest_chain = build_digest_chain()
    chitchat_chain = build_chitchat_chain()

    base_chain = RunnablePassthrough.assign(intent=intent_chain) | RunnableBranch(
        (_intent_is(IntentCategory.fetch_news), fetch_news_chain),
        (_intent_is(IntentCategory.summarize), summarize_chain),
        (_intent_is(IntentCategory.simplify), simplify_chain),
        (_intent_is(IntentCategory.digest), digest_chain),
        chitchat_chain,
    )

    wrapped = RunnableWithMessageHistory(
        base_chain,
        get_session_history,
        input_messages_key="message",
        history_messages_key="history",
        output_messages_key="reply",
    )

    log_event(
        "lcel_pipeline_wrapped",
        wrapper="RunnableWithMessageHistory",
        memory_store="InMemoryChatMessageHistory",
        input_messages_key="message",
        history_messages_key="history",
        output_messages_key="reply",
    )

    return wrapped


_PIPELINE = None


def get_pipeline():
    global _PIPELINE

    if _PIPELINE is None:
        _PIPELINE = build_pipeline()

    return _PIPELINE


async def run_pipeline(
    session_id: str,
    message: str,
    preferences: dict,
    config: dict | None = None,
    context_messages: list[dict[str, Any]] | None = None,
) -> dict:
    """
    Runs the full LCEL conversational pipeline asynchronously.

    Every step of the pipeline (intent classification, tool calls, and the
    final LLM generation) is invoked with `await pipeline.ainvoke(...)`
    rather than the blocking `.invoke()`, so a single chat turn never
    blocks the FastAPI event loop while waiting on the LLM or the news API.

    context_messages is extra PostgreSQL-backed memory with intent + metadata.
    RunnableWithMessageHistory only stores role/content, so this extra context is
    needed for follow-up questions like:
    - summarize above
    - summarize article 2
    - explain previous news simply
    """
    log_event(
        "pipeline_invocation_started",
        session_id=session_id,
        message=short_text(message),
        preferences=preferences,
        context_message_count=len(context_messages or []),
    )

    pipeline = get_pipeline()

    result = await pipeline.ainvoke(
        {
            "message": message,
            "input": message,
            "preferences": preferences,
            "context_messages": context_messages or [],
        },
        config={
            **(config or {}),
            "configurable": {
                "session_id": session_id,
            },
        },
    )

    log_event(
        "pipeline_invocation_completed",
        session_id=session_id,
        intent=result.get("intent"),
        reply=short_text(result.get("reply", "")),
    )

    return result


_STREAM_HANDLERS = {
    IntentCategory.fetch_news: stream_fetch_news,
    IntentCategory.summarize: stream_summarize,
    IntentCategory.simplify: stream_simplify,
    IntentCategory.digest: stream_digest,
    IntentCategory.chitchat: stream_chitchat,
}


async def stream_pipeline(
    session_id: str,
    message: str,
    preferences: dict,
    config: dict | None = None,
    context_messages: list[dict[str, Any]] | None = None,
) -> AsyncGenerator[dict, None]:
    """
    SSE counterpart of `run_pipeline`. Rather than going through the LCEL
    `RunnableBranch` (which only supports returning one finished dict per
    step), this drives intent classification and the matching branch
    directly, so the branch's own text-generating LLM call can stream
    chunks to the caller live via `yield` as they arrive.

    Yields dict events with a "type" of "chunk", "replace", or "done" (see
    `stream_chitchat`/`stream_simplify`/etc. for the full protocol). Exactly
    one "done" event is yielded, as the last event, carrying the same
    fields `run_pipeline` would have returned as a plain dict
    (intent/reply/articles/trending).

    Session history is managed manually here (mirroring what
    `RunnableWithMessageHistory` does for `run_pipeline`): the existing
    history is read before classification/generation, and the new
    human/assistant turn is appended once the final reply is known.
    """
    log_event(
        "pipeline_stream_started",
        session_id=session_id,
        message=short_text(message),
        preferences=preferences,
        context_message_count=len(context_messages or []),
    )

    history_store = get_session_history(session_id)

    resolved_config = {
        **(config or {}),
        "configurable": {
            "session_id": session_id,
        },
    }

    payload = {
        "message": message,
        "input": message,
        "history": history_store.messages,
        "preferences": preferences,
        "context_messages": context_messages or [],
    }

    intent_result = await classify_intent(payload, config=resolved_config)
    payload["intent"] = intent_result

    yield {"type": "meta", "intent": intent_result.category.value}

    stream_handler = _STREAM_HANDLERS.get(intent_result.category, stream_chitchat)

    final_event: dict | None = None

    async for event in stream_handler(payload, config=resolved_config):
        if event["type"] == "done":
            final_event = event

        yield event

    if final_event is not None:
        history_store.add_user_message(message)
        history_store.add_ai_message(final_event.get("reply", ""))

    log_event(
        "pipeline_stream_completed",
        session_id=session_id,
        intent=final_event.get("intent") if final_event else None,
        reply=short_text(final_event.get("reply", "")) if final_event else "",
    )