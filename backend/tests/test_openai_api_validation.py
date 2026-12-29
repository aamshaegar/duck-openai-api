import pytest
from fastapi.testclient import TestClient
from backend.app.main import app

@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c

def test_unsupported_model(client):
    settings = app.state.settings
    settings.agent_mode = False
    response = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"},
        json={
            "model": "claude-3-opus",
            "messages": [{"role": "user", "content": "hi"}]
        }
    )
    assert response.status_code == 400
    data = response.json()
    assert data["error"]["code"] == "unsupported_model"

def test_reject_tools_parameter(client):
    settings = app.state.settings
    settings.agent_mode = False
    response = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"},
        json={
            "model": "gpt-6-luna",
            "messages": [{"role": "user", "content": "What is the weather?"}],
            "tools": [{"type": "function", "function": {"name": "get_weather"}}]
        }
    )
    assert response.status_code == 400
    data = response.json()
    assert data["error"]["code"] == "unsupported_feature"
    assert "tools" in data["error"]["message"]

def test_reject_functions_parameter(client):
    settings = app.state.settings
    settings.agent_mode = False
    response = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"},
        json={
            "model": "gpt-6-luna",
            "messages": [{"role": "user", "content": "What is the weather?"}],
            "functions": [{"name": "get_weather"}]
        }
    )
    assert response.status_code == 400
    data = response.json()
    assert data["error"]["code"] == "unsupported_feature"

def test_reject_sampling_in_strict_mode(client):
    settings = app.state.settings
    settings.agent_mode = False
    settings.strict_compatibility_mode = True

    response = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"},
        json={
            "model": "gpt-6-luna",
            "messages": [{"role": "user", "content": "Test"}],
            "temperature": 0.2
        }
    )
    assert response.status_code == 400
    data = response.json()
    assert data["error"]["code"] == "unsupported_parameter"
