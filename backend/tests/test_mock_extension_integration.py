import json
import threading
import time
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.extension_channel import extension_channel

@pytest.fixture
def test_setup():
    # Reset extension channel state before each test
    extension_channel.rate_limited = False
    extension_channel.auth_required = False
    extension_channel.tab_found = False
    extension_channel.is_connected = False
    with TestClient(app) as client:
        settings = app.state.settings
        yield client, settings

def test_healthz_disconnected(test_setup):
    client, _ = test_setup
    res = client.get("/healthz")
    assert res.status_code == 200
    data = res.json()
    assert data["extension_connected"] is False
    assert data["current_state"] == "extension_disconnected"

def test_mock_extension_chat_completions(test_setup):
    client, settings = test_setup
    ws_url = f"/ws/extension?token={settings.extension_auth_secret}"

    with client.websocket_connect(ws_url) as ws:
        # 1. Announce ready tab
        ws.send_text(json.dumps({
            "type": "STATUS_UPDATE",
            "payload": {
                "tab_found": True,
                "detected_model": "GPT-6 Luna",
                "auth_required": False,
                "rate_limited": False,
                "details": "Ready"
            }
        }))
        time.sleep(0.05)

        # Verify ready
        health_res = client.get("/healthz")
        assert health_res.json()["current_state"] == "ready"

        # 2. Test Non-Streaming Chat Completion
        def handle_non_streaming():
            raw_msg = ws.receive_text()
            msg = json.loads(raw_msg)
            if msg.get("type") == "START_JOB":
                req_id = msg["payload"]["request_id"]
                ws.send_text(json.dumps({
                    "type": "JOB_CHUNK",
                    "payload": {"request_id": req_id, "delta": "Decorators wrap functions."}
                }))
                ws.send_text(json.dumps({
                    "type": "JOB_COMPLETE",
                    "payload": {
                        "request_id": req_id,
                        "full_text": "Decorators wrap functions.",
                        "finish_reason": "stop"
                    }
                }))

        worker_thread = threading.Thread(target=handle_non_streaming)
        worker_thread.start()

        chat_res = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"},
            json={
                "model": "gpt-6-luna",
                "messages": [{"role": "user", "content": "Explain decorators"}],
                "stream": False
            }
        )
        worker_thread.join()

        assert chat_res.status_code == 200
        chat_data = chat_res.json()
        assert chat_data["choices"][0]["message"]["content"] == "Decorators wrap functions."
        assert chat_data["choices"][0]["finish_reason"] == "stop"

        # 3. Test Streaming Chat Completion
        def handle_streaming():
            raw_msg = ws.receive_text()
            msg = json.loads(raw_msg)
            if msg.get("type") == "START_JOB":
                req_id = msg["payload"]["request_id"]
                ws.send_text(json.dumps({
                    "type": "JOB_CHUNK",
                    "payload": {"request_id": req_id, "delta": "Hello "}
                }))
                ws.send_text(json.dumps({
                    "type": "JOB_CHUNK",
                    "payload": {"request_id": req_id, "delta": "from Luna!"}
                }))
                ws.send_text(json.dumps({
                    "type": "JOB_COMPLETE",
                    "payload": {
                        "request_id": req_id,
                        "full_text": "Hello from Luna!",
                        "finish_reason": "stop"
                    }
                }))

        stream_thread = threading.Thread(target=handle_streaming)
        stream_thread.start()

        stream_res = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"},
            json={
                "model": "gpt-6-luna",
                "messages": [{"role": "user", "content": "Say hello"}],
                "stream": True
            }
        )
        stream_thread.join()

        assert stream_res.status_code == 200
        assert "text/event-stream" in stream_res.headers["content-type"]
        sse_lines = stream_res.text.strip().split("\n\n")
        assert len(sse_lines) >= 4
        assert sse_lines[-1] == "data: [DONE]"

def test_mock_extension_rate_limit_error(test_setup):
    client, settings = test_setup
    ws_url = f"/ws/extension?token={settings.extension_auth_secret}"

    with client.websocket_connect(ws_url) as ws:
        ws.send_text(json.dumps({
            "type": "STATUS_UPDATE",
            "payload": {"tab_found": True, "detected_model": "GPT-6 Luna"}
        }))
        time.sleep(0.05)

        def handle_rate_limit():
            raw_msg = ws.receive_text()
            msg = json.loads(raw_msg)
            if msg.get("type") == "START_JOB":
                req_id = msg["payload"]["request_id"]
                ws.send_text(json.dumps({
                    "type": "JOB_ERROR",
                    "payload": {
                        "request_id": req_id,
                        "code": "duck_rate_limited",
                        "message": "Daily quota exceeded"
                    }
                }))

        t = threading.Thread(target=handle_rate_limit)
        t.start()

        res = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"},
            json={
                "model": "gpt-6-luna",
                "messages": [{"role": "user", "content": "Test quota"}],
                "stream": False
            }
        )
        t.join()

        assert res.status_code == 429
        assert res.json()["error"]["code"] == "duck_rate_limited"

def test_mock_extension_ui_changed_error(test_setup):
    client, settings = test_setup
    ws_url = f"/ws/extension?token={settings.extension_auth_secret}"

    with client.websocket_connect(ws_url) as ws:
        ws.send_text(json.dumps({
            "type": "STATUS_UPDATE",
            "payload": {"tab_found": True, "detected_model": "GPT-6 Luna"}
        }))
        time.sleep(0.05)

        def handle_ui_changed():
            raw_msg = ws.receive_text()
            msg = json.loads(raw_msg)
            if msg.get("type") == "START_JOB":
                req_id = msg["payload"]["request_id"]
                ws.send_text(json.dumps({
                    "type": "JOB_ERROR",
                    "payload": {
                        "request_id": req_id,
                        "code": "duck_ui_changed",
                        "message": "Model picker button not found"
                    }
                }))

        t = threading.Thread(target=handle_ui_changed)
        t.start()

        res = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"},
            json={
                "model": "gpt-6-luna",
                "messages": [{"role": "user", "content": "Test selector"}],
                "stream": False
            }
        )
        t.join()

        assert res.status_code == 502
        assert res.json()["error"]["code"] == "duck_ui_changed"

def test_extension_disconnect_during_request(test_setup):
    client, settings = test_setup
    ws_url = f"/ws/extension?token={settings.extension_auth_secret}"

    with client.websocket_connect(ws_url) as ws:
        ws.send_text(json.dumps({
            "type": "STATUS_UPDATE",
            "payload": {"tab_found": True, "detected_model": "GPT-6 Luna"}
        }))
        time.sleep(0.05)

        def disconnect_worker():
            raw_msg = ws.receive_text()
            ws.close()

        disc_thread = threading.Thread(target=disconnect_worker)
        disc_thread.start()

        res = client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"},
            json={
                "model": "gpt-6-luna",
                "messages": [{"role": "user", "content": "Disconnect test"}],
                "stream": False
            }
        )
        disc_thread.join()

        assert res.status_code == 503
        assert res.json()["error"]["code"] == "extension_disconnected"
