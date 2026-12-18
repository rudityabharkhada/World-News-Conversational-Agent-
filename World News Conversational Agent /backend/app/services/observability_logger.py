"""Small local logging helpers for the News Agent.

These helpers keep the existing logger format and avoid breaking the agent if
LLM providers do not return token usage metadata.
"""
import json
import time
from typing import Any, Mapping, Optional

from app.utils.logger import logger

MAX_LOG_TEXT_CHARS = 600


def short_text(value: Any, limit: int = MAX_LOG_TEXT_CHARS) -> str:
    """Return one-line, truncated text suitable for application logs."""
    if value is None:
        return ""
    text = str(value).replace("\n", " ").replace("\r", " ").strip()
    return text if len(text) <= limit else text[:limit] + "...<truncated>"


def get_session_id_from_config(config: Optional[Mapping[str, Any]]) -> str:
    if not config:
        return "unknown"
    configurable = config.get("configurable") or {}
    metadata = config.get("metadata") or {}
    return (
        configurable.get("session_id")
        or metadata.get("langfuse_session_id")
        or "unknown"
    )


def log_event(event: str, **fields: Any) -> None:
    """Log one structured-ish event using the existing text logger."""
    parts = [f"event={event}"]
    for key, value in fields.items():
        if isinstance(value, (dict, list, tuple)):
            try:
                value = json.dumps(value, default=str)
            except TypeError:
                value = str(value)
        parts.append(f"{key}={short_text(value)}")
    logger.info(" | ".join(parts))


def count_articles_from_result(result: Any) -> int:
    """Count news articles/trending items from a NewsData/tool response."""
    if not isinstance(result, dict):
        return 0
    if isinstance(result.get("results"), list):
        return len(result["results"])
    if isinstance(result.get("articles"), list):
        return len(result["articles"])
    if isinstance(result.get("trending"), list):
        return len(result["trending"])
    return int(result.get("totalResults") or 0)


def extract_token_usage(llm_output: Any) -> dict:
    """Extract token usage from LangChain AIMessage/provider metadata if present."""
    usage = getattr(llm_output, "usage_metadata", None)
    if usage:
        return dict(usage)

    response_metadata = getattr(llm_output, "response_metadata", None) or {}
    token_usage = response_metadata.get("token_usage") or response_metadata.get("usage")
    if token_usage:
        return dict(token_usage)

    return {"status": "not_available_from_provider"}


def log_llm_call(stage: str, started_at: float, llm_output: Any, config: Optional[Mapping[str, Any]] = None) -> None:
    """Log LLM latency + token usage for a chain step."""
    elapsed_ms = round((time.perf_counter() - started_at) * 1000, 2)
    log_event(
        "llm_call_completed",
        stage=stage,
        session_id=get_session_id_from_config(config),
        latency_ms=elapsed_ms,
        token_usage=extract_token_usage(llm_output),
    )
