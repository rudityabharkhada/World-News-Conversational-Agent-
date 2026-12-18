from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.schemas.chat_schema import ChatHistoryResponse, ChatMessageRequest, ChatMessageResponse
from app.services import memory_service
from app.services.auth_service import CurrentUser, require_role
from app.services.langfuse_service import get_trace_config
from app.services.orchestrator_service import get_history_as_dicts, run_pipeline, stream_pipeline
from app.services.observability_logger import count_articles_from_result, log_event, short_text
from app.utils.helpers import sse_event
from app.utils.logger import logger

router = APIRouter(prefix="/chat", tags=["Chat"])

_chat_user = require_role("User")


@router.post("/{session_id}", response_model=ChatMessageResponse, summary="Send a chat message to the agent")
async def send_message(session_id: str, body: ChatMessageRequest, user: CurrentUser = Depends(_chat_user)):
    session = memory_service.get_session(session_id)

    if not session.ready:
        log_event("chat_blocked_setup_required", session_id=session_id, user_sub=session.user_sub)
        reminder = (
            "Let's finish setting up your preferences first - please answer the question above "
            "and click Update to continue."
            if session.wizard_active
            else "Please click 'New Chat' to set up your preferences before we start chatting."
        )
        return ChatMessageResponse(intent="setup_required", reply=reminder)

    log_event(
        "user_message_received",
        session_id=session_id,
        user_sub=session.user_sub,
        message=short_text(body.message),
    )

    config = get_trace_config(
        session_id=session_id,
        user_id=session.user_sub,
        run_name="news_agent_chat_turn",
        tags=["chat"],
    )

    try:
        # Conversation history is loaded/appended automatically by the
        # pipeline's RunnableWithMessageHistory wrapper, keyed on session_id -
        # we no longer pass it in manually here.
        result = await run_pipeline(
            session_id=session_id,
            message=body.message,
            preferences=session.preferences,
            config=config,
        )
    except Exception as exc:  # pragma: no cover - defensive
        logger.error(f"Agent pipeline failed for session {session_id}: {exc}")
        return ChatMessageResponse(
            intent="error",
            reply="Sorry, something went wrong while processing that request. Please try again.",
        )

    log_event(
        "bot_reply_generated",
        session_id=session_id,
        intent=str(result.get("intent", "unknown")),
        article_count=count_articles_from_result(result),
        reply=short_text(result.get("reply", "")),
    )

    return ChatMessageResponse(
        intent=str(result.get("intent", "unknown")),
        reply=result.get("reply", ""),
        articles=result.get("articles"),
        trending=result.get("trending"),
    )


@router.post(
    "/{session_id}/stream",
    summary="Send a chat message to the agent, streamed progressively via SSE",
)
async def send_message_stream(
    session_id: str,
    body: ChatMessageRequest,
    user: CurrentUser = Depends(_chat_user),
):
    """
    Same behaviour as `POST /{session_id}`, but the reply is streamed to
    the client as Server-Sent Events instead of returned as one JSON blob,
    so the UI can render it progressively as it arrives.

    Event types:
      - meta:    {"intent": "..."} — sent once, right after classification
      - chunk:   {"text": "..."}   — append this text to the reply so far
      - replace: {"text": "..."}   — discard the reply so far, start over
                 with this text (used only if a fallback kicks in mid-stream)
      - done:    {"intent", "reply", "articles", "trending"} — final event
      - error:   {"message": "..."} — unrecoverable server-side failure
    """
    session = memory_service.get_session(session_id)

    if not session.ready:
        log_event("chat_blocked_setup_required", session_id=session_id, user_sub=session.user_sub)
        reminder = (
            "Let's finish setting up your preferences first - please answer the question above "
            "and click Update to continue."
            if session.wizard_active
            else "Please click 'New Chat' to set up your preferences before we start chatting."
        )

        async def _setup_required_stream():
            yield sse_event("meta", {"intent": "setup_required"})
            yield sse_event("chunk", {"text": reminder})
            yield sse_event(
                "done",
                {"intent": "setup_required", "reply": reminder, "articles": None, "trending": None},
            )

        return StreamingResponse(_setup_required_stream(), media_type="text/event-stream")

    log_event(
        "user_message_received",
        session_id=session_id,
        user_sub=session.user_sub,
        message=short_text(body.message),
    )

    config = get_trace_config(
        session_id=session_id,
        user_id=session.user_sub,
        run_name="news_agent_chat_turn_stream",
        tags=["chat", "stream"],
    )

    async def event_generator():
        final_event: dict | None = None

        try:
            async for event in stream_pipeline(
                session_id=session_id,
                message=body.message,
                preferences=session.preferences,
                config=config,
            ):
                if event["type"] == "done":
                    final_event = event

                yield sse_event(event["type"], event)

        except Exception as exc:  # pragma: no cover - defensive
            logger.error(f"Streaming agent pipeline failed for session {session_id}: {exc}")
            yield sse_event(
                "error",
                {"message": "Sorry, something went wrong while processing that request. Please try again."},
            )
            return

        if final_event is not None:
            log_event(
                "bot_reply_generated",
                session_id=session_id,
                intent=str(final_event.get("intent", "unknown")),
                article_count=count_articles_from_result(final_event),
                reply=short_text(final_event.get("reply", "")),
            )

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/{session_id}/history", response_model=ChatHistoryResponse, summary="Get conversation history")
def get_history(session_id: str, user: CurrentUser = Depends(_chat_user)):
    memory_service.get_session(session_id)  # 404s if the session doesn't exist/has expired
    history = get_history_as_dicts(session_id)
    return ChatHistoryResponse(session_id=session_id, history=history)
