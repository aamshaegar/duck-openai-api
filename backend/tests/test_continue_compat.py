import asyncio
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.extension_channel import extension_channel
from backend.app.main import app
from backend.app.models import ChatMessage
from backend.app.queue_manager import QueueManager
from backend.app.transcript import convert_messages_to_prompt


def test_text_parts_are_accepted():
    prompt = convert_messages_to_prompt([
        ChatMessage(role="user", content=[{"type": "text", "text": "Hello "}, {"type": "text", "text": "there"}])
    ])
    assert prompt == "Hello there"


def test_conversation_prompt_asks_for_markdown():
    prompt = convert_messages_to_prompt([
        ChatMessage(role="system", content="s"), ChatMessage(role="user", content="u")
    ])
    assert "Markdown" in prompt


def test_error_after_streaming_started_reaches_the_client():
    with TestClient(app) as client:
        settings = app.state.settings
        with client.websocket_connect(f"/ws/extension?token={settings.extension_auth_secret}") as ws:
            ws.send_text(json.dumps({"type": "STATUS_UPDATE", "payload": {"tab_found": True}}))
            time.sleep(0.05)

            def fail_job():
                request_id = json.loads(ws.receive_text())["payload"]["request_id"]
                for kind, extra in (("JOB_CHUNK", {"delta": "partial"}),
                                    ("JOB_ERROR", {"code": "duck_ui_changed", "message": "Layout changed"})):
                    ws.send_text(json.dumps({"type": kind, "payload": {"request_id": request_id, **extra}}))

            worker = threading.Thread(target=fail_job)
            worker.start()
            res = client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"},
                json={"model": "gpt-6-luna", "stream": True, "messages": [{"role": "user", "content": "x"}]},
            )
            worker.join()

    events = [line[6:] for line in res.text.split("\n\n") if line]
    assert json.loads(events[-2])["error"]["message"] == "Layout changed"
    assert events[-1] == "[DONE]"


@pytest.fixture
def queue(monkeypatch):
    async def start_job(request_id, prompt, model, mode):
        return object()

    async def connected(timeout):
        return None

    monkeypatch.setattr(extension_channel, "start_job", start_job)
    monkeypatch.setattr(extension_channel, "wait_until_connected", connected)
    settings = Settings()
    settings.min_request_interval_seconds = 0
    return QueueManager(settings)


@pytest.mark.asyncio
async def test_releasing_twice_does_not_let_two_jobs_run(queue):
    first, _ = await queue.execute_job("a", "m")
    await queue.release_job(first)
    await queue.execute_job("b", "m")
    await queue.release_job(first)

    third = asyncio.create_task(queue.execute_job("c", "m"))
    await asyncio.sleep(0.05)
    assert not third.done()
    third.cancel()


@pytest.mark.asyncio
async def test_cancelling_a_queued_request_leaves_the_queue_intact(queue):
    first, _ = await queue.execute_job("a", "m")
    waiting = asyncio.create_task(queue.execute_job("b", "m"))
    await asyncio.sleep(0.02)
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    assert queue.queue_depth == 1
    await queue.release_job(first)
    assert queue.queue_depth == 0
