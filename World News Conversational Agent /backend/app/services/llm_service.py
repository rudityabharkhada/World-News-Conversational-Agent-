"""
LLM factory for the World News Agent.

Supports two modes for the primary provider:

1. Direct Gemini mode:
   - GEMINI_BASE_URL is blank
   - Uses langchain-google-genai

2. OpenAI-compatible gateway mode:
   - GEMINI_BASE_URL is provided
   - Uses langchain-openai ChatOpenAI

Every LLM call in the agent is made asynchronously (`async def` / `await`)
and internally streams its tokens (`async for ... yield`) instead of
blocking on a single synchronous `.invoke()` call. Streaming the tokens as
they arrive, rather than waiting for the whole response, is what lets a
single chat turn kick off multiple LLM/tool calls concurrently without
blocking the FastAPI event loop.

A Groq model (langchain-groq) is used as an automatic fallback: whenever
the primary Gemini call raises (timeout, rate limit, auth error, empty
response, etc.) the same prompt/variables are retried against Groq before
the caller's own deterministic, hard-coded fallback text is used as the
last line of defence.
"""
from __future__ import annotations

import asyncio
import time
from functools import lru_cache
from typing import Any, AsyncGenerator, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import Runnable, RunnableConfig
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

from app.core.settings import (
    GEMINI_API_KEY,
    GEMINI_BASE_URL,
    GEMINI_MODEL_NAME,
    GROQ_API_KEY,
    GROQ_MODEL_NAME,
)
from app.services.observability_logger import log_event

try:
    from langchain_groq import ChatGroq
except ImportError:  # pragma: no cover - only hit if the optional dep is missing
    ChatGroq = None


@lru_cache(maxsize=8)
def get_llm(temperature: float = 0.3) -> BaseChatModel:
    """Primary LLM: Gemini, either direct or via an OpenAI-compatible gateway."""
    if not GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Add it to your .env file before starting the agent."
        )

    if GEMINI_BASE_URL:
        return ChatOpenAI(
            model=GEMINI_MODEL_NAME,
            api_key=GEMINI_API_KEY,
            base_url=GEMINI_BASE_URL,
            temperature=temperature,
            timeout=30.0,
        )

    return ChatGoogleGenerativeAI(
        model=GEMINI_MODEL_NAME,
        google_api_key=GEMINI_API_KEY,
        temperature=temperature,
        timeout=30.0,
    )


@lru_cache(maxsize=8)
def get_fallback_llm(temperature: float = 0.3) -> Optional[BaseChatModel]:
    """
    Secondary LLM used only when the primary Gemini call fails.

    Returns None (instead of raising) when the `langchain-groq` package
    isn't installed or `GROQ_API_KEY` isn't set, so callers can cleanly
    fall through to their own deterministic fallback text rather than
    crashing the request.
    """
    if ChatGroq is None:
        log_event("groq_fallback_unavailable", reason="langchain-groq not installed")
        return None

    if not GROQ_API_KEY:
        log_event("groq_fallback_unavailable", reason="GROQ_API_KEY not set")
        return None

    return ChatGroq(
        model=GROQ_MODEL_NAME,
        api_key=GROQ_API_KEY,
        temperature=temperature,
    )


async def astream_chain_text(
    chain: Runnable,
    variables: dict,
    config: Optional[RunnableConfig] = None,
) -> AsyncGenerator[str, None]:
    """
    Async generator that awaits the chain's async token stream and yields
    each text chunk as soon as it arrives from the model.

    This is the core "async def / await / yield" building block: every
    text-producing LLM call in the agent is routed through this generator
    instead of a single blocking `.invoke()` call.
    """
    async for chunk in chain.astream(variables, config=config):
        text = chunk.content if hasattr(chunk, "content") else chunk

        if text:
            yield text


async def acollect_chain_text(
    chain: Runnable,
    variables: dict,
    config: Optional[RunnableConfig] = None,
) -> str:
    """Await the full streamed response, assembled from `astream_chain_text`."""
    pieces: list[str] = []

    async for piece in astream_chain_text(chain, variables, config=config):
        pieces.append(piece)

    return "".join(pieces)


async def ainvoke_text_with_fallback(
    prompt,
    variables: dict,
    config: Optional[RunnableConfig] = None,
    temperature: float = 0.3,
    stage: str = "llm_call",
) -> tuple[str, str]:
    """
    Runs `prompt | llm` asynchronously, streaming the response token by
    token (see `astream_chain_text`), and returns the fully assembled text.

    On any failure from the primary (Gemini) model, automatically retries
    the same prompt/variables against the Groq fallback model. If the
    fallback isn't configured, or it also fails, the original/last error is
    re-raised so the caller's own deterministic fallback text takes over.

    Returns:
        (reply_text, provider) where provider is "primary" or "groq_fallback".
    """
    started_at = time.perf_counter()

    try:
        chain = prompt | get_llm(temperature=temperature)
        text = await acollect_chain_text(chain, variables, config=config)

        if not text or not text.strip():
            raise ValueError(f"{stage}: primary LLM returned an empty response")

        log_event(
            "llm_call_completed",
            stage=stage,
            provider="primary",
            latency_ms=round((time.perf_counter() - started_at) * 1000, 2),
        )

        return text, "primary"

    except Exception as primary_exc:
        log_event("llm_primary_failed", stage=stage, error=str(primary_exc))

        try:
            fallback_llm = get_fallback_llm(temperature=temperature)
        except Exception as lookup_exc:
            log_event("llm_fallback_failed", stage=stage, error=str(lookup_exc))
            raise primary_exc

        if fallback_llm is None:
            raise primary_exc

        try:
            started_at = time.perf_counter()
            fallback_chain = prompt | fallback_llm
            text = await acollect_chain_text(fallback_chain, variables, config=config)

            if not text or not text.strip():
                raise ValueError(f"{stage}: Groq fallback returned an empty response")

            log_event(
                "llm_call_completed",
                stage=stage,
                provider="groq_fallback",
                latency_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )

            return text, "groq_fallback"

        except Exception as fallback_exc:
            log_event("llm_fallback_failed", stage=stage, error=str(fallback_exc))
            raise fallback_exc


async def astream_text_with_fallback(
    prompt,
    variables: dict,
    config: Optional[RunnableConfig] = None,
    temperature: float = 0.3,
    stage: str = "llm_call",
    min_length: int = 1,
) -> AsyncGenerator[dict, None]:
    """
    SSE-friendly counterpart of `ainvoke_text_with_fallback`: streams text
    chunks live from the primary (Gemini) model as they arrive, so the
    caller can forward them to a client immediately instead of waiting for
    the full response.

    Yields dict events:
      - {"type": "chunk", "text": "..."}   append this text
      - {"type": "replace", "text": "..."} discard anything shown so far
      - {"type": "stream_result", "text": <full text>, "provider": "primary" | "groq_fallback" | None}
        exactly once, at the end

    If the primary model raises (or returns fewer than `min_length` chars)
    partway through streaming, a `replace` event is emitted (only if
    chunks had already been sent) before retrying the same prompt/variables
    against the Groq fallback model from scratch. If Groq also fails,
    `stream_result` carries `provider=None` and empty text so the caller
    can fall back to its own deterministic reply.
    """

    async def _try(llm: BaseChatModel, provider_name: str) -> AsyncGenerator[dict, None]:
        pieces: list[str] = []

        async for piece in astream_chain_text(prompt | llm, variables, config=config):
            pieces.append(piece)
            yield {"type": "chunk", "text": piece}

        text = "".join(pieces)

        if len(text.strip()) < min_length:
            raise ValueError(f"{stage}: {provider_name} response shorter than {min_length} chars")

        yield {"type": "stream_result", "text": text, "provider": provider_name}

    sent_any = False
    started_at = time.perf_counter()

    try:
        async for event in _try(get_llm(temperature=temperature), "primary"):
            if event["type"] == "chunk":
                sent_any = True
            else:
                log_event(
                    "llm_call_completed",
                    stage=stage,
                    provider="primary",
                    latency_ms=round((time.perf_counter() - started_at) * 1000, 2),
                )
            yield event
        return

    except Exception as primary_exc:
        log_event("llm_primary_failed", stage=stage, error=str(primary_exc))

    fallback_llm = None

    try:
        fallback_llm = get_fallback_llm(temperature=temperature)
    except Exception as lookup_exc:
        log_event("llm_fallback_failed", stage=stage, error=str(lookup_exc))

    if fallback_llm is None:
        if sent_any:
            yield {"type": "replace", "text": ""}
        yield {"type": "stream_result", "text": "", "provider": None}
        return

    if sent_any:
        yield {"type": "replace", "text": ""}
        sent_any = False

    started_at = time.perf_counter()

    try:
        async for event in _try(fallback_llm, "groq_fallback"):
            if event["type"] == "chunk":
                sent_any = True
            else:
                log_event(
                    "llm_call_completed",
                    stage=stage,
                    provider="groq_fallback",
                    latency_ms=round((time.perf_counter() - started_at) * 1000, 2),
                )
            yield event

    except Exception as fallback_exc:
        log_event("llm_fallback_failed", stage=stage, error=str(fallback_exc))

        if sent_any:
            yield {"type": "replace", "text": ""}

        yield {"type": "stream_result", "text": "", "provider": None}


async def astream_words(text: str, delay_seconds: float = 0.015) -> AsyncGenerator[str, None]:
    """
    Splits already-computed text (e.g. a deterministic fallback string, or
    the deterministically-formatted `fetch_news` reply, which never comes
    from an LLM) into word-sized chunks with a tiny delay between each, so
    it still appears progressively in the UI instead of arriving all at
    once. A small, real `await asyncio.sleep(...)` between chunks is what
    keeps this a genuinely asynchronous generator rather than a fake one
    that just yields everything instantly.
    """
    words = text.split(" ")

    for index, word in enumerate(words):
        piece = word if index == 0 else " " + word
        yield piece

        if delay_seconds:
            await asyncio.sleep(delay_seconds)


async def ainvoke_structured_with_fallback(
    prompt,
    output_schema: Any,
    variables: dict,
    config: Optional[RunnableConfig] = None,
    temperature: float = 0.0,
    stage: str = "structured_llm_call",
) -> tuple[Any, str]:
    """
    Structured-output counterpart of `ainvoke_text_with_fallback` (used for
    things like intent classification, where the LLM must return a parsed
    Pydantic object rather than free text).

    Tries the primary (Gemini) model first, then the Groq fallback model,
    raising the last error if both fail so the caller's own deterministic
    fallback (e.g. a heuristic classifier) can take over.

    Returns:
        (parsed_output, provider) where provider is "primary" or "groq_fallback".
    """

    async def _run(llm: BaseChatModel, provider: str) -> Any:
        structured_llm = llm.with_structured_output(output_schema, include_raw=True)
        chain = prompt | structured_llm

        started_at = time.perf_counter()
        result = await chain.ainvoke(variables, config=config)

        parsed = result.get("parsed") if isinstance(result, dict) else result
        parsing_error = result.get("parsing_error") if isinstance(result, dict) else None

        if parsing_error:
            raise parsing_error

        if parsed is None:
            raise ValueError(f"{stage}: {provider} LLM returned no parsable output")

        log_event(
            "llm_call_completed",
            stage=stage,
            provider=provider,
            latency_ms=round((time.perf_counter() - started_at) * 1000, 2),
        )

        return parsed

    try:
        parsed = await _run(get_llm(temperature=temperature), "primary")
        return parsed, "primary"

    except Exception as primary_exc:
        log_event("llm_primary_failed", stage=stage, error=str(primary_exc))

        try:
            fallback_llm = get_fallback_llm(temperature=temperature)
        except Exception as lookup_exc:
            log_event("llm_fallback_failed", stage=stage, error=str(lookup_exc))
            raise primary_exc

        if fallback_llm is None:
            raise primary_exc

        try:
            parsed = await _run(fallback_llm, "groq_fallback")
            return parsed, "groq_fallback"

        except Exception as fallback_exc:
            log_event("llm_fallback_failed", stage=stage, error=str(fallback_exc))
            raise fallback_exc