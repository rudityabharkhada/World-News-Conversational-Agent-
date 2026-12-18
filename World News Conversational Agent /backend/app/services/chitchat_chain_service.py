from __future__ import annotations

import re
from typing import AsyncGenerator, Optional

from langchain_core.runnables import Runnable, RunnableConfig, RunnableLambda

from app.services.llm_service import ainvoke_text_with_fallback, astream_text_with_fallback
from app.services.observability_logger import log_event, short_text
from app.services.prompts_service import get_chitchat_prompt


def _looks_like_terminal_command(message: str) -> bool:
    text = (message or "").strip().lower()

    return any(
        re.search(pattern, text)
        for pattern in [
            r"^uv\s+run",
            r"^uvicorn",
            r"^python\s+",
            r"^pip\s+",
            r"^npm\s+",
            r"^cd\s+",
            r"^git\s+",
        ]
    )


def _fallback_chitchat(message: str = "") -> str:
    if _looks_like_terminal_command(message):
        return (
            "That looks like a terminal command. I cannot run commands inside this chat. "
            "Run it in your backend/frontend terminal instead. For example, "
            "`uv run uvicorn app.main:app --reload --port 8000` should be run from the backend folder."
        )

    return (
        "Hi! I am your World News Agent. You can ask me things like:\n"
        "- Give top 5 world news\n"
        "- Show latest technology news in India\n"
        "- Summarize article 2\n"
        "- Explain the above news in simple words\n"
        "- Give me a daily digest"
    )


async def _chitchat(payload: dict, config: Optional[RunnableConfig] = None) -> dict:
    user_message = payload.get("message", "")

    if _looks_like_terminal_command(user_message):
        reply = _fallback_chitchat(user_message)

        log_event(
            "chitchat_terminal_command_detected",
            message=short_text(user_message),
            reply_preview=short_text(reply),
        )

        return {
            "intent": "chitchat",
            "reply": reply,
            "articles": None,
            "trending": None,
        }

    prompt = get_chitchat_prompt()

    variables = {
        "input": user_message,
        "message": user_message,
        "history": payload.get("history", []),
    }

    try:
        reply, provider = await ainvoke_text_with_fallback(
            prompt,
            variables,
            config=config,
            temperature=0.5,
            stage="chitchat_response",
        )

        if len(reply.strip()) < 10:
            raise ValueError("Chitchat response too short")

        log_event(
            "chitchat_success",
            provider=provider,
            reply_preview=short_text(reply),
        )

    except Exception as exc:
        reply = _fallback_chitchat(user_message)

        log_event(
            "chitchat_fallback_used",
            error=str(exc),
            reply_preview=short_text(reply),
        )

    return {
        "intent": "chitchat",
        "reply": reply,
        "articles": None,
        "trending": None,
    }


def build_chitchat_chain() -> Runnable:
    log_event(
        "lcel_chain_wrapped",
        chain="chitchat_chain",
        lcel="RunnableLambda(_chitchat)",
        internal_lcel="chitchat: ChatPromptTemplate | LLM (Gemini, Groq fallback) | astream",
    )

    return RunnableLambda(_chitchat)


async def stream_chitchat(
    payload: dict,
    config: Optional[RunnableConfig] = None,
) -> AsyncGenerator[dict, None]:
    """
    SSE variant of `_chitchat`: yields `{"type": "chunk"/"replace", ...}`
    events live as the model streams, then a final `{"type": "done", ...}`
    event with the same shape `_chitchat` would have returned as a dict.
    """
    user_message = payload.get("message", "")

    if _looks_like_terminal_command(user_message):
        reply = _fallback_chitchat(user_message)

        log_event(
            "chitchat_terminal_command_detected",
            message=short_text(user_message),
            reply_preview=short_text(reply),
        )

        yield {"type": "chunk", "text": reply}
        yield {
            "type": "done",
            "intent": "chitchat",
            "reply": reply,
            "articles": None,
            "trending": None,
        }
        return

    prompt = get_chitchat_prompt()

    variables = {
        "input": user_message,
        "message": user_message,
        "history": payload.get("history", []),
    }

    reply = ""
    provider = None
    sent_any = False

    async for event in astream_text_with_fallback(
        prompt,
        variables,
        config=config,
        temperature=0.5,
        stage="chitchat_response",
        min_length=10,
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
        reply = _fallback_chitchat(user_message)

        yield {"type": "replace" if sent_any else "chunk", "text": reply}

        log_event(
            "chitchat_fallback_used",
            reply_preview=short_text(reply),
        )
    else:
        log_event(
            "chitchat_success",
            provider=provider,
            reply_preview=short_text(reply),
        )

    yield {
        "type": "done",
        "intent": "chitchat",
        "reply": reply,
        "articles": None,
        "trending": None,
    }