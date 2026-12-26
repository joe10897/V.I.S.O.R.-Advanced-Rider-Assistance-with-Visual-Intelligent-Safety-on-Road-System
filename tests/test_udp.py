import json
import socket
import unittest

from communication.udp_broadcaster import UdpBroadcaster


class TestUdpBroadcaster(unittest.TestCase):
    def test_instantiation(self):
        broadcaster = UdpBroadcaster(port=0)
        try:
            self.assertEqual(broadcaster.port, 0)
        finally:
            broadcaster.close()

    def test_send_data(self):
        listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("", 0))
        port = listener.getsockname()[1]
        listener.settimeout(2.0)

        broadcaster = UdpBroadcaster(port=port)
        try:
            test_data = {"speed": 60, "alert": "none"}
            broadcaster.send_data(test_data)

            data, _ = listener.recvfrom(2048)
            received_json = json.loads(data.decode("utf-8"))

            self.assertEqual(received_json["speed"], test_data["speed"])
            self.assertEqual(received_json["alert"], test_data["alert"])
            self.assertIsInstance(received_json.get("seq"), int)
            self.assertGreaterEqual(received_json["seq"], 1)
            if "proto_ver" in received_json:
                self.assertEqual(received_json["proto_ver"], 2)
        finally:
            broadcaster.close()
            listener.close()


if __name__ == "__main__":
    unittest.main()
