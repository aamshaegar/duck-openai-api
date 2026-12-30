import time
from typing import List, Optional, Union, Dict, Any, Literal
from pydantic import BaseModel, Field

# --- Health Check Schemas ---

class HealthzResponse(BaseModel):
    status: str = "ok"
    version: str = "1.0.0"
    extension_connected: bool = False
    duck_tab_found: bool = False
    detected_model: Optional[str] = None
    auth_required: bool = False
    rate_limited: bool = False
    current_state: Literal[
        "server_running",
        "extension_disconnected",
        "extension_connected_no_tab",
        "waiting_for_manual_auth",
        "ready",
        "processing_request",
        "usage_limit_reached"
    ] = "server_running"
    active_queue_size: int = 0
    details: Optional[str] = None

# --- OpenAI Model Discovery Schemas ---

class ModelCard(BaseModel):
    id: str
    object: str = "model"
    created: int = Field(default_factory=lambda: int(time.time()))
    owned_by: str = "duck.ai"
    permission: List[Dict[str, Any]] = []
    root: Optional[str] = None
    parent: Optional[str] = None
    name: Optional[str] = None
    expected_cost: Optional[str] = None
    plan: Optional[str] = None
    mode: Optional[str] = None

class ModelListResponse(BaseModel):
    object: str = "list"
    data: List[ModelCard]

# --- OpenAI Chat Completion Request Schemas ---

class ChatMessage(BaseModel):
    role: Literal["system", "developer", "user", "assistant", "tool"]
    content: Union[str, Any] = None
    name: Optional[str] = None
    tool_calls: Optional[List[Dict[str, Any]]] = None
    tool_call_id: Optional[str] = None

class ChatCompletionRequest(BaseModel):
    model: str
    messages: List[ChatMessage]
    stream: Optional[bool] = False
    stream_options: Optional[Dict[str, Any]] = None
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    n: Optional[int] = 1
    max_tokens: Optional[int] = None
    stop: Optional[Union[str, List[str]]] = None
    presence_penalty: Optional[float] = None
    frequency_penalty: Optional[float] = None
    user: Optional[str] = None
    reasoning_effort: Optional[str] = None

    # Unsupported features that must be explicitly checked
    tools: Optional[List[Dict[str, Any]]] = None
    tool_choice: Optional[Union[str, Dict[str, Any]]] = None
    functions: Optional[List[Dict[str, Any]]] = None
    function_call: Optional[Union[str, Dict[str, Any]]] = None
    response_format: Optional[Dict[str, Any]] = None

    model_config = {"extra": "ignore"}

# --- OpenAI Chat Completion Response Schemas ---

class ChatChoiceMessage(BaseModel):
    role: str = "assistant"
    content: str

class ChatChoice(BaseModel):
    index: int = 0
    message: ChatChoiceMessage
    finish_reason: Optional[str] = "stop"

class UsageInfo(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    expected_cost: str = "unknown"  # Duck.ai's published cost level for the model
    mode: Optional[str] = None  # None if the model has no modes
    is_estimated: bool = True
    estimation_note: str = "Estimated character count approximation (4 chars/token)"

class ChatCompletionResponse(BaseModel):
    id: str
    object: str = "chat.completion"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str = "gpt-6-luna"
    choices: List[ChatChoice]
    usage: UsageInfo

# --- OpenAI Streaming Chunk Schemas ---

class DeltaContent(BaseModel):
    role: Optional[str] = None
    content: Optional[str] = None

class StreamingChoice(BaseModel):
    index: int = 0
    delta: DeltaContent
    finish_reason: Optional[str] = None

class ChatCompletionChunk(BaseModel):
    id: str
    object: str = "chat.completion.chunk"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str = "gpt-6-luna"
    choices: List[StreamingChoice]
