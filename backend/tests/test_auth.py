import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.config import get_settings

@pytest.fixture
def client():
    # Ensure settings are loaded
    get_settings()
    with TestClient(app) as c:
        yield c

def test_missing_api_key(client):
    response = client.get("/v1/models")
    assert response.status_code == 401
    data = response.json()
    assert data["error"]["code"] == "invalid_api_key"
    assert data["error"]["type"] == "authentication_error"

def test_invalid_api_key(client):
    response = client.get(
        "/v1/models",
        headers={"Authorization": "Bearer wrong-key"}
    )
    assert response.status_code == 401
    data = response.json()
    assert data["error"]["code"] == "invalid_api_key"

def test_malformed_auth_header(client):
    response = client.get(
        "/v1/models",
        headers={"Authorization": "Basic 12345"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_api_key"

def test_valid_api_key(client):
    settings = app.state.settings
    response = client.get(
        "/v1/models",
        headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["object"] == "list"
