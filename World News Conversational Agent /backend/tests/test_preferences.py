def _create_conversation(client) -> str:
    response = client.post("/conversations")
    assert response.status_code == 200
    return response.json()["conversation_id"]


def test_valid_preferences_are_saved(client):
    conversation_id = _create_conversation(client)
    response = client.patch(
        f"/conversations/{conversation_id}/preferences",
        json={
            "topics": ["Technology", "Finance"],
            "summary_style": "Detailed",
            "country": "India",
            "country_code": "in",
            "limit": 5,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["ready"] is True
    assert data["preferences"]["topics"] == ["Technology", "Finance"]
    assert data["preferences"]["country_code"] == "in"


def test_invalid_topic_is_rejected(client):
    conversation_id = _create_conversation(client)
    response = client.patch(f"/conversations/{conversation_id}/preferences", json={"topics": ["Invalid"]})
    assert response.status_code == 400


def test_invalid_summary_style_is_rejected(client):
    conversation_id = _create_conversation(client)
    response = client.patch(f"/conversations/{conversation_id}/preferences", json={"summary_style": "Long"})
    assert response.status_code == 400


def test_invalid_limit_is_rejected(client):
    conversation_id = _create_conversation(client)
    response = client.patch(f"/conversations/{conversation_id}/preferences", json={"limit": 20})
    assert response.status_code == 400


def test_iran_country_code_is_accepted(client):
    conversation_id = _create_conversation(client)
    response = client.patch(
        f"/conversations/{conversation_id}/preferences",
        json={"topics": ["Politics"], "summary_style": "Simple", "country": "Iran", "country_code": "ir", "limit": 5},
    )
    assert response.status_code == 200
    assert response.json()["preferences"]["country_code"] == "ir"
