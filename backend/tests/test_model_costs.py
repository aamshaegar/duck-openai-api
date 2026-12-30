import importlib.util
import json
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import openai_api
from backend.app.main import app
from backend.app.model_catalog import CATALOG, UsageTally

_spec = importlib.util.spec_from_file_location("usage_script", Path(__file__).parents[2] / "scripts/usage.py")
usage_script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(usage_script)


@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.setattr(openai_api, "usage_tally", UsageTally())
    with TestClient(app) as client:
        settings = app.state.settings
        monkeypatch.setattr(settings, "min_request_interval_seconds", 0)
        client.headers["Authorization"] = f"Bearer {settings.duck_bridge_api_key}"
        with client.websocket_connect(f"/ws/extension?token={settings.extension_auth_secret}") as ws:
            ws.send_text(json.dumps({"type": "STATUS_UPDATE", "payload": {"tab_found": True}}))
            time.sleep(0.05)

            def ask(model, reply=None, **extra):
                sent = {}

                def answer():
                    job = json.loads(ws.receive_text())["payload"]
                    sent.update(job)
                    kind, payload = reply or ("JOB_COMPLETE", {"full_text": "Hi there", "model": job["model"], "mode": job["mode"]})
                    ws.send_text(json.dumps({"type": kind, "payload": {"request_id": job["request_id"], **payload}}))

                worker = threading.Thread(target=answer)
                worker.start()
                res = client.post("/v1/chat/completions", json={
                    "model": model, "messages": [{"role": "user", "content": "x"}], **extra})
                worker.join()
                return sent, res

            yield client, ask


def test_every_model_is_listed_with_its_cost(bridge):
    client, _ = bridge
    listed = {m["id"]: m for m in client.get("/v1/models").json()["data"]}
    assert all(listed[m.id]["expected_cost"] == m.cost for m in CATALOG)
    assert "duck-selected" in listed


@pytest.mark.parametrize("requested, page_id, name, cost", [
    ("claude-haiku-5-5", "claude-haiku-5-5", "claude-haiku-5-5", "medium"),
    ("duck/gpt-oss-120b", "tinfoil/gpt-oss-120b", "gpt-oss-120b", "extra low"),
    ("tinfoil/gemma4-31b", "tinfoil/gemma4-31b", "gemma-4-31b", "extra low"),
])
def test_requested_model_reaches_the_tab_and_cost_is_reported(bridge, requested, page_id, name, cost):
    _, ask = bridge
    job, res = ask(requested)
    assert job["model"] == page_id
    assert res.json()["model"] == name
    assert res.json()["usage"]["expected_cost"] == cost


@pytest.mark.parametrize("used, name, cost", [
    ("gpt-5.4-mini", "gpt-5.4-mini", "low"), ("brand-new", "brand-new", "unknown"), (None, "duck-selected", "unknown")])
def test_selected_model_reports_what_the_tab_used(bridge, used, name, cost):
    _, ask = bridge
    job, res = ask("duck-selected", ("JOB_COMPLETE", {"full_text": "Hi", "model": used}))
    assert job["model"] == "duck-selected"
    assert (res.json()["model"], res.json()["usage"]["expected_cost"]) == (name, cost)


@pytest.mark.parametrize("include", [True, False])
def test_streaming_usage_is_sent_only_when_asked(bridge, include):
    _, ask = bridge
    _, res = ask("gpt-5.4-mini", stream=True, stream_options={"include_usage": include})
    events = [e[6:] for e in res.text.split("\n\n") if e]
    assert events[-1] == "[DONE]"
    last = json.loads(events[-2])
    if include:
        assert last["choices"] == [] and last["usage"]["expected_cost"] == "low"
    else:
        assert last["choices"][0]["finish_reason"] == "stop" and "usage" not in last


def test_unavailable_model_is_a_clear_error_and_not_counted(bridge):
    client, ask = bridge
    _, res = ask("gpt-6.2-sol", ("JOB_ERROR", {"code": "duck_model_unavailable", "message": "Needs a plan"}))
    assert res.status_code == 400 and res.json()["error"]["message"] == "Needs a plan"
    assert client.get("/v1/usage").json()["requests"] == 0


def test_usage_adds_up_by_model_and_cost(bridge):
    client, ask = bridge
    for model in ("gpt-6-luna", "gpt-6-luna", "claude-haiku-5-5"):
        ask(model)
    usage = client.get("/v1/usage").json()
    assert usage["requests_by_expected_cost"] == {"extra low": 2, "medium": 1}
    assert usage["models"]["gpt-6-luna"]["requests"] == 2


def test_usage_needs_the_api_key(bridge):
    client, _ = bridge
    assert client.get("/v1/usage", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_tally_restarts_on_a_new_day():
    tally = UsageTally()
    tally.record("r", "m", "low", 1, 1)
    tally._day = "2000-01-01"
    assert tally.snapshot()["requests"] == 0 and tally.snapshot()["recent"] == []


@pytest.mark.parametrize("model, extra, mode", [
    ("gpt-6-luna", {}, "fast"),
    ("gpt-6-luna:reasoning", {}, "reasoning"),
    ("duck/gpt-5.4-mini:extended", {}, "extended"),
    ("gpt-6-luna", {"reasoning_effort": "none"}, "fast"),
    ("gpt-6-luna", {"reasoning_effort": "medium"}, "reasoning"),
    ("gpt-6-luna", {"reasoning_effort": "high"}, "extended"),
    ("gpt-6-luna:fast", {"reasoning_effort": "high"}, "fast"),
    ("duck-selected", {}, "fast"),
])
def test_mode_is_fast_unless_asked_otherwise(bridge, model, extra, mode):
    _, ask = bridge
    job, _ = ask(model, **extra)
    assert job["mode"] == mode


def test_reasoning_is_reported_and_counted_as_costlier(bridge):
    client, ask = bridge
    ask("gpt-6-luna")
    body = ask("gpt-6-luna:reasoning")[1].json()
    assert body["model"] == "gpt-6-luna:reasoning"
    assert body["usage"]["mode"] == "reasoning"
    assert body["usage"]["expected_cost"] == "extra low, 2-5x for reasoning"
    assert set(client.get("/v1/usage").json()["models"]) == {"gpt-6-luna", "gpt-6-luna:reasoning"}


@pytest.mark.parametrize("model, extra", [("gpt-6-luna:turbo", {}), ("gpt-6-luna", {"reasoning_effort": "max"})])
def test_unknown_mode_is_rejected(bridge, model, extra):
    client, _ = bridge
    res = client.post("/v1/chat/completions", json={
        "model": model, "messages": [{"role": "user", "content": "x"}], **extra})
    assert res.status_code == 400


def test_modes_are_listed_only_where_they_exist(bridge):
    client, _ = bridge
    listed = {m["id"] for m in client.get("/v1/models").json()["data"]}
    assert {"gpt-6-luna:reasoning", "gpt-6.2-sol:extended", "duck-selected:reasoning"} <= listed
    assert not {"mistral-small-4:reasoning", "gpt-6-luna:extended"} & listed


def test_each_request_can_be_matched_to_its_tokens(bridge):
    client, ask = bridge
    plain = ask("gpt-6-luna")[1].json()
    streamed = ask("gpt-5.4-mini:reasoning", stream=True, stream_options={"include_usage": True})[1]
    last = json.loads([e for e in streamed.text.split("\n\n") if e][-2][6:])

    usage = client.get("/v1/usage").json()
    assert [r["id"] for r in usage["recent"]] == [plain["id"], last["id"]]
    for request, response in zip(usage["recent"], (plain, last)):
        assert request["model"] == response["model"]
        assert request["total_tokens"] == response["usage"]["total_tokens"] > 0
    assert usage["total_tokens"] == sum(r["total_tokens"] for r in usage["recent"])

    table = usage_script.format_usage(usage)
    assert "gpt-5.4-mini:reasoning" in table and "2 requests" in table
