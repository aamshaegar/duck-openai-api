import json
import pytest
from backend.app.streaming import (
    make_role_chunk,
    make_content_chunk,
    make_final_chunk,
    make_done_chunk
)
from backend.app.queue_manager import QueueManager
from backend.app.config import Settings
from backend.app.errors import QueueFullError

def test_sse_chunk_formats():
    # Role chunk
    role_chunk_raw = make_role_chunk("test-123", "gpt-6-luna")
    assert role_chunk_raw.startswith("data: ")
    assert role_chunk_raw.endswith("\n\n")
    role_data = json.loads(role_chunk_raw[6:-2])
    assert role_data["id"] == "test-123"
    assert role_data["choices"][0]["delta"]["role"] == "assistant"

    # Content chunk
    content_chunk_raw = make_content_chunk("test-123", "Hello world", "gpt-6-luna")
    content_data = json.loads(content_chunk_raw[6:-2])
    assert content_data["choices"][0]["delta"]["content"] == "Hello world"
    assert content_data["choices"][0]["finish_reason"] is None

    # Final chunk
    final_chunk_raw = make_final_chunk("test-123", "stop", "gpt-6-luna")
    final_data = json.loads(final_chunk_raw[6:-2])
    assert final_data["choices"][0]["finish_reason"] == "stop"

    # Done chunk
    assert make_done_chunk() == "data: [DONE]\n\n"

@pytest.mark.asyncio
async def test_queue_full_error():
    settings = Settings()
    settings.queue_max_size = 1
    qm = QueueManager(settings)

    # Artificially set queue depth to max
    qm._current_queue_depth = 1

    with pytest.raises(QueueFullError):
        await qm.execute_job("prompt", "gpt-6-luna")
