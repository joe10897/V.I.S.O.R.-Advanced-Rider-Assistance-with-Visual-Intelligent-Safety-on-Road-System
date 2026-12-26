import asyncio
import json
import socket
import websockets


class _WebSocketServeContext:
    """Async context manager wrapper that populates ws_server.server for stop()."""

    def __init__(self, ws_server, serve_kwargs):
        self._ws_server = ws_server
        self._serve_kwargs = serve_kwargs
        self._serve_cm = None

    async def __aenter__(self):
        try:
            self._serve_cm = websockets.serve(
                self._ws_server.handler,
                self._ws_server.host,
                self._ws_server.port,
                **self._serve_kwargs,
            )
            server = await self._serve_cm.__aenter__()
        except TypeError:
            try:
                self._serve_cm = websockets.serve(
                    self._ws_server.handler,
                    self._ws_server.host,
                    self._ws_server.port,
                    ping_interval=15,
                    ping_timeout=10,
                )
                server = await self._serve_cm.__aenter__()
            except TypeError:
                self._serve_cm = websockets.serve(
                    self._ws_server.handler,
                    self._ws_server.host,
                    self._ws_server.port,
                )
                server = await self._serve_cm.__aenter__()
        self._ws_server.server = server
        return server

    async def __aexit__(self, exc_type, exc, tb):
        try:
            if self._serve_cm is not None:
                return await self._serve_cm.__aexit__(exc_type, exc, tb)
        finally:
            self._ws_server.server = None


class VisorWebSocketServer:
    """
    負責與 V.I.S.O.R. 手機 App 進行雙向通訊的 WebSocket 伺服器。
    """

    def __init__(self, host="0.0.0.0", port=8765):
        self.host = host
        self.port = port
        self.clients = set()
        self.server = None
        self.command_callback = None

    async def handler(self, websocket):
        """
        處理單一客戶端連線；指令回呼例外不會中斷客戶端連線。
        """
        self.clients.add(websocket)
        try:
            async for message in websocket:
                try:
                    data = json.loads(message)
                except json.JSONDecodeError:
                    print(f"Received non-JSON from App: {message}")
                    continue

                if self.command_callback:
                    try:
                        if asyncio.iscoroutinefunction(self.command_callback):
                            await self.command_callback(data)
                        else:
                            self.command_callback(data)
                    except Exception as cb_err:
                        print(f"[WS] command_callback error: {cb_err}")
        except (websockets.exceptions.ConnectionClosedError, websockets.exceptions.ConnectionClosedOK):
            pass
        finally:
            self.clients.discard(websocket)

    async def broadcast(self, data: dict):
        """
        將數據廣播給所有連線中的客戶端。
        """
        if not self.clients:
            return

        message = json.dumps(data)
        clients = list(self.clients)
        await asyncio.gather(
            *[client.send(message) for client in clients],
            return_exceptions=True,
        )

    def start(self):
        """
        啟動伺服器 (返回 async context manager，相容 `async with self.server.start():`)。
        支援 socket reuse_address / reuse_port 與 ping_interval=15 / ping_timeout=10。
        """
        kwargs = {
            "reuse_address": True,
            "ping_interval": 15,
            "ping_timeout": 10,
        }
        if hasattr(socket, "SO_REUSEPORT"):
            kwargs["reuse_port"] = True
        return _WebSocketServeContext(self, kwargs)

    async def stop(self):
        """
        停止伺服器。
        """
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            self.server = None
