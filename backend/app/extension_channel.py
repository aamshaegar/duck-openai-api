import asyncio
import json
import logging
import time
from typing import Optional, Dict, Any
from fastapi import WebSocket, WebSocketDisconnect

from .errors import (
    ExtensionDisconnectedError,
    DuckAuthRequiredError,
    DuckRateLimitedError,
    DuckUIChangedError,
    BrowserJobFailedError,
    ModelUnavailableError
)

logger = logging.getLogger("duck_bridge.extension_channel")

class ExtensionJob:
    def __init__(self, request_id: str, prompt: str, model: str):
        self.request_id = request_id
        self.prompt = prompt
        self.model = model
        self.stream_queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue()
        self.completed = False
        self.full_text = ""
        self.error: Optional[Exception] = None

class ExtensionChannelManager:
    def __init__(self):
        self._active_websocket: Optional[WebSocket] = None
        self._lock = asyncio.Lock()
        self._jobs: Dict[str, ExtensionJob] = {}

        # Extension status indicators
        self.is_connected = False
        self.tab_found = False
        self.detected_model: Optional[str] = None
        self.auth_required = False
        self.rate_limited = False
        self.details: Optional[str] = None
        self.last_heartbeat = 0.0

        # Set once the current connection has reported its first status
        self._status_received = asyncio.Event()

    async def register(self, websocket: WebSocket) -> None:
        async with self._lock:
            # If an existing connection exists, close it cleanly
            if self._active_websocket is not None:
                try:
                    await self._active_websocket.close(code=1000, reason="New extension connection established")
                except Exception:
                    pass
            self._active_websocket = websocket
            self.is_connected = True
            self._status_received.clear()
            self.last_heartbeat = time.time()
            logger.info("Extension client successfully connected")

    async def unregister(self, websocket: Optional[WebSocket] = None) -> None:
        async with self._lock:
            # A replaced connection closing late must not tear down its successor
            if websocket is not None and websocket is not self._active_websocket:
                return
            self._active_websocket = None
            self._status_received.clear()
            self.is_connected = False
            self.tab_found = False
            self.detected_model = None
            logger.info("Extension client disconnected")

            # Fail any in-flight jobs
            for request_id, job in list(self._jobs.items()):
                job.error = ExtensionDisconnectedError("Extension disconnected while request was processing.")
                await job.stream_queue.put({"type": "ERROR", "error": job.error})

    async def send_message(self, message: Dict[str, Any]) -> None:
        if not self._active_websocket or not self.is_connected:
            raise ExtensionDisconnectedError()
        try:
            await self._active_websocket.send_text(json.dumps(message))
        except Exception as exc:
            logger.warning("Failed to send message to extension: %s", exc)
            await self.unregister()
            raise ExtensionDisconnectedError()

    async def wait_until_connected(self, timeout: float) -> None:
        """Give the extension a chance to reconnect, e.g. after a backend restart."""
        if self.is_connected or timeout <= 0:
            return
        logger.info("Extension disconnected; waiting up to %.0fs for it to reconnect", timeout)
        try:
            await asyncio.wait_for(self._status_received.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass

    async def start_job(self, request_id: str, prompt: str, model: str, mode: str = "fast") -> ExtensionJob:
        if not self.is_connected:
            raise ExtensionDisconnectedError()

        if self.rate_limited:
            raise DuckRateLimitedError("Duck.ai usage limit or cooldown currently active.")

        if self.auth_required:
            raise DuckAuthRequiredError()

        if not self.tab_found:
            raise ExtensionDisconnectedError("Extension is connected but no active Duck.ai tab is ready.")

        job = ExtensionJob(request_id=request_id, prompt=prompt, model=model)
        self._jobs[request_id] = job

        message = {
            "type": "START_JOB",
            "payload": {
                "request_id": request_id,
                "prompt": prompt,
                "model": model,
                "mode": mode
            }
        }
        try:
            await self.send_message(message)
        except Exception:
            self._jobs.pop(request_id, None)
            raise

        return job

    async def cancel_job(self, request_id: str) -> None:
        job = self._jobs.pop(request_id, None)
        if job:
            job.completed = True
        # Tell the browser even if the job record is already gone: it may still be typing
        try:
            await self.send_message({
                "type": "CANCEL_JOB",
                "payload": {"request_id": request_id}
            })
        except Exception:
            pass

    def finish_job(self, request_id: str) -> None:
        self._jobs.pop(request_id, None)

    async def handle_incoming_message(self, data_str: str) -> None:
        self.last_heartbeat = time.time()
        try:
            data = json.loads(data_str)
        except Exception as e:
            logger.warning("Invalid JSON received from extension: %s", e)
            return

        msg_type = data.get("type")
        payload = data.get("payload", {})

        if msg_type == "STATUS_UPDATE":
            self.tab_found = payload.get("tab_found", False)
            self.detected_model = payload.get("detected_model")
            self.auth_required = payload.get("auth_required", False)
            self.rate_limited = payload.get("rate_limited", False)
            self.details = payload.get("details")
            self._status_received.set()

        elif msg_type == "PONG":
            pass

        elif msg_type == "LOG":
            level = payload.get("level", "info")
            msg = payload.get("message", "")
            logger.info("[Extension] %s", msg)

        elif msg_type == "JOB_CHUNK":
            req_id = payload.get("request_id")
            delta = payload.get("delta", "")
            job = self._jobs.get(req_id)
            if job:
                await job.stream_queue.put({"type": "CHUNK", "delta": delta})

        elif msg_type == "JOB_COMPLETE":
            req_id = payload.get("request_id")
            full_text = payload.get("full_text", "")
            finish_reason = payload.get("finish_reason", "stop")
            job = self._jobs.get(req_id)
            if job:
                job.completed = True
                job.full_text = full_text
                await job.stream_queue.put({
                    "type": "COMPLETE",
                    "full_text": full_text,
                    "finish_reason": finish_reason,
                    "model": payload.get("model"),
                    "mode": payload.get("mode")
                })

        elif msg_type == "JOB_ERROR":
            req_id = payload.get("request_id")
            code = payload.get("code", "browser_job_failed")
            message = payload.get("message", "Browser job failed")

            job = self._jobs.get(req_id)
            if code == "duck_rate_limited":
                self.rate_limited = True
                err = DuckRateLimitedError(message)
            elif code == "duck_auth_required":
                self.auth_required = True
                err = DuckAuthRequiredError(message)
            elif code in ("duck_model_unavailable", "duck_mode_unavailable"):
                err = ModelUnavailableError(message, code)
            elif code == "duck_ui_changed":
                err = DuckUIChangedError(message)
            else:
                err = BrowserJobFailedError(message)

            if job:
                job.error = err
                job.completed = True
                await job.stream_queue.put({"type": "ERROR", "error": err})

# Global singleton manager instance
extension_channel = ExtensionChannelManager()
