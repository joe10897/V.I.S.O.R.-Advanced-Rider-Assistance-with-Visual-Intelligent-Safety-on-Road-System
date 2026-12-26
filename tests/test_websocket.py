import asyncio
import json
import socket
import unittest

import websockets

from communication.websocket_server import VisorWebSocketServer


def _find_free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


class TestWebSocketServer(unittest.IsolatedAsyncioTestCase):
    async def test_client_connection(self):
        host = "127.0.0.1"
        port = _find_free_port(host)
        server = VisorWebSocketServer(host=host, port=port)

        async with server.start():
            uri = f"ws://{host}:{port}"
            async with websockets.connect(uri) as websocket:
                test_msg = {"status": "ok"}
                await server.broadcast(test_msg)

                response = await asyncio.wait_for(websocket.recv(), timeout=2.0)
                self.assertEqual(json.loads(response), test_msg)

        await server.stop()


if __name__ == "__main__":
    unittest.main()
