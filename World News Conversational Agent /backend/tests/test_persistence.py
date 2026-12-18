from app.services import persistence_service


def test_create_user_and_conversation(db_session):
    conversation = persistence_service.create_conversation(db_session, "test-user", "Test User", "test@example.com", "User")
    assert conversation.conversation_id
    assert conversation.preferences is not None


def test_update_preferences_and_ready_state(db_session):
    conversation = persistence_service.create_conversation(db_session, "test-user", "Test User", "test@example.com", "User")
    preferences = persistence_service.update_preferences(
        db_session,
        conversation,
        {"topics": ["Technology"], "summary_style": "Detailed", "country": "India", "country_code": "in", "limit": 5},
    )
    serialized = persistence_service.serialize_preferences(preferences)
    assert serialized["topics"] == ["Technology"]
    assert persistence_service.preferences_ready(serialized) is True


def test_add_and_load_messages(db_session):
    conversation = persistence_service.create_conversation(db_session, "test-user", "Test User", "test@example.com", "User")
    persistence_service.add_message(db_session, conversation.conversation_id, "user", "Hi", intent="chitchat")
    persistence_service.add_message(db_session, conversation.conversation_id, "assistant", "Hello", intent="chitchat")
    history = persistence_service.get_messages_for_history(db_session, conversation.conversation_id)
    assert len(history) == 2
    assert history[0]["role"] == "user"


def test_soft_delete_conversation(db_session):
    conversation = persistence_service.create_conversation(db_session, "test-user", "Test User", "test@example.com", "User")
    persistence_service.delete_conversation(db_session, conversation)
    assert persistence_service.list_conversations(db_session, "test-user") == []
