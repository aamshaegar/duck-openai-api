import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.agent_tools import ToolCallStream, build_tool_instructions, parse_tool_calls, select_tools
from backend.app.main import app
from backend.app.models import ChatMessage
from backend.app.transcript import convert_messages_to_prompt

TOOLS = [{"type": "function", "function": {
    "name": "read_file", "description": "Read a file",
    "parameters": {"type": "object", "properties": {"filepath": {"type": "string"}}, "required": ["filepath"]}}}]
FUNCTIONS = select_tools(TOOLS, None)
CALL = '```tool_call\n{"name": "read_file", "arguments": {"filepath": "a.py"}}\n```'


def stream(text, size):
    parser = ToolCallStream(FUNCTIONS)
    out = "".join(parser.feed(text[i:i + size]) for i in range(0, len(text), size))
    rest, calls = parser.finish()
    return out, out + rest, calls


@pytest.mark.parametrize("size", [1, 3, 7, 500])
def test_stream_never_shows_a_tool_call_as_text(size):
    early, text, calls = stream(f"I'll look at it.\n\n{CALL}", size)
    assert text == "I'll look at it."
    assert "`" not in early
    assert json.loads(calls[0]["function"]["arguments"]) == {"filepath": "a.py"}


@pytest.mark.parametrize("size", [1, 4, 500])
def test_stream_leaves_normal_answers_unchanged(size):
    answer = "Use `x`:\n\n```python\nprint(1)\n```\n\nDone."
    assert stream(answer, size)[1:] == (answer, [])


@pytest.mark.parametrize("block", [
    '```tool_call\n{"name": "read_file", "arguments": \n```',
    '```tool_call\n{"name": "delete_everything", "arguments": {}}\n```',
    f'{CALL}\n\n```tool_call\nnot json\n```',
    '```tool_call\n{"name": "read_file", "arguments": {"filepath": "a.p',
    '```tool_call\n{"name": "read_file", "arguments": {}} and more text',
])
def test_invalid_calls_are_shown_not_run(block):
    assert parse_tool_calls(block, FUNCTIONS) == (block, [])


def test_garbled_closing_fence_after_complete_request():
    text, calls = parse_tool_calls(f"{CALL}burugburu\n````", FUNCTIONS)
    assert text == "" and len(calls) == 1


def test_calls_come_from_the_final_text_not_the_streamed_pieces():
    parser = ToolCallStream(FUNCTIONS)
    parser.feed(CALL.replace("a.py", "```.py"))
    calls = parser.finish(CALL)[1]
    assert json.loads(calls[0]["function"]["arguments"]) == {"filepath": "a.py"}


def test_several_calls_and_code_containing_fences():
    body = json.dumps({"name": "read_file", "arguments": {"filepath": "```js\nx\n```"}})
    text, calls = parse_tool_calls(f"{CALL}\n\n````tool_call\n{body}\n````", FUNCTIONS)
    assert text == "" and len(calls) == 2
    assert json.loads(calls[1]["function"]["arguments"])["filepath"] == "```js\nx\n```"


@pytest.mark.parametrize("body", [
    '[{"name": "read_file", "arguments": {"filepath": "a.py"}}, {"name": "read_file", "arguments": {"filepath": "b.py"}}]',
    '{"name": "read_file", "arguments": {"filepath": "a.py"}}\n{"name": "read_file", "arguments": {"filepath": "b.py"}}',
])
@pytest.mark.parametrize("size", [1, 500])
def test_several_requests_in_one_block(body, size):
    early, text, calls = stream(f"```tool_call\n{body}\n```", size)
    assert early == text == ""
    assert [json.loads(c["function"]["arguments"])["filepath"] for c in calls] == ["a.py", "b.py"]


@pytest.mark.parametrize("body", [
    "[]",
    '[{"name": "read_file", "arguments": {}}, {"name": "delete_everything", "arguments": {}}]',
    '{"name": "read_file", "arguments": {}}\n{"name": "read_file", "argum',
])
def test_one_bad_request_in_a_block_stops_them_all(body):
    block = f"```tool_call\n{body}\n```"
    assert parse_tool_calls(block, FUNCTIONS) == (block, [])


def test_instructions_ask_to_combine_only_independent_actions():
    rules = build_tool_instructions(FUNCTIONS)
    assert "as few replies as you can" in rules
    assert "change before you test" in rules


def test_tool_choice():
    assert select_tools(TOOLS, "none") == []
    assert select_tools(TOOLS, {"type": "function", "function": {"name": "other"}}) == []


def conversation(*results):
    messages = [ChatMessage(role="user", content="Fix a.py")]
    for i, result in enumerate(results):
        messages += [
            ChatMessage(role="assistant", content=None, tool_calls=[{
                "id": f"c{i}", "type": "function",
                "function": {"name": "read_file", "arguments": '{"filepath": "a.py"}'}}]),
            ChatMessage(role="tool", tool_call_id=f"c{i}", content=result),
        ]
    return messages


def test_history_includes_calls_and_results():
    prompt = convert_messages_to_prompt(conversation("print(1)"), tool_instructions="TOOLS HERE")
    assert "TOOLS HERE" in prompt and CALL in prompt
    assert "Output of read_file:\nprint(1)" in prompt
    assert "write every action you can now decide on" in prompt


def test_long_conversation_shortens_old_results_but_keeps_the_new_one():
    prompt = convert_messages_to_prompt(conversation("A" * 3000, "B" * 3000), max_chars=5000)
    assert "A" * 301 not in prompt and "Rest removed" in prompt
    assert "B" * 3000 in prompt


@pytest.mark.parametrize("streaming", [True, False])
def test_tool_call_reaches_the_client(streaming):
    with TestClient(app) as client:
        settings = app.state.settings
        original, settings.agent_mode = settings.agent_mode, True
        try:
            with client.websocket_connect(f"/ws/extension?token={settings.extension_auth_secret}") as ws:
                ws.send_text(json.dumps({"type": "STATUS_UPDATE", "payload": {"tab_found": True}}))
                time.sleep(0.05)

                def answer():
                    job = json.loads(ws.receive_text())["payload"]
                    assert "read_file" in job["prompt"]
                    for kind, extra in (("JOB_CHUNK", {"delta": CALL}), ("JOB_COMPLETE", {"full_text": CALL})):
                        ws.send_text(json.dumps({"type": kind, "payload": {"request_id": job["request_id"], **extra}}))

                worker = threading.Thread(target=answer)
                worker.start()
                res = client.post(
                    "/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.duck_bridge_api_key}"},
                    json={"model": "gpt-6-luna", "stream": streaming, "tools": TOOLS,
                          "messages": [{"role": "user", "content": "Read a.py"}]},
                )
                worker.join()
        finally:
            settings.agent_mode = original

    if streaming:
        choices = [json.loads(e[6:])["choices"][0] for e in res.text.split("\n\n") if e and "[DONE]" not in e]
        calls = next(c["delta"]["tool_calls"] for c in choices if c["delta"].get("tool_calls"))
        assert choices[-1]["finish_reason"] == "tool_calls"
    else:
        choice = res.json()["choices"][0]
        calls = choice["message"]["tool_calls"]
        assert choice["finish_reason"] == "tool_calls"
    assert calls[0]["function"]["name"] == "read_file"
