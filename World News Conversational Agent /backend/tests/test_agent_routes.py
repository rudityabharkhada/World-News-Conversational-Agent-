import pytest


@pytest.mark.parametrize(
    "user_message,expected_intent,reply",
    [
        ("Hi", "chitchat", "Hi! I can help with news."),
        ("Show me latest technology news", "fetch_news", "Here are the latest headlines."),
        ("Summarize this article", "summarize", "This is a summary."),
        ("Explain inflation", "simplify", "Inflation means prices go up."),
        ("Give me my digest", "digest", "Here is your digest."),
    ],
)
def test_chat_route_intent_responses(client, monkeypatch, user_message, expected_intent, reply):
    from app.routers import conversations
    conversation_id = client.post("/conversations").json()["conversation_id"]

    async def fake_run_pipeline(session_id, message, preferences, config, context_messages=None):
        return {"intent": expected_intent, "reply": reply, "articles": [], "trending": []}

    monkeypatch.setattr(conversations, "run_pipeline", fake_run_pipeline)
    response = client.post(f"/conversations/{conversation_id}/chat", json={"message": user_message})
    assert response.status_code == 200
    assert response.json()["intent"] == expected_intent
