import asyncio
import time
import uuid
import logging
from typing import Optional, AsyncGenerator, Dict, Any, Tuple

from .config import Settings
from .errors import QueueFullError, RequestTimeoutError, BridgeError
from .extension_channel import extension_channel, ExtensionJob

logger = logging.getLogger("duck_bridge.queue")

class QueueManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._concurrency_semaphore = asyncio.Semaphore(1)
        self._current_queue_depth = 0
        self._last_request_time = 0.0
        self._lock = asyncio.Lock()

    @property
    def queue_depth(self) -> int:
        return self._current_queue_depth

    async def execute_job(
        self,
        prompt: str,
        model: str
    ) -> Tuple[str, ExtensionJob]:
        async with self._lock:
            if self._current_queue_depth >= self.settings.queue_max_size:
                logger.warning("Queue is full (%d requests waiting)", self._current_queue_depth)
                raise QueueFullError()
            self._current_queue_depth += 1

        request_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"

        try:
            # Wait for exclusive turn to interact with Duck.ai browser tab
            await self._concurrency_semaphore.acquire()

            # Enforce minimum interval between consecutive browser prompts
            elapsed = time.time() - self._last_request_time
            if elapsed < self.settings.min_request_interval_seconds:
                await asyncio.sleep(self.settings.min_request_interval_seconds - elapsed)

            self._last_request_time = time.time()

            # Dispatch job to extension
            job = await extension_channel.start_job(
                request_id=request_id,
                prompt=prompt,
                model=model
            )
            return request_id, job

        except Exception:
            # Release semaphore and decrement count if launch failed
            if self._concurrency_semaphore.locked():
                try:
                    self._concurrency_semaphore.release()
                except ValueError:
                    pass
            async with self._lock:
                self._current_queue_depth = max(0, self._current_queue_depth - 1)
            raise

    async def release_job(self, request_id: str) -> None:
        extension_channel.finish_job(request_id)
        if self._concurrency_semaphore.locked():
            try:
                self._concurrency_semaphore.release()
            except ValueError:
                pass
        async with self._lock:
            self._current_queue_depth = max(0, self._current_queue_depth - 1)
