import pytest
from backend.app.transcript import convert_messages_to_prompt
from backend.app.models import ChatMessage
from backend.app.errors import UnsupportedFeatureError, BridgeError

def test_single_user_message():
    messages = [ChatMessage(role="user", content="Hello Duck.ai")]
    prompt = convert_messages_to_prompt(messages)
    assert prompt == "Hello Duck.ai"

def test_multi_turn_transcript():
    messages = [
        ChatMessage(role="system", content="You are a helpful coding assistant."),
        ChatMessage(role="user", content="How do decorators work in Python?"),
        ChatMessage(role="assistant", content="Decorators wrap a function to extend its behavior."),
        ChatMessage(role="user", content="Give me a simple code example.")
    ]
    prompt = convert_messages_to_prompt(messages)
    assert "### SYSTEM INSTRUCTIONS ###" in prompt
    assert "You are a helpful coding assistant." in prompt
    assert "### PRIOR CONVERSATION HISTORY ###" in prompt
    assert "User: How do decorators work in Python?" in prompt
    assert "Assistant: Decorators wrap a function to extend its behavior." in prompt
    assert "### CURRENT USER REQUEST ###" in prompt
    assert "Give me a simple code example." in prompt
    assert "### INSTRUCTION TO ASSISTANT ###" in prompt

def test_reject_multimodal_content():
    messages = [ChatMessage(role="user", content=[{"type": "image_url", "url": "https://example.com/img.png"}])]
    with pytest.raises(UnsupportedFeatureError) as exc_info:
        convert_messages_to_prompt(messages)
    assert exc_info.value.code == "unsupported_feature"
    assert "Multimodal inputs" in exc_info.value.message

def test_empty_messages():
    with pytest.raises(BridgeError) as exc_info:
        convert_messages_to_prompt([])
    assert exc_info.value.status_code == 400

def test_exceed_max_chars():
    messages = [ChatMessage(role="user", content="A" * 500)]
    with pytest.raises(BridgeError) as exc_info:
        convert_messages_to_prompt(messages, max_chars=100)
    assert exc_info.value.code == "context_length_exceeded"
