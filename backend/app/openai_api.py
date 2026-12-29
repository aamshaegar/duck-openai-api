import asyncio
import logging
import time
from typing import AsyncGenerator, Set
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
from .queue_manager import QueueManager
from .extension_channel import extension_channel
from .streaming import (
    make_role_chunk,
    make_content_chunk,
    make_final_chunk,
    make_error_chunk,
    make_tool_calls_chunk,
    make_done_chunk,
)

logger = logging.getLogger("duck_bridge.openai_api")

router = APIRouter(prefix="/v1")
# Keeps fire-and-forget tasks referenced until they finish
_background_tasks: Set[asyncio.Task] = set()

SUPPORTED_MODELS = {"gpt-6-luna", "duck/gpt-6-luna"}

def get_queue_manager(request: Request) -> QueueManager:
    return request.app.state.queue_manager

@router.get("/models", response_model=ModelListResponse)
async def list_models(
    request: Request,
    settings: Settings = Depends(get_settings)
) -> ModelListResponse:
    verify_api_key(request, settings)

    created_timestamp = 1729000000
    models = [
        ModelCard(
            id="gpt-6-luna",
            created=created_timestamp,
            owned_by="duck.ai",
            root="gpt-6-luna"
        ),
        ModelCard(
            id="duck/gpt-6-luna",
            created=created_timestamp,
            owned_by="duck.ai",
            root="gpt-6-luna"
        )
    ]
    return ModelListResponse(data=models)

@router.post("/chat/completions")
async def create_chat_completion(
    chat_request: ChatCompletionRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    queue_manager: QueueManager = Depends(get_queue_manager)
):
    verify_api_key(request, settings)

    # 1. Model Validation
    raw_model = chat_request.model.strip()
    if raw_model not in SUPPORTED_MODELS:
        logger.warning("Unsupported model requested: %s", raw_model)
        raise UnsupportedModelError(raw_model)

    canonical_model = "gpt-6-luna"

    # 2. Reject Unsupported Features Honestly
    functions = []
    if settings.agent_mode:
        functions = select_tools(chat_request.tools, chat_request.tool_choice)
    elif chat_request.tools or chat_request.tool_choice:
        raise UnsupportedFeatureError(
            "tools",
            "Native tool/function calling is not supported by the Duck.ai GPT-6 Luna bridge. "
            "Use Chat mode in your client, or restart the bridge with 'make agent' to turn on agent mode."
        )

    if chat_request.functions or chat_request.function_call:
        raise UnsupportedFeatureError(
            "functions",
            "Native function calling is not supported by Duck.ai GPT-6 Luna."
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
        model=canonical_model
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
                    break
                elif event_type == "ERROR":
                    err = event.get("error")
                    if isinstance(err, BridgeError):
                        raise err
                    raise BridgeError(str(err), code="browser_job_failed", status_code=500)

            # Estimate token counts
            prompt_tokens = max(1, len(serialized_prompt) // 4)
            completion_tokens = max(1, len(full_response_text) // 4)

            response = ChatCompletionResponse(
                id=request_id,
                model=canonical_model,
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
                usage=UsageInfo(
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=prompt_tokens + completion_tokens
                )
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
