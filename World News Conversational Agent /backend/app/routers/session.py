from fastapi import APIRouter, Depends, HTTPException

from app.core.settings import (
    COUNTRY_CHOICES,
    COUNTRY_CODES,
    LIMIT_CHOICES,
    SUMMARY_STYLE_CHOICES,
    TOPIC_CHOICES,
)
from app.schemas.session_schema import (
    CloseChatResponse,
    NewChatResponse,
    PreferenceUpdateRequest,
    PreferenceUpdateResponse,
    Preferences,
    PreferencesBulkUpdateRequest,
    PreferencesResponse,
    SessionCreateResponse,
    SessionStateResponse,
    WizardOptions,
)
from app.services import memory_service, wizard_service
from app.services.auth_service import CurrentUser, require_role
from app.services.orchestrator_service import get_history_as_dicts

router = APIRouter(prefix="/session", tags=["Session"])

_current_user = require_role("User", "Admin")
_chat_user = require_role("User")


def _country_name_from_code(code: str | None) -> str | None:
    if code is None:
        return None

    for country in COUNTRY_CHOICES:
        if country.get("code") == code:
            return country.get("name")

    return code


@router.get(
    "/wizard-options",
    response_model=WizardOptions,
    summary="Static wizard option lists",
)
def wizard_options():
    return WizardOptions(
        topics=TOPIC_CHOICES,
        summary_style=SUMMARY_STYLE_CHOICES,
        countries=COUNTRY_CHOICES,
        limit=LIMIT_CHOICES,
    )


@router.post(
    "",
    response_model=SessionCreateResponse,
    summary="Create a new runtime chat session",
)
def create_session(user: CurrentUser = Depends(_current_user)):
    session = memory_service.create_session(
        user_sub=user.sub,
        username=user.username,
        role=user.role,
    )

    return SessionCreateResponse(
        session_id=session.session_id,
        username=user.username,
        role=user.role,
    )


@router.get(
    "/{session_id}",
    response_model=SessionStateResponse,
    summary="Get current runtime session state",
)
def get_session_state(session_id: str, user: CurrentUser = Depends(_chat_user)):
    session = memory_service.get_session(session_id)

    return SessionStateResponse(
        session_id=session.session_id,
        username=session.username,
        role=session.role,
        ready=session.ready,
        preferences=Preferences(**session.preferences),
        history_length=len(get_history_as_dicts(session_id)),
    )


@router.post(
    "/{session_id}/new-chat",
    response_model=NewChatResponse,
    summary="Start the preference-collection wizard",
)
def new_chat(session_id: str, user: CurrentUser = Depends(_chat_user)):
    memory_service.start_new_chat(session_id)

    return NewChatResponse(
        session_id=session_id,
        messages=wizard_service.start_messages(),
    )


def _validate_preference(step: str, value) -> None:
    if step == "topics":
        if not isinstance(value, list) or not value:
            raise HTTPException(
                status_code=400,
                detail="Select at least one topic.",
            )

        invalid = [topic for topic in value if topic not in TOPIC_CHOICES]

        if invalid:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid topic(s): {invalid}",
            )

        return

    if step == "summary_style":
        if value not in SUMMARY_STYLE_CHOICES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid summary style: {value}",
            )

        return

    if step == "country":
        if isinstance(value, dict):
            code = value.get("code") or value.get("country_code")
        else:
            code = value

        if code not in COUNTRY_CODES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid country code: {code}",
            )

        return

    if step == "limit":
        try:
            int_value = int(value)
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid limit: {value}",
            )

        if int_value not in LIMIT_CHOICES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid limit: {value}",
            )

        return

    raise HTTPException(
        status_code=400,
        detail=f"Unknown preference step: {step}",
    )


@router.post(
    "/{session_id}/preferences",
    response_model=PreferenceUpdateResponse,
    summary="Submit one preference-wizard step",
)
def update_preferences(
    session_id: str,
    body: PreferenceUpdateRequest,
    user: CurrentUser = Depends(_chat_user),
):
    _validate_preference(body.step, body.value)

    value = int(body.value) if body.step == "limit" else body.value

    if body.step == "country" and not isinstance(value, dict):
        value = {
            "code": value,
            "name": _country_name_from_code(value),
        }

    session = memory_service.update_preference(
        session_id,
        body.step,
        value,
    )

    next_step_name = None

    if session.wizard_active:
        next_step_name = memory_service.WIZARD_STEPS[
            session.wizard_step_index
        ]

    return PreferenceUpdateResponse(
        session_id=session_id,
        messages=wizard_service.next_messages(next_step_name),
        ready=session.ready,
    )


@router.put(
    "/{session_id}/preferences",
    response_model=PreferencesResponse,
    summary="Directly set one or more runtime preferences",
)
def set_preferences(
    session_id: str,
    body: PreferencesBulkUpdateRequest,
    user: CurrentUser = Depends(_chat_user),
):
    updates = body.model_dump(exclude_unset=True)

    for step, value in updates.items():
        if value is None:
            continue

        if step in {"country", "country_code"}:
            validate_step = "country"
            validate_value = updates.get("country_code") or value
        else:
            validate_step = step
            validate_value = value

        _validate_preference(validate_step, validate_value)

    if updates.get("country_code") and not updates.get("country"):
        updates["country"] = _country_name_from_code(updates["country_code"])

    session = memory_service.set_preferences_bulk(session_id, updates)

    return PreferencesResponse(
        session_id=session_id,
        preferences=Preferences(**session.preferences),
        ready=session.ready,
    )


@router.post(
    "/{session_id}/close-chat",
    response_model=CloseChatResponse,
    summary="Clear runtime session memory",
)
def close_chat(session_id: str, user: CurrentUser = Depends(_chat_user)):
    memory_service.close_chat(session_id)

    return CloseChatResponse(session_id=session_id)