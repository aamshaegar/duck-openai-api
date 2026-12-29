import asyncio
import json

import pytest

from backend.app.errors import ExtensionDisconnectedError
from backend.app.extension_channel import ExtensionChannelManager

READY = json.dumps({"type": "STATUS_UPDATE", "payload": {"tab_found": True}})


class FakeWebSocket:
    def __init__(self):
        self.sent = []

    async def send_text(self, text):
        self.sent.append(json.loads(text))

    async def close(self, code=1000, reason=""):
        pass


def test_job_starts_after_extension_reconnects():
    async def scenario():
        channel = ExtensionChannelManager()
        ws = FakeWebSocket()

        async def reconnect():
            await asyncio.sleep(0.05)
            await channel.register(ws)
            await channel.handle_incoming_message(READY)

        task = asyncio.create_task(reconnect())
        await channel.wait_until_connected(2)
        await channel.start_job("r1", "hi", "gpt-6-luna")
        await task
        assert ws.sent[0]["type"] == "START_JOB"

    asyncio.run(scenario())


def test_wait_gives_up_and_job_is_rejected():
    async def scenario():
        channel = ExtensionChannelManager()
        await channel.wait_until_connected(0.05)
        with pytest.raises(ExtensionDisconnectedError):
            await channel.start_job("r1", "hi", "gpt-6-luna")

    asyncio.run(scenario())


def test_replaced_connection_does_not_disconnect_new_one():
    async def scenario():
        channel = ExtensionChannelManager()
        old, new = FakeWebSocket(), FakeWebSocket()
        await channel.register(old)
        await channel.register(new)
        await channel.unregister(old)
        assert channel.is_connected
        await channel.unregister(new)
        assert not channel.is_connected

    asyncio.run(scenario())


def test_cancel_reaches_the_browser_after_the_job_was_released():
    async def scenario():
        channel = ExtensionChannelManager()
        ws = FakeWebSocket()
        await channel.register(ws)
        await channel.handle_incoming_message(READY)
        await channel.start_job("r1", "hi", "gpt-6-luna")
        channel.finish_job("r1")
        await channel.cancel_job("r1")
        assert ws.sent[-1] == {"type": "CANCEL_JOB", "payload": {"request_id": "r1"}}

    asyncio.run(scenario())
