import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect, Query, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from .config import Settings, get_settings
from .models import HealthzResponse
from .errors import BridgeError, InvalidApiKeyError
from .auth import verify_extension_token
from .extension_channel import extension_channel
from .queue_manager import QueueManager
from .openai_api import router as openai_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("duck_bridge.main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    app.state.queue_manager = QueueManager(settings)

    # Startup banner
    logger.info("=" * 60)
    logger.info("Duck.ai GPT-6 Luna -> OpenAI API Bridge Started")
    logger.info("Bind Address       : http://%s:%d", settings.duck_bridge_host, settings.duck_bridge_port)
    logger.info("OpenAI Base URL    : http://%s:%d/v1", settings.duck_bridge_host, settings.duck_bridge_port)
    logger.info("API Key            : %s", settings.duck_bridge_api_key)
    logger.info("Extension Secret   : %s", settings.extension_auth_secret)
    logger.info("Default Model      : %s", settings.default_model_id)
    logger.info("Agent Mode         : %s", settings.agent_mode)
    logger.info("Strict Mode        : %s", settings.strict_compatibility_mode)
    logger.info("=" * 60)

    # Periodic ping task for extension WebSocket
    ping_task = asyncio.create_task(keepalive_pings())

    yield

    ping_task.cancel()
    logger.info("Duck.ai API Bridge stopped.")

async def keepalive_pings():
    while True:
        try:
            await asyncio.sleep(15)
            if extension_channel.is_connected:
                await extension_channel.send_message({"type": "PING", "timestamp": asyncio.get_event_loop().time()})
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.debug("Ping error: %s", e)

app = FastAPI(
    title="Duck.ai GPT-6 Luna API Bridge",
    version="1.0.0",
    description="OpenAI-compatible local bridge for Duck.ai GPT-6 Luna model",
    lifespan=lifespan
)

# CORS middleware for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global BridgeError exception handler (formats error as OpenAI JSON)
@app.exception_handler(BridgeError)
async def bridge_error_handler(request: Request, exc: BridgeError):
    return exc.to_response()

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled server error: %s", exc)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "message": f"Internal server error: {str(exc)}",
                "type": "api_error",
                "param": None,
                "code": "internal_server_error"
            }
        }
    )

app.include_router(openai_router)

@app.get("/healthz", response_model=HealthzResponse)
async def health_check(request: Request) -> HealthzResponse:
    qm: QueueManager = request.app.state.queue_manager

    # Determine system state
    if not extension_channel.is_connected:
        state = "extension_disconnected"
        details = "Chrome extension is not connected to the local backend."
    elif extension_channel.rate_limited:
        state = "usage_limit_reached"
        details = "Duck.ai usage quota reached or cooldown active."
    elif extension_channel.auth_required:
        state = "waiting_for_manual_auth"
        details = "Duck.ai requires manual terms acceptance or authentication in the browser tab."
    elif not extension_channel.tab_found:
        state = "extension_connected_no_tab"
        details = "Extension is connected, but no ready Duck.ai tab was found."
    elif qm.queue_depth > 0:
        state = "processing_request"
        details = f"Processing request (queue depth: {qm.queue_depth})."
    else:
        state = "ready"
        details = "Bridge is ready to accept requests."

    return HealthzResponse(
        status="ok",
        version="1.0.0",
        extension_connected=extension_channel.is_connected,
        duck_tab_found=extension_channel.tab_found,
        detected_model=extension_channel.detected_model,
        auth_required=extension_channel.auth_required,
        rate_limited=extension_channel.rate_limited,
        current_state=state,
        active_queue_size=qm.queue_depth,
        details=details
    )

@app.post("/debug/reload-extension")
async def trigger_reload_extension():
    if not extension_channel.is_connected:
        return JSONResponse(status_code=503, content={"error": "Extension not connected"})
    await extension_channel.send_message({"type": "RELOAD_EXTENSION"})
    return {"status": "reload_signal_sent"}

@app.websocket("/ws/extension")
async def extension_websocket(
    websocket: WebSocket,
    token: Optional[str] = Query(None)
):
    settings: Settings = app.state.settings

    if not verify_extension_token(token, settings):
        logger.warning("Extension connection rejected: Invalid or missing token")
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid authentication token")
        return

    await websocket.accept()
    await extension_channel.register(websocket)

    try:
        while True:
            data_str = await websocket.receive_text()
            await extension_channel.handle_incoming_message(data_str)
    except WebSocketDisconnect:
        logger.info("Extension WebSocket disconnected")
    except Exception as e:
        logger.error("Error in extension WebSocket loop: %s", e)
    finally:
        await extension_channel.unregister(websocket)
