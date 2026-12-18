"""Small shared helpers used across routers/services."""
import json
from typing import Any


def sse_event(event_type: str, data: Any) -> str:
    """
    Format a single Server-Sent Events (SSE) frame.

    Each frame carries a named `event:` line (so the client can dispatch on
    `event.type` without inspecting the payload) plus a `data:` line holding
    the JSON-encoded payload. Frames are separated by a blank line, per the
    SSE wire format.
    """
    payload = json.dumps(data, default=str)
    return f"event: {event_type}\ndata: {payload}\n\n"
