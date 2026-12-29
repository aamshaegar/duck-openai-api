import json
import time
from typing import Any, Dict, Optional
from .models import ChatCompletionChunk, StreamingChoice, DeltaContent

def format_sse(data: str) -> str:
    return f"data: {data}\n\n"

def make_role_chunk(completion_id: str, model: str = "gpt-6-luna") -> str:
    chunk = ChatCompletionChunk(
        id=completion_id,
        created=int(time.time()),
        model=model,
        choices=[
            StreamingChoice(
                index=0,
                delta=DeltaContent(role="assistant", content=""),
                finish_reason=None
            )
        ]
    )
    return format_sse(chunk.model_dump_json())

def make_content_chunk(completion_id: str, content: str, model: str = "gpt-6-luna") -> str:
    chunk = ChatCompletionChunk(
        id=completion_id,
        created=int(time.time()),
        model=model,
        choices=[
            StreamingChoice(
                index=0,
                delta=DeltaContent(content=content),
                finish_reason=None
            )
        ]
    )
    return format_sse(chunk.model_dump_json())

def make_final_chunk(completion_id: str, finish_reason: str = "stop", model: str = "gpt-6-luna") -> str:
    chunk = ChatCompletionChunk(
        id=completion_id,
        created=int(time.time()),
        model=model,
        choices=[
            StreamingChoice(
                index=0,
                delta=DeltaContent(),
                finish_reason=finish_reason
            )
        ]
    )
    return format_sse(chunk.model_dump_json())

def make_error_chunk(error: Dict[str, Any]) -> str:
    """Report a failure after streaming began, when the HTTP status is already sent."""
    return format_sse(json.dumps(error))

def make_done_chunk() -> str:
    return "data: [DONE]\n\n"
