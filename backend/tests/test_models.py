import pytest
from fastapi.testclient import TestClient
from backend.app.main import app

@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c

def test_list_models(client):
    settings = app.state.settings
    response = client.get(
        "/v1/models",
        headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["object"] == "list"
    model_ids = [m["id"] for m in data["data"]]
    assert "gpt-6-luna" in model_ids
    assert "duck/gpt-6-luna" in model_ids
