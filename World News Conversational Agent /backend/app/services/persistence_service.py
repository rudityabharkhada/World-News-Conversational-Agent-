from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.settings import (
    COUNTRY_CODE_TO_NAME,
    DEFAULT_ARTICLES_LIMIT,
    DEFAULT_LOCAL_COUNTRY,
)
from app.models import Conversation, ConversationPreference, GlobeClickEvent, Message, User, utcnow
from app.services.observability_logger import log_event, short_text


DEFAULT_PREFERENCES: dict[str, Any] = {
    "topics": [],
    "summary_style": "Simple",
    "country": COUNTRY_CODE_TO_NAME.get(DEFAULT_LOCAL_COUNTRY, "India"),
    "country_code": DEFAULT_LOCAL_COUNTRY,
    "limit": DEFAULT_ARTICLES_LIMIT,
}


def _new_id() -> str:
    return str(uuid.uuid4())


def _default_title(country: str | None = None) -> str:
    if country:
        return f"{country} News"
    return "New chat"


def title_from_message(content: str) -> str:
    """
    Generate a clean sidebar title from the first user message.
    """
    text = (content or "").strip().replace("\n", " ")

    if not text:
        return "New chat"

    if len(text) <= 42:
        return text

    return text[:39].rstrip() + "..."


def ensure_user(
    db: Session,
    user_id: str,
    username: str | None = None,
    email: str | None = None,
    role: str | None = None,
) -> User:
    """
    Create/update user row in PostgreSQL.
    In dev mode user_id will usually be 'dev-user'.
    """
    now = utcnow()

    user = db.get(User, user_id)

    if user is None:
        user = User(
            user_id=user_id,
            username=username or "Demo User",
            email=email,
            role=role or "User",
            created_at=now,
            updated_at=now,
        )
        db.add(user)
    else:
        user.username = username or user.username
        user.email = email or user.email
        user.role = role or user.role
        user.updated_at = now

    db.flush()
    return user


def create_conversation(
    db: Session,
    user_id: str,
    username: str | None = None,
    email: str | None = None,
    role: str | None = None,
) -> Conversation:
    """
    Create a persistent conversation with default preferences.
    This is what appears in the left sidebar.
    """
    now = utcnow()

    ensure_user(db, user_id, username, email, role)

    conversation = Conversation(
        conversation_id=_new_id(),
        user_id=user_id,
        title="New chat",
        selected_country=DEFAULT_PREFERENCES["country"],
        selected_country_code=DEFAULT_PREFERENCES["country_code"],
        is_deleted=False,
        created_at=now,
        updated_at=now,
    )

    db.add(conversation)
    db.flush()

    preferences = ConversationPreference(
        conversation_id=conversation.conversation_id,
        topics=list(DEFAULT_PREFERENCES["topics"]),
        summary_style=DEFAULT_PREFERENCES["summary_style"],
        country=DEFAULT_PREFERENCES["country"],
        country_code=DEFAULT_PREFERENCES["country_code"],
        limit=DEFAULT_PREFERENCES["limit"],
        created_at=now,
        updated_at=now,
    )

    db.add(preferences)

    db.commit()
    db.refresh(conversation)

    log_event(
        "conversation_created_in_postgres",
        conversation_id=conversation.conversation_id,
        user_id=user_id,
    )

    return conversation


def list_conversations(db: Session, user_id: str) -> list[Conversation]:
    """
    Return non-deleted conversations for sidebar.
    """
    stmt = (
        select(Conversation)
        .where(
            Conversation.user_id == user_id,
            Conversation.is_deleted.is_(False),
        )
        .order_by(Conversation.updated_at.desc())
    )

    return list(db.scalars(stmt).all())


def get_conversation_or_404(
    db: Session,
    conversation_id: str,
    user_id: str,
) -> Conversation:
    stmt = select(Conversation).where(
        Conversation.conversation_id == conversation_id,
        Conversation.user_id == user_id,
        Conversation.is_deleted.is_(False),
    )

    conversation = db.scalars(stmt).first()

    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    return conversation


def serialize_preferences(preferences: ConversationPreference | None) -> dict[str, Any]:
    """
    Convert DB preference row to API/runtime dict.
    """
    if preferences is None:
        return dict(DEFAULT_PREFERENCES)

    return {
        "topics": preferences.topics or [],
        "summary_style": preferences.summary_style or DEFAULT_PREFERENCES["summary_style"],
        "country": preferences.country or DEFAULT_PREFERENCES["country"],
        "country_code": preferences.country_code or DEFAULT_PREFERENCES["country_code"],
        "limit": preferences.limit or DEFAULT_PREFERENCES["limit"],
    }


def runtime_preferences(preferences: dict[str, Any] | None) -> dict[str, Any]:
    """
    Preferences passed to the existing LCEL pipeline.
    Region is intentionally removed.
    """
    preferences = preferences or {}

    return {
        "topics": preferences.get("topics") or [],
        "summary_style": preferences.get("summary_style") or DEFAULT_PREFERENCES["summary_style"],
        "country": preferences.get("country") or DEFAULT_PREFERENCES["country"],
        "country_code": preferences.get("country_code") or DEFAULT_PREFERENCES["country_code"],
        "limit": preferences.get("limit") or DEFAULT_PREFERENCES["limit"],
    }


def preferences_ready(preferences: dict[str, Any] | None) -> bool:
    """
    Ready means the app has enough preferences to run.
    Since region is removed, country replaces it.
    """
    preferences = preferences or {}

    return bool(
        preferences.get("topics")
        and preferences.get("summary_style")
        and preferences.get("country_code") is not None
        and preferences.get("limit")
    )


def update_preferences(
    db: Session,
    conversation: Conversation,
    updates: dict[str, Any],
) -> ConversationPreference:
    """
    Update persistent preferences.

    Important fix:
    Always set updated_at using utcnow().
    Do not use message.created_at before DB flush because it may be None.
    """
    now = utcnow()

    preferences = conversation.preferences

    if preferences is None:
        preferences = ConversationPreference(
            conversation_id=conversation.conversation_id,
            topics=list(DEFAULT_PREFERENCES["topics"]),
            summary_style=DEFAULT_PREFERENCES["summary_style"],
            country=DEFAULT_PREFERENCES["country"],
            country_code=DEFAULT_PREFERENCES["country_code"],
            limit=DEFAULT_PREFERENCES["limit"],
            created_at=now,
            updated_at=now,
        )
        db.add(preferences)
        db.flush()

    if "topics" in updates and updates["topics"] is not None:
        preferences.topics = updates["topics"]

    if "summary_style" in updates and updates["summary_style"] is not None:
        preferences.summary_style = updates["summary_style"]

    if "limit" in updates and updates["limit"] is not None:
        preferences.limit = int(updates["limit"])

    if "country_code" in updates and updates.get("country_code") is not None:
        country_code = updates.get("country_code")
        country = updates.get("country") or COUNTRY_CODE_TO_NAME.get(country_code, country_code)

        preferences.country_code = country_code
        preferences.country = country

        conversation.selected_country_code = country_code
        conversation.selected_country = country

    elif "country" in updates and updates.get("country") is not None:
        preferences.country = updates.get("country")
        conversation.selected_country = updates.get("country")

    if conversation.title == "New chat" and conversation.selected_country:
        conversation.title = _default_title(conversation.selected_country)

    preferences.updated_at = now
    conversation.updated_at = now

    db.commit()
    db.refresh(preferences)
    db.refresh(conversation)

    log_event(
        "conversation_preferences_saved",
        conversation_id=conversation.conversation_id,
        preferences=serialize_preferences(preferences),
    )

    return preferences


def serialize_message(message: Message) -> dict[str, Any]:
    return {
        "message_id": message.message_id,
        "conversation_id": message.conversation_id,
        "role": message.role,
        "content": message.content,
        "intent": message.intent,
        "metadata": message.message_metadata or {},
        "created_at": message.created_at,
    }


def add_message(
    db: Session,
    conversation_id: str,
    role: str,
    content: str,
    intent: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> Message:
    """
    Save user/assistant message in PostgreSQL.

    Main bug fix:
    created_at and conversation.updated_at are both set using utcnow(),
    so updated_at never becomes NULL.
    """
    now = utcnow()

    message = Message(
        message_id=_new_id(),
        conversation_id=conversation_id,
        role=role,
        content=content,
        intent=intent,
        message_metadata=metadata or {},
        created_at=now,
    )

    db.add(message)

    conversation = db.get(Conversation, conversation_id)

    if conversation is not None:
        conversation.updated_at = now

        if role == "user" and conversation.title == "New chat":
            conversation.title = title_from_message(content)

    db.commit()
    db.refresh(message)

    log_event(
        "conversation_message_saved",
        conversation_id=conversation_id,
        role=role,
        intent=intent,
        message=short_text(content),
    )

    return message


def get_messages(db: Session, conversation_id: str) -> list[Message]:
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
    )

    return list(db.scalars(stmt).all())


def get_messages_for_history(db: Session, conversation_id: str) -> list[dict[str, str]]:
    """
    Convert DB messages to LangChain runtime history format.
    Only user and assistant messages are passed to LCEL history.
    """
    messages = get_messages(db, conversation_id)

    history: list[dict[str, str]] = []

    for message in messages:
        if message.role not in {"user", "assistant"}:
            continue

        history.append(
            {
                "role": message.role,
                "content": message.content or "",
            }
        )

    return history


def serialize_conversation_summary(conversation: Conversation) -> dict[str, Any]:
    preferences = serialize_preferences(conversation.preferences)

    return {
        "conversation_id": conversation.conversation_id,
        "title": conversation.title,
        "selected_country": conversation.selected_country,
        "selected_country_code": conversation.selected_country_code,
        "preferences": preferences,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
    }


def serialize_conversation_detail(conversation: Conversation) -> dict[str, Any]:
    preferences = serialize_preferences(conversation.preferences)

    messages = [serialize_message(message) for message in conversation.messages]

    messages.sort(key=lambda item: item.get("created_at"))

    return {
        "conversation_id": conversation.conversation_id,
        "title": conversation.title,
        "selected_country": conversation.selected_country,
        "selected_country_code": conversation.selected_country_code,
        "preferences": preferences,
        "messages": messages,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
    }


def save_globe_click(
    db: Session,
    conversation_id: str,
    country: str,
    country_code: str | None,
    lat: float | None,
    lng: float | None,
) -> GlobeClickEvent:
    """
    Save globe click for proof/logging/debugging.
    """
    now = utcnow()

    event = GlobeClickEvent(
        event_id=_new_id(),
        conversation_id=conversation_id,
        country=country,
        country_code=country_code,
        lat=lat,
        lng=lng,
        created_at=now,
    )

    db.add(event)

    conversation = db.get(Conversation, conversation_id)

    if conversation is not None:
        conversation.updated_at = now

    db.commit()
    db.refresh(event)

    log_event(
        "globe_country_clicked",
        conversation_id=conversation_id,
        country=country,
        country_code=country_code,
        lat=lat,
        lng=lng,
    )

    return event


def delete_conversation(db: Session, conversation: Conversation) -> None:
    """
    Soft delete conversation from sidebar.
    """
    conversation.is_deleted = True
    conversation.updated_at = utcnow()

    db.commit()

    log_event(
        "conversation_deleted",
        conversation_id=conversation.conversation_id,
    )
def get_messages_for_context(db: Session, conversation_id: str) -> list[dict[str, Any]]:
    """
    Rich context for the agent.

    This includes:
    - role
    - content
    - intent
    - metadata

    This is different from get_messages_for_history(), which only returns role/content
    for LangChain memory.
    """
    messages = get_messages(db, conversation_id)

    return [serialize_message(message) for message in messages]    