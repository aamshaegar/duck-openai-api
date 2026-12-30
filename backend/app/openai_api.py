import asyncio
import logging
import time
from typing import AsyncGenerator, Optional, Set, Tuple
from fastapi import APIRouter, Request, Depends
from fastapi.responses import JSONResponse, StreamingResponse

from .config import Settings, get_settings
from .auth import verify_api_key
from .models import (
    ModelListResponse,
    ModelCard,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatChoice,
    ChatChoiceMessage,
    UsageInfo,
)
from .errors import (
    UnsupportedModelError,
    UnsupportedFeatureError,
    UnsupportedParameterError,
    RequestTimeoutError,
    BridgeError,
)
from .agent_tools import ToolCallStream, build_tool_instructions, parse_tool_calls, select_tools
from .transcript import convert_messages_to_prompt
from .model_catalog import (
    CATALOG,
    MODES,
    SELECTED_MODEL,
    UNKNOWN_COST,
    expected_cost,
    find_model,
    resolve_mode,
    split_mode,
    usage_tally,
    with_mode,
)
from .queue_manager import QueueManager
from .extension_channel import extension_channel
from .streaming import (
    make_role_chunk,
    make_content_chunk,
    make_final_chunk,
    make_error_chunk,
    make_tool_calls_chunk,
    make_usage_chunk,
    make_done_chunk,
)

logger = logging.getLogger("duck_bridge.openai_api")

router = APIRouter(prefix="/v1")
# Keeps fire-and-forget tasks referenced until they finish
_background_tasks: Set[asyncio.Task] = set()

CREATED_TIMESTAMP = 1729000000
# About the point where resending a conversation costs more than most questions in it
LONG_CONVERSATION_TOKENS = 3000

def get_queue_manager(request: Request) -> QueueManager:
    return request.app.state.queue_manager

@router.get("/models", response_model=ModelListResponse)
async def list_models(
    request: Request,
    settings: Settings = Depends(get_settings)
) -> ModelListResponse:
    verify_api_key(request, settings)

    entries = [(m.id, m) for m in CATALOG] + [("duck/gpt-6-luna", CATALOG[0])]
    models = [
        ModelCard(id=with_mode(name, mode), created=CREATED_TIMESTAMP, root=m.page_id, name=m.name,
                  expected_cost=expected_cost(m.cost, mode), plan=m.plan, mode=mode)
        for name, m in entries for mode in m.modes or (None,)
    ]
    models += [
        ModelCard(id=with_mode(SELECTED_MODEL, mode), created=CREATED_TIMESTAMP, mode=mode,
                  name="Model selected in the Duck.ai tab", expected_cost=expected_cost(UNKNOWN_COST, mode))
        for mode in MODES
    ]
    return ModelListResponse(data=models)

@router.get("/usage")
async def get_usage(request: Request, settings: Settings = Depends(get_settings)):
    """Today's requests and their expected cost."""
    verify_api_key(request, settings)
    return usage_tally.snapshot()

def finish_usage(request_id: str, requested: str, reported: Optional[str], mode: Optional[str],
                 prompt: str, answer: str) -> Tuple[str, UsageInfo]:
    """Work out which model answered and what it is expected to cost, and add it to the tally."""
    model = find_model(reported) or find_model(requested)
    # Duck.ai may have models newer than the catalog; report those by their own name
    name = reported if reported and not find_model(reported) else model.id if model else requested
    cost = expected_cost(model.cost if model and name == model.id else UNKNOWN_COST, mode)
    name = with_mode(name, mode)
    prompt_tokens = max(1, len(prompt) // 4)
    completion_tokens = max(1, len(answer) // 4)
    usage_tally.record(request_id, name, cost, prompt_tokens, completion_tokens)
    today = usage_tally.snapshot()
    logger.info("Answered by %s | expected cost: %s | tokens: about %d sent + %d received | today: %d requests, %d tokens",
                name, cost, prompt_tokens, completion_tokens, today["requests"], today["total_tokens"])
    if prompt_tokens >= LONG_CONVERSATION_TOKENS:
        logger.info("This conversation is long, and all of it is sent every time. "
                    "Start a new chat when you change topic to use less of your Duck.ai limit.")
    return name, UsageInfo(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                           total_tokens=prompt_tokens + completion_tokens, expected_cost=cost, mode=mode)

@router.post("/chat/completions")
async def create_chat_completion(
    chat_request: ChatCompletionRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    queue_manager: QueueManager = Depends(get_queue_manager)
):
    verify_api_key(request, settings)

    # 1. Model Validation
    raw_model, mode_suffix = split_mode(chat_request.model)
    if raw_model.removeprefix("duck/") == SELECTED_MODEL:
        canonical_model = page_model = SELECTED_MODEL
    elif model := find_model(raw_model):
        canonical_model, page_model = model.id, model.page_id
    else:
        logger.warning("Unsupported model requested: %s", raw_model)
        raise UnsupportedModelError(raw_model, [m.id for m in CATALOG] + [SELECTED_MODEL])

    mode = resolve_mode(mode_suffix, chat_request.reasoning_effort)
    if mode is None:
        raise UnsupportedParameterError(
            "mode", f"Use a model name ending in one of {', '.join(':' + m for m in MODES)}, "
                    "or reasoning_effort none, minimal, low, medium or high.")

    # 2. Reject Unsupported Features Honestly
    functions = []
    if settings.agent_mode:
        functions = select_tools(chat_request.tools, chat_request.tool_choice)
    elif chat_request.tools or chat_request.tool_choice:
        raise UnsupportedFeatureError(
            "tools",
            "Native tool/function calling is not supported by the Duck.ai bridge. "
            "Use Chat mode in your client, or restart the bridge with 'make agent' to turn on agent mode."
        )

    if chat_request.functions or chat_request.function_call:
        raise UnsupportedFeatureError(
            "functions",
            "Native function calling is not supported by Duck.ai."
        )

    if chat_request.response_format and chat_request.response_format.get("type") == "json_schema":
        raise UnsupportedFeatureError(
            "json_schema",
            "Structured outputs with JSON schema enforcement are not natively supported by the Duck.ai UI."
        )

    # 3. Check Sampling Parameters against Strict Mode
    unsupported_params_provided = []
    if chat_request.temperature is not None and chat_request.temperature != 1.0:
        unsupported_params_provided.append(f"temperature={chat_request.temperature}")
    if chat_request.top_p is not None and chat_request.top_p != 1.0:
        unsupported_params_provided.append(f"top_p={chat_request.top_p}")
    if chat_request.presence_penalty is not None and chat_request.presence_penalty != 0.0:
        unsupported_params_provided.append(f"presence_penalty={chat_request.presence_penalty}")
    if chat_request.frequency_penalty is not None and chat_request.frequency_penalty != 0.0:
        unsupported_params_provided.append(f"frequency_penalty={chat_request.frequency_penalty}")
    if chat_request.stop is not None:
        unsupported_params_provided.append(f"stop={chat_request.stop}")

    if unsupported_params_provided:
        if settings.strict_compatibility_mode:
            raise UnsupportedParameterError(
                ", ".join(unsupported_params_provided),
                "Duck.ai browser UI does not provide controls to adjust sampling parameters or stop sequences."
            )
        else:
            logger.info(
                "Ignored approximate parameters in non-strict mode: %s",
                ", ".join(unsupported_params_provided)
            )

    # 4. Message transcript serialization
    serialized_prompt = convert_messages_to_prompt(
        messages=chat_request.messages,
        max_chars=settings.max_prompt_chars,
        tool_instructions=build_tool_instructions(functions) if functions else None,
        must_call=chat_request.tool_choice == "required" or isinstance(chat_request.tool_choice, dict)
    )

    # 5. Acquire Turn in Queue & Launch Job
    request_id, job = await queue_manager.execute_job(
        prompt=serialized_prompt,
        model=page_model,
        mode=mode
    )

    # 6. Handle Streaming vs Non-Streaming
    if chat_request.stream:
        tool_stream = ToolCallStream(functions) if functions else None

        async def event_generator() -> AsyncGenerator[str, None]:
            try:
                # Yield initial role chunk
                yield make_role_chunk(request_id, canonical_model)

                start_time = time.time()
                while True:
                    remaining_timeout = settings.request_timeout_seconds - (time.time() - start_time)
                    if remaining_timeout <= 0:
                        raise RequestTimeoutError()

                    try:
                        event = await asyncio.wait_for(
                            job.stream_queue.get(),
                            timeout=min(remaining_timeout, 30.0)
                        )
                    except asyncio.TimeoutError:
                        if time.time() - start_time >= settings.request_timeout_seconds:
                            raise RequestTimeoutError()
                        continue

                    event_type = event.get("type")
                    if event_type == "CHUNK":
                        delta_text = event.get("delta", "")
                        if tool_stream:
                            delta_text = tool_stream.feed(delta_text)
                        if delta_text:
                            yield make_content_chunk(request_id, delta_text, canonical_model)

                    elif event_type == "COMPLETE":
                        finish_reason = event.get("finish_reason", "stop")
                        if tool_stream:
                            rest, tool_calls = tool_stream.finish(event.get("full_text", ""))
                            if rest:
                                yield make_content_chunk(request_id, rest, canonical_model)
                            if tool_calls:
                                yield make_tool_calls_chunk(request_id, tool_calls, canonical_model)
                                finish_reason = "tool_calls"
                        yield make_final_chunk(request_id, finish_reason, canonical_model)
                        used_model, usage = finish_usage(
                            request_id, canonical_model, event.get("model"), event.get("mode"), serialized_prompt, event.get("full_text", ""))
                        if (chat_request.stream_options or {}).get("include_usage"):
                            yield make_usage_chunk(request_id, usage.model_dump(), used_model)
                        yield make_done_chunk()
                        break

                    elif event_type == "ERROR":
                        err = event.get("error")
                        logger.error("Job %s encountered error: %s", request_id, err)
                        if isinstance(err, BridgeError):
                            raise err
                        raise BridgeError(str(err), code="browser_job_failed", status_code=500)

            except asyncio.CancelledError:
                logger.info("Client disconnected during stream for %s, cancelling browser job", request_id)
                # Separate task: awaiting here would be cancelled along with the request
                task = asyncio.create_task(extension_channel.cancel_job(request_id))
                _background_tasks.add(task)
                task.add_done_callback(_background_tasks.discard)
                raise
            except Exception as e:
                logger.error("Streaming error for %s: %s", request_id, e)
                if isinstance(e, RequestTimeoutError):
                    await extension_channel.cancel_job(request_id)
                if not isinstance(e, BridgeError):
                    e = BridgeError("Internal error while streaming.", code="internal_server_error", status_code=500, error_type="api_error")
                yield make_error_chunk(e.to_dict())
                yield make_done_chunk()
            finally:
                await queue_manager.release_job(request_id)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no"
            }
        )

    else:
        # Non-streaming execution
        try:
            start_time = time.time()
            full_response_text = ""
            finish_reason = "stop"
            reported_model = reported_mode = None

            while True:
                if await request.is_disconnected():
                    logger.info("Client disconnected during completion for %s, cancelling browser job", request_id)
                    await extension_channel.cancel_job(request_id)
                    raise BridgeError("Client disconnected before completion finished.", code="client_closed_request", status_code=499)

                remaining_timeout = settings.request_timeout_seconds - (time.time() - start_time)
                if remaining_timeout <= 0:
                    raise RequestTimeoutError()

                try:
                    event = await asyncio.wait_for(
                        job.stream_queue.get(),
                        timeout=min(remaining_timeout, 2.0)
                    )
                except asyncio.TimeoutError:
                    if time.time() - start_time >= settings.request_timeout_seconds:
                        raise RequestTimeoutError()
                    continue

                event_type = event.get("type")
                if event_type == "COMPLETE":
                    full_response_text = event.get("full_text", "")
                    finish_reason = event.get("finish_reason", "stop")
                    reported_model, reported_mode = event.get("model"), event.get("mode")
                    break
                elif event_type == "ERROR":
                    err = event.get("error")
                    if isinstance(err, BridgeError):
                        raise err
                    raise BridgeError(str(err), code="browser_job_failed", status_code=500)

            used_model, usage = finish_usage(
                request_id, canonical_model, reported_model, reported_mode, serialized_prompt, full_response_text)

            response = ChatCompletionResponse(
                id=request_id,
                model=used_model,
                choices=[
                    ChatChoice(
                        index=0,
                        message=ChatChoiceMessage(
                            role="assistant",
                            content=full_response_text
                        ),
                        finish_reason=finish_reason
                    )
                ],
                usage=usage
            )
            if functions:
                content, tool_calls = parse_tool_calls(full_response_text, functions)
                if tool_calls:
                    body = response.model_dump()
                    body["choices"][0]["message"] = {
                        "role": "assistant", "content": content or None, "tool_calls": tool_calls
                    }
                    body["choices"][0]["finish_reason"] = "tool_calls"
                    return JSONResponse(body)
            return response

        except RequestTimeoutError:
            await extension_channel.cancel_job(request_id)
            raise
        finally:
            await queue_manager.release_job(request_id)
