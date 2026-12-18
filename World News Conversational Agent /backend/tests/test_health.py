def test_root_endpoint_returns_success(client):
    response = client.get("/")
    assert response.status_code == 200
    assert isinstance(response.json(), dict)


def test_health_endpoint_returns_success(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "OK"
