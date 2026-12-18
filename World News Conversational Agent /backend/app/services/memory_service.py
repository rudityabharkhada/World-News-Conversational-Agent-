"""
Runtime session memory.

PostgreSQL is now the persistent source of truth for old conversations. This
module remains as short-lived runtime memory so the existing LCEL pipeline can
continue working with session_id keys.
"""
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, Optional

from fastapi import HTTPException

from app.core.settings import SESSION_TTL_SECONDS
from app.services.observability_logger import log_event
from app.services.orchestrator_service import clear_session_history

_LOCK = threading.RLock()


@dataclass
class SessionData:
    session_id: str
    user_sub: str
    username: str
    role: str
    created_at: float = field(default_factory=time.time)
    last_active: float = field(default_factory=time.time)
    wizard_active: bool = False
    wizard_step_index: int = 0
    preferences: Dict[str, object] = field(
        default_factory=lambda: {
            "topics": [],
            "summary_style": None,
            "country": None,
            "country_code": None,
            "limit": None,
        }
    )
    ready: bool = False


_SESSIONS: Dict[str, SessionData] = {}
WIZARD_STEPS = ["topics", "summary_style", "country", "limit"]


def _blank_preferences() -> dict:
    return {
        "topics": [],
        "summary_style": None,
        "country": None,
        "country_code": None,
        "limit": None,
    }


def _purge_expired_locked():
    now = time.time()
    expired = [sid for sid, s in _SESSIONS.items() if now - s.last_active > SESSION_TTL_SECONDS]
    for sid in expired:
        del _SESSIONS[sid]
        clear_session_history(sid)
        log_event("session_expired", session_id=sid)


def create_session(user_sub: str, username: str, role: str) -> SessionData:
    with _LOCK:
        _purge_expired_locked()
        session_id = str(uuid.uuid4())
        session = SessionData(session_id=session_id, user_sub=user_sub, username=username, role=role)
        _SESSIONS[session_id] = session
        log_event("session_created", session_id=session_id, user_sub=user_sub, username=username, role=role)
        return session


def restore_session(
    session_id: str,
    user_sub: str,
    username: str,
    role: str,
    preferences: Optional[dict] = None,
    ready: bool = True,
) -> SessionData:
    """Create/update runtime session from PostgreSQL conversation state."""
    with _LOCK:
        session = _SESSIONS.get(session_id)
        if session is None:
            session = SessionData(session_id=session_id, user_sub=user_sub, username=username, role=role)
            _SESSIONS[session_id] = session
            log_event("session_restored_from_postgres", session_id=session_id, user_sub=user_sub)
        session.username = username
        session.role = role
        session.user_sub = user_sub
        session.last_active = time.time()
        if preferences is not None:
            session.preferences = {**_blank_preferences(), **preferences}
            session.ready = ready
            session.wizard_active = not ready
        return session


def get_session(session_id: str) -> SessionData:
    with _LOCK:
        session = _SESSIONS.get(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Session not found or has expired.")
        session.last_active = time.time()
        return session


def get_session_optional(session_id: str) -> Optional[SessionData]:
    with _LOCK:
        return _SESSIONS.get(session_id)


def start_new_chat(session_id: str) -> SessionData:
    with _LOCK:
        session = get_session(session_id)
        session.preferences = _blank_preferences()
        session.ready = False
        session.wizard_active = True
        session.wizard_step_index = 0

    clear_session_history(session_id)
    log_event("new_chat_started", session_id=session_id, wizard_step="topics")
    return session


def update_preference(session_id: str, step: str, value) -> SessionData:
    with _LOCK:
        session = get_session(session_id)
        if step not in WIZARD_STEPS:
            raise HTTPException(status_code=400, detail=f"Unknown preference step '{step}'.")

        if step == "country" and isinstance(value, dict):
            session.preferences["country"] = value.get("name") or value.get("country")
            session.preferences["country_code"] = value.get("code") or value.get("country_code")
        else:
            session.preferences[step] = value

        log_event("preference_updated", session_id=session_id, step=step, value=value)
        if step == "topics":
            log_event("topic_preference_selected", session_id=session_id, topics=value)
        elif step == "summary_style":
            log_event("summary_preference_selected", session_id=session_id, summary_style=value)
        elif step == "country":
            log_event(
                "country_preference_selected",
                session_id=session_id,
                country=session.preferences.get("country"),
                country_code=session.preferences.get("country_code"),
            )
        elif step == "limit":
            log_event("article_count_preference_selected", session_id=session_id, limit=value)

        if session.wizard_active and WIZARD_STEPS[session.wizard_step_index] == step:
            session.wizard_step_index += 1
            if session.wizard_step_index >= len(WIZARD_STEPS):
                session.wizard_active = False
                session.ready = True
        return session


def set_preferences_bulk(session_id: str, updates: dict) -> SessionData:
    with _LOCK:
        session = get_session(session_id)
        for key, value in updates.items():
            if value is not None:
                session.preferences[key] = value
                log_event("preference_updated", session_id=session_id, step=key, value=value, mode="bulk")
                if key == "topics":
                    log_event("topic_preference_selected", session_id=session_id, topics=value, mode="bulk")
                elif key == "summary_style":
                    log_event("summary_preference_selected", session_id=session_id, summary_style=value, mode="bulk")
                elif key in {"country", "country_code"}:
                    log_event(
                        "country_preference_selected",
                        session_id=session_id,
                        country=session.preferences.get("country"),
                        country_code=session.preferences.get("country_code"),
                        mode="bulk",
                    )
                elif key == "limit":
                    log_event("article_count_preference_selected", session_id=session_id, limit=value, mode="bulk")

        all_set = all(session.preferences.get(step) not in (None, []) for step in WIZARD_STEPS)
        if all_set:
            session.ready = True
            session.wizard_active = False
        return session


def close_chat(session_id: str) -> None:
    with _LOCK:
        if session_id in _SESSIONS:
            del _SESSIONS[session_id]
    clear_session_history(session_id)
    log_event("chat_closed", session_id=session_id)
