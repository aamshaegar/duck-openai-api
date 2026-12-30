import json
import time
from typing import Any, Dict, List, Optional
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

def make_tool_calls_chunk(completion_id: str, tool_calls: List[Dict[str, Any]], model: str = "gpt-6-luna") -> str:
    return format_sse(json.dumps({
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [{
            "index": 0,
            "delta": {"tool_calls": [{"index": i, **call} for i, call in enumerate(tool_calls)]},
            "finish_reason": None
        }]
    }))

def make_usage_chunk(completion_id: str, usage: Dict[str, Any], model: str) -> str:
    """The extra last chunk OpenAI sends for stream_options.include_usage."""
    return format_sse(json.dumps({
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [],
        "usage": usage
    }))

def make_error_chunk(error: Dict[str, Any]) -> str:
    """Report a failure after streaming began, when the HTTP status is already sent."""
    return format_sse(json.dumps(error))

def make_done_chunk() -> str:
    return "data: [DONE]\n\n"
