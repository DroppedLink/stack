import asyncio
import logging

from fastapi import WebSocket, WebSocketDisconnect

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self):
        self.connections: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        # The caller (websocket_endpoint) already calls ws.accept() before its
        # origin/API-key validation, so we must NOT accept again here — a second
        # accept raises 'Expected ASGI message "websocket.send" or
        # "websocket.close", but got "websocket.accept"' and drops the client.
        self.connections.append(ws)
        logger.info("WebSocket client connected (%d total)", len(self.connections))

    def disconnect(self, ws: WebSocket):
        if ws in self.connections:
            self.connections.remove(ws)
        logger.info(
            "WebSocket client disconnected (%d remaining)", len(self.connections)
        )

    async def broadcast(self, data: dict):
        dead = []
        for ws in self.connections:
            try:
                await ws.send_json(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


class StateBroadcaster:
    def __init__(self, manager: ConnectionManager, interval: float = 2.0):
        self.manager = manager
        self.interval = interval
        self._provider = None
        self._task: asyncio.Task | None = None

    async def start(self, state_provider):
        self._provider = state_provider
        self._task = asyncio.create_task(self._broadcast_loop())

    async def stop(self):
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _broadcast_loop(self):
        while True:
            if self.manager.connections and self._provider:
                try:
                    state = await self._provider()
                    await self.manager.broadcast(state)
                except Exception as e:
                    logger.error("Broadcast error: %s", e)
            await asyncio.sleep(self.interval)
