def test_new_conversation_flow(client):
    create_response = client.post("/conversations")
    assert create_response.status_code == 200
    conversation_id = create_response.json()["conversation_id"]
    assert client.get("/conversations").status_code == 200
    detail_response = client.get(f"/conversations/{conversation_id}")
    assert detail_response.status_code == 200


def test_globe_click_flow_saves_messages_and_articles(client, monkeypatch, sample_articles):
    from app.routers import conversations
    conversation_id = client.post("/conversations").json()["conversation_id"]

    def fake_country_category(country_code, category, limit=5):
        return {"status": "success", "results": sample_articles[:limit]}

    monkeypatch.setattr(conversations.news_service, "get_news_by_country_category", fake_country_category)
    response = client.post(
        f"/conversations/{conversation_id}/globe-click",
        json={"country": "Iran", "country_code": "ir", "lat": 32.4279, "lng": 53.6880},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["country_code"] == "ir"
    assert len(data["messages"]) == 2


def test_chat_memory_flow_with_mocked_agent(client, monkeypatch):
    from app.routers import conversations
    conversation_id = client.post("/conversations").json()["conversation_id"]

    async def fake_run_pipeline(session_id, message, preferences, config, context_messages=None):
        return {"intent": "chitchat", "reply": "Hi! I can help with news.", "articles": [], "trending": []}

    monkeypatch.setattr(conversations, "run_pipeline", fake_run_pipeline)
    assert client.post(f"/conversations/{conversation_id}/chat", json={"message": "Hi"}).status_code == 200
    assert client.post(f"/conversations/{conversation_id}/chat", json={"message": "What can you do?"}).status_code == 200
    detail = client.get(f"/conversations/{conversation_id}").json()
    assert len(detail["messages"]) == 4
