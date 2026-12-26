import asyncio
import json
import os
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import MagicMock, patch

from communication.bluetooth_server import VisorBluetoothServer
from communication.udp_broadcaster import UdpBroadcaster
from communication.udp_listener import UdpListener
from communication.websocket_server import VisorWebSocketServer
from visor_protocol import (
    CommandAckPacket,
    HudHeartbeatPacket,
    PROTO_VERSION,
    SystemCommandPacket,
    TelemetryPacket,
    build_hud_payload,
    decode_packet,
    encode_packet,
)


def _free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _free_tcp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _load_main_controller_module():
    """Import main_controller even if heavy optional vision deps are absent."""
    try:
        import main_controller
        return main_controller
    except ImportError:
        fake_cv2 = types.SimpleNamespace(
            IMWRITE_JPEG_QUALITY=1,
            INTER_AREA=3,
            FONT_HERSHEY_SIMPLEX=0,
            line=lambda *a, **k: None,
            circle=lambda *a, **k: None,
            rectangle=lambda *a, **k: None,
            putText=lambda *a, **k: None,
            resize=lambda img, size, **k: img,
            imencode=lambda ext, img, params=None: (True, b"\xff\xd8\xff"),
            imshow=lambda *a, **k: None,
            waitKey=lambda *a, **k: 0,
        )
        fake_visor_core = types.ModuleType("visor_core")

        class _DummyVisorCore:
            def __init__(self, *args, **kwargs):
                pass

            def enable_lane(self, *args, **kwargs):
                pass

            def process_rear(self, frame):
                return [], {}

            def process_front(self, frame):
                return [], {}

            def detections_to_threats(self, dets, camera="rear"):
                return None

            def build_logs(self, dets, warning):
                return []

        fake_visor_core.VisorCore = _DummyVisorCore
        with patch.dict(sys.modules, {"cv2": fake_cv2, "visor_core": fake_visor_core}):
            import importlib
            return importlib.import_module("main_controller")


def _make_stub_controller(mc_module, *, demo_mode=False, hud_host=None, cfg_front=None, cfg_rear=0):
    """Instantiate MainController with lightweight mocks and real protocol/broadcast logic."""
    fake_cfg = {
        "network": {
            "broadcast_ip": "127.0.0.1",
            "udp_port": _free_udp_port(),
            "hud_listener_port": _free_udp_port(),
            "websocket_host": "127.0.0.1",
            "websocket_port": _free_tcp_port(),
        },
        "vision": {
            "source_front": cfg_front,
            "source_rear": cfg_rear,
            "source_front_type": "auto",
            "source_rear_type": "auto",
            "rotate_front": 0,
            "rotate_rear": 0,
        },
        "system": {
            "hud_timeout": 5.0,
            "exhibition_mode_default": False,
        },
        "hud_config": {
            "speed": True,
            "camera": True,
            "nav": True,
            "time": True,
            "brightness": 128,
            "mirror": True,
            "flip_v": True,
            "oled_model": "SH1106",
        },
    }

    class _FakeReader:
        def __init__(self, source, rotate=0, camera_type="auto", role="rear"):
            self.source = source
            self.role = role
            self.is_hardware_connected = False
            self.actual_source = None
            self.is_dummy = False
            self.started = False

        def start(self):
            self.started = True

        def read(self):
            return None

        def stop(self):
            pass

    class _FakeRecorder:
        def __init__(self, *args, **kwargs):
            self.is_recording = False
            self.rec_start_time = None

        def toggle_recording(self, enabled=None):
            self.is_recording = (not self.is_recording) if enabled is None else bool(enabled)
            return self.is_recording

        def take_snapshot(self, f, r):
            return []

        def list_snapshots(self):
            return []

        def add_frame(self, frame):
            pass

        def cleanup(self):
            pass

    class _FakeTripLogger:
        def __init__(self):
            self.is_logging = False
            self.max_speed = 0.0

        def start_trip(self, label, trip_id=None, timestamp_str=None, metadata=None):
            self.is_logging = True
            return {"trip_id": trip_id or "t1", "label": label}

        def stop_trip(self):
            self.is_logging = False
            return {"duration_str": "00:05", "records_count": 10, "total_detections": 2}

        def list_trips(self):
            return [{"trip_id": "t1"}]

        def get_status(self):
            return {"is_logging": self.is_logging}

        def cleanup(self):
            pass

    with (
        patch.object(mc_module, "load_config", return_value=fake_cfg),
        patch.object(mc_module, "save_config", lambda cfg: None),
        patch.object(mc_module, "FrameReader", _FakeReader),
        patch.object(mc_module, "DashcamRecorder", _FakeRecorder),
        patch.object(mc_module, "TripLogger", _FakeTripLogger),
        patch.object(mc_module, "VisorCore", MagicMock()),
        patch.object(mc_module, "UdpBroadcaster") as mock_bcast_cls,
        patch.object(mc_module, "UdpListener") as mock_listen_cls,
        patch.object(mc_module, "VisorWebSocketServer") as mock_ws_cls,
        patch.object(mc_module, "VisorBluetoothServer") as mock_bt_cls,
    ):
        mock_bcast = MagicMock()
        mock_listen = MagicMock()
        mock_ws = MagicMock()
        mock_bt = MagicMock()
        mock_bcast_cls.return_value = mock_bcast
        mock_listen_cls.return_value = mock_listen
        mock_ws_cls.return_value = mock_ws
        mock_bt_cls.return_value = mock_bt

        ctrl = mc_module.MainController(demo_mode=demo_mode, hud_host=hud_host)
        return ctrl, mock_bcast, mock_listen, mock_ws, mock_bt


class TestVisorProtocolV2(unittest.TestCase):
    def test_version_and_dataclasses_round_trip(self):
        self.assertEqual(PROTO_VERSION, 2)

        tel = TelemetryPacket(
            timestamp=1700000000.5,
            speed=66.4,
            tilt=-12.3,
            speed_source="gps",
            warning={"direction": "rear", "level": "danger", "dist": 3.2},
            alert=1,
            seq=42,
        )
        raw = encode_packet(tel)
        decoded = decode_packet(raw)
        self.assertIsInstance(decoded, TelemetryPacket)
        self.assertEqual(decoded.proto_ver, 2)
        self.assertEqual(decoded.speed, 66.4)
        self.assertEqual(decoded.seq, 42)
        self.assertEqual(decoded.alert, 1)

        hb = HudHeartbeatPacket(rx_packets=120, dropped_packets=3, loss_rate=2.4, oled_model="SSD1306")
        decoded_hb = decode_packet(encode_packet(hb))
        self.assertIsInstance(decoded_hb, HudHeartbeatPacket)
        self.assertEqual(decoded_hb.rx_packets, 120)
        self.assertEqual(decoded_hb.oled_model, "SSD1306")
        self.assertEqual(decoded_hb.proto_ver, 2)

        cmd = SystemCommandPacket(system_command="shutdown", cmd_id="deadbeef")
        decoded_cmd = decode_packet(encode_packet(cmd))
        self.assertIsInstance(decoded_cmd, SystemCommandPacket)
        self.assertEqual(decoded_cmd.cmd_id, "deadbeef")
        self.assertEqual(decoded_cmd.system_command, "shutdown")
        self.assertEqual(decoded_cmd.proto_ver, 2)

        ack = CommandAckPacket(cmd_id="deadbeef", ok=True)
        ack_dict = json.loads(encode_packet(ack).decode("utf-8"))
        self.assertEqual(ack_dict["type"], "cmd_ack")
        self.assertEqual(ack_dict["cmd_id"], "deadbeef")
        self.assertTrue(ack_dict["ok"])
        self.assertEqual(ack_dict["proto_ver"], 2)
        decoded_ack = decode_packet(ack_dict)
        self.assertIsInstance(decoded_ack, CommandAckPacket)
        self.assertEqual(decoded_ack.cmd_id, "deadbeef")
        self.assertTrue(decoded_ack.ok)

    def test_backward_compatible_v1_decoding_and_dict_encoding(self):
        v1_tel = {"timestamp": 1.0, "speed": 40, "tilt": 5, "warning": None}
        decoded_tel = decode_packet(v1_tel)
        self.assertIsInstance(decoded_tel, TelemetryPacket)
        self.assertEqual(decoded_tel.proto_ver, 1)
        self.assertEqual(decoded_tel.speed, 40.0)

        v1_hb = {"status": "online", "rx_packets": 10, "loss_rate": 0.0}
        decoded_hb = decode_packet(v1_hb)
        self.assertIsInstance(decoded_hb, HudHeartbeatPacket)
        self.assertEqual(decoded_hb.proto_ver, 1)

        v1_cmd = {"system_command": "shutdown"}
        decoded_cmd = decode_packet(v1_cmd)
        self.assertIsInstance(decoded_cmd, SystemCommandPacket)
        self.assertEqual(decoded_cmd.proto_ver, 1)
        self.assertEqual(decoded_cmd.cmd_id, "")

        encoded_dict = json.loads(encode_packet({"speed": 10}).decode("utf-8"))
        self.assertEqual(encoded_dict["proto_ver"], 2)

    def test_build_hud_payload_strictly_under_512_bytes(self):
        payload = build_hud_payload(
            timestamp=1700000000.123456,
            speed=123.456,
            tilt=-28.999,
            speed_source="exhibition",
            warning={
                "direction": "rear",
                "level": "danger",
                "dist": 2.345,
                "class_name": "SUPER_LONG_TRUCK_CLASS_NAME_123456",
                "message": "X" * 600,
            },
            hud_config={
                "speed": True,
                "camera": True,
                "nav": True,
                "time": True,
                "brightness": 200,
                "mirror": True,
                "flip_v": False,
                "oled_model": "SH1106",
                "extra_blob": "Y" * 500,
            },
            camera_alert={"limit": 50, "distance": 95, "unused": "Z" * 300},
            cpu=77.77,
            temp=65.43,
        )
        encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        self.assertEqual(payload["proto_ver"], 2)
        self.assertLess(len(encoded), 512)


class TestBluetoothServerV2(unittest.TestCase):
    def test_non_dict_guard_and_dual_queue_priority_isolation(self):
        bt = VisorBluetoothServer()
        bt.client_connected = True

        # Non-dict inputs must be ignored safely
        bt.broadcast("not-a-dict")
        bt.broadcast(None)
        bt.broadcast([1, 2, 3])
        self.assertTrue(bt.priority_queue.empty())
        self.assertTrue(bt.send_queue.empty())

        # Enqueue all priority packet types
        priority_types = [
            {"type": "pong"},
            {"type": "trip_summary"},
            {"type": "notification"},
            {"type": "snapshot_list"},
            {"type": "snapshot_image"},
            {"type": "calibration_frame"},
            {"type": "trip_status"},
            {"type": "trip_logs_list"},
            {"speed": 30, "alert": 1},
        ]
        for pkt in priority_types:
            bt.broadcast(pkt)

        # Flood routine telemetry past send_queue maxsize=30
        for i in range(45):
            bt._last_telemetry_time = 0.0
            bt.broadcast({"speed": i, "alert": 0})

        self.assertEqual(bt.priority_queue.qsize(), len(priority_types))
        self.assertEqual(bt.send_queue.qsize(), 30)

        # Non-blocking verification when priority_queue is already full
        for i in range(35):
            bt.broadcast({"type": "notification", "i": i})
        start = time.monotonic()
        bt.broadcast({"type": "pong", "final": True})
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 0.05)

        # Drain order must emit priority_queue before send_queue (FIFO inside priority_queue)
        drained = []
        while True:
            item = bt._next_outbound_payload()
            if item is None:
                break
            drained.append(item)
        self.assertEqual(len(drained), 60)
        self.assertTrue(all(p.get("type") in ("notification", "pong") for p in drained[:30]))
        self.assertEqual(drained[29], {"type": "pong", "final": True})
        self.assertTrue(all("speed" in p and p.get("alert") == 0 for p in drained[30:]))

    def test_timeout_reset_on_disconnect_and_accept_plus_health_counters(self):
        bt = VisorBluetoothServer()
        bt.running = True

        class _TimeoutSock:
            def __init__(self):
                self.closed = False
                self.sent_raw = []

            def send(self, data):
                if data == b"\n":
                    self.sent_raw.append(data)
                    return 1
                raise socket.timeout("stalled")

            def close(self):
                self.closed = True

        class _HealthySock:
            def __init__(self):
                self.sent_raw = []

            def send(self, data):
                self.sent_raw.append(data)
                return len(data)

            def close(self):
                pass

        # Simulate 3 consecutive >2.5s packet stalls causing forced disconnect
        stall_sock = _TimeoutSock()
        bt._on_client_accepted(stall_sock, ("AA:BB:CC:DD:EE:01", 1))
        for i in range(3):
            bt.priority_queue.put_nowait({"type": "pong", "n": i})

        # Force immediate >2.5s stall check without waiting 7.5s or hijacking test clock
        clock_vals = iter([0.0, 3.0, 4.0, 7.0, 8.0, 11.0])
        fake_time = types.SimpleNamespace(
            time=lambda: next(clock_vals, 20.0),
            sleep=lambda s: None,
        )
        with patch("communication.bluetooth_server.time", fake_time):
            worker = threading.Thread(target=bt._send_worker, daemon=True)
            worker.start()
            deadline = time.monotonic() + 2.0
            while bt.client_connected and time.monotonic() < deadline:
                time.sleep(0.01)
            bt.running = False
            bt._tx_event.set()
            worker.join(timeout=1.0)

        self.assertFalse(bt.client_connected)
        self.assertTrue(stall_sock.closed)
        self.assertEqual(bt.consecutive_timeouts, 0)
        self.assertGreaterEqual(bt.tx_errors, 3)

        # Next accepted client must NOT drop after a single stall (proves reset worked)
        bt.consecutive_timeouts = 2
        stall_once_sock = _TimeoutSock()
        bt._on_client_accepted(stall_once_sock, ("AA:BB:CC:DD:EE:02", 1))
        self.assertEqual(bt.consecutive_timeouts, 0)
        self.assertEqual(bt.reconnect_count, 1)

        bt.running = True
        bt.priority_queue.put_nowait({"type": "pong", "n": 99})
        clock_vals2 = iter([0.0, 3.0])
        fake_time2 = types.SimpleNamespace(
            time=lambda: next(clock_vals2, 10.0),
            sleep=lambda s: None,
        )
        with patch("communication.bluetooth_server.time", fake_time2):
            worker_stall1 = threading.Thread(target=bt._send_worker, daemon=True)
            worker_stall1.start()
            deadline = time.monotonic() + 1.0
            while bt.consecutive_timeouts < 1 and time.monotonic() < deadline:
                time.sleep(0.01)
            bt.running = False
            bt._tx_event.set()
            worker_stall1.join(timeout=1.0)
        self.assertTrue(bt.client_connected)
        self.assertEqual(bt.consecutive_timeouts, 1)

        # Healthy send increments tx_count and resets consecutive_timeouts
        healthy_sock = _HealthySock()
        bt._on_client_accepted(healthy_sock, ("AA:BB:CC:DD:EE:03", 1))
        self.assertEqual(bt.consecutive_timeouts, 0)
        self.assertEqual(bt.reconnect_count, 2)

        bt.running = True
        bt.priority_queue.put_nowait({"type": "pong", "ok": True})
        worker2 = threading.Thread(target=bt._send_worker, daemon=True)
        worker2.start()
        deadline = time.monotonic() + 1.0
        while bt.tx_count < 1 and time.monotonic() < deadline:
            time.sleep(0.01)
        bt.running = False
        bt._tx_event.set()
        worker2.join(timeout=1.0)

        self.assertEqual(bt.tx_count, 1)
        self.assertTrue(bt.client_connected)
        self.assertEqual(bt.last_rx_time, 0.0)

    def test_bt_agent_subprocess_saved_and_terminated_on_stop(self):
        bt = VisorBluetoothServer()
        fake_proc = MagicMock()
        fake_proc.poll.return_value = None
        with (
            patch("communication.bluetooth_server.os.path.exists", return_value=True),
            patch("communication.bluetooth_server.subprocess.Popen", return_value=fake_proc),
            patch.object(bt, "_run_server", lambda: None),
            patch.object(bt, "_send_worker", lambda: None),
            patch.object(bt, "_command_worker", lambda: None),
        ):
            bt.start()
            self.assertIs(bt._bt_agent_proc, fake_proc)
            bt.stop()
            fake_proc.terminate.assert_called_once()
            self.assertIsNone(bt._bt_agent_proc)


class TestUdpListenerV2(unittest.TestCase):
    def test_survives_invalid_utf8_and_routes_cmd_ack_without_clobbering_heartbeat(self):
        port = _free_udp_port()
        listener = UdpListener(port=port)
        acks = []
        listener.ack_callback = lambda payload, addr: acks.append((payload, addr))
        listener.start()
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # 1. Invalid UTF-8 bytes
            sender.sendto(b"\xff\xfe\xfd\x80", ("127.0.0.1", port))
            # 2. Malformed JSON
            sender.sendto(b"{bad json", ("127.0.0.1", port))
            # 3. Non-dict JSON
            sender.sendto(b"[1, 2, 3]", ("127.0.0.1", port))
            # 4. Valid heartbeat
            hb = {"status": "online", "rx_packets": 7, "loss_rate": 0.0, "proto_ver": 2}
            sender.sendto(json.dumps(hb).encode("utf-8"), ("127.0.0.1", port))

            deadline = time.time() + 2.0
            while time.time() < deadline:
                t_hb, data_hb, addr_hb = listener.get_last_heartbeat()
                if t_hb > 0:
                    break
                time.sleep(0.02)

            t_hb, data_hb, addr_hb = listener.get_last_heartbeat()
            self.assertGreater(t_hb, 0)
            self.assertEqual(data_hb["rx_packets"], 7)
            self.assertEqual(addr_hb, "127.0.0.1")

            # Mutating returned copy must not affect internal state
            data_hb["rx_packets"] = 999
            _, check_hb, _ = listener.get_last_heartbeat()
            self.assertEqual(check_hb["rx_packets"], 7)

            # 5. cmd_ack must fire callback and NOT overwrite heartbeat
            ack = {"type": "cmd_ack", "cmd_id": "abc12345", "ok": True, "proto_ver": 2}
            sender.sendto(json.dumps(ack).encode("utf-8"), ("127.0.0.1", port))

            deadline = time.time() + 2.0
            while not acks and time.time() < deadline:
                time.sleep(0.02)

            self.assertEqual(len(acks), 1)
            self.assertEqual(acks[0][0]["cmd_id"], "abc12345")
            t_after, data_after, _ = listener.get_last_heartbeat()
            self.assertEqual(t_after, t_hb)
            self.assertEqual(data_after["rx_packets"], 7)
            self.assertIsInstance(listener.lock, type(threading.Lock()))
        finally:
            sender.close()
            listener.stop()

    def test_survives_transient_socket_error(self):
        listener = UdpListener(port=_free_udp_port())
        real_sock = listener.socket
        listener.running = True
        calls = {"n": 0}

        class _FlakySocket:
            def settimeout(self, t):
                pass

            def recvfrom(self, bufsize):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise OSError("transient reset")
                if calls["n"] == 2:
                    return json.dumps({"rx_packets": 99}).encode("utf-8"), ("127.0.0.1", 5006)
                listener.running = False
                raise socket.timeout()

            def close(self):
                real_sock.close()

        listener.socket = _FlakySocket()
        listener._listen_loop()

        _, data, addr = listener.get_last_heartbeat()
        self.assertEqual(data["rx_packets"], 99)
        self.assertEqual(addr, "127.0.0.1")
        listener.stop()


class TestUdpBroadcasterV2(unittest.TestCase):
    def test_constructor_ip_and_bounded_targets(self):
        bcast = UdpBroadcaster(ip="192.168.10.20", port=_free_udp_port())
        try:
            self.assertIn("192.168.10.20", bcast.broadcast_targets)
            for i in range(1, 51):
                bcast.set_target_ip(f"10.0.{i}.42")
            self.assertEqual(
                bcast.broadcast_targets,
                {"255.255.255.255", "192.168.4.255", "192.168.10.20", "10.0.50.42", "10.0.50.255"},
            )
            self.assertLessEqual(len(bcast.broadcast_targets), 5)
        finally:
            bcast.close()

    def test_telemetry_includes_proto_ver_and_ack_retry(self):
        rx_port = _free_udp_port()
        rx_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        rx_sock.bind(("127.0.0.1", rx_port))
        rx_sock.settimeout(1.5)

        bcast = UdpBroadcaster(ip="127.0.0.1", port=rx_port)
        bcast.set_target_ip("127.0.0.1")
        try:
            bcast.send_data({"speed": 55, "alert": 0})
            raw, _ = rx_sock.recvfrom(2048)
            pkt = json.loads(raw.decode("utf-8"))
            self.assertEqual(pkt["proto_ver"], 2)
            self.assertEqual(pkt["speed"], 55)
            self.assertGreaterEqual(pkt["seq"], 1)

            # Backward-compatible send_immediate
            bcast.send_immediate({"system_command": "noop"}, count=1)
            imm_seen = False
            deadline = time.time() + 1.0
            while time.time() < deadline:
                raw, _ = rx_sock.recvfrom(2048)
                msg = json.loads(raw.decode("utf-8"))
                if msg.get("system_command") == "noop":
                    self.assertEqual(msg["proto_ver"], 2)
                    imm_seen = True
                    break
            self.assertTrue(imm_seen)

            # send_command_with_ack succeeds when ACK arrives after retry
            events = {}
            received_cmds = []

            def wait_event_fn(cmd_id):
                ev = threading.Event()
                events[cmd_id] = ev
                return ev

            def responder():
                attempts = 0
                deadline = time.time() + 2.0
                while time.time() < deadline:
                    try:
                        data, _ = rx_sock.recvfrom(2048)
                    except socket.timeout:
                        break
                    msg = json.loads(data.decode("utf-8"))
                    if msg.get("system_command") == "shutdown":
                        received_cmds.append(msg)
                        attempts += 1
                        if attempts >= 2:
                            events[msg["cmd_id"]].set()
                            return

            t = threading.Thread(target=responder, daemon=True)
            t.start()
            ok = bcast.send_command_with_ack(
                {"system_command": "shutdown"},
                wait_event_fn=wait_event_fn,
                retries=3,
                interval=0.12,
            )
            t.join(timeout=1.0)
            self.assertTrue(ok)
            self.assertGreaterEqual(len(received_cmds), 2)
            self.assertEqual(len(received_cmds[0]["cmd_id"]), 8)
            self.assertEqual(received_cmds[0]["proto_ver"], 2)

            # Returns False if never ACKed
            ok_timeout = bcast.send_command_with_ack(
                {"system_command": "unacked"},
                wait_event_fn=lambda cid: threading.Event(),
                retries=2,
                interval=0.05,
            )
            self.assertFalse(ok_timeout)
        finally:
            bcast.close()
            rx_sock.close()


class TestWebSocketServerV2(unittest.IsolatedAsyncioTestCase):
    async def test_callback_error_isolation_and_clean_stop(self):
        import websockets

        port = _free_tcp_port()
        ws_server = VisorWebSocketServer(host="127.0.0.1", port=port)
        seen = []

        async def flaky_callback(data):
            seen.append(data)
            if data.get("action") == "boom":
                raise RuntimeError("callback failure")

        ws_server.command_callback = flaky_callback

        async with ws_server.start():
            self.assertIsNotNone(ws_server.server)
            async with websockets.connect(f"ws://127.0.0.1:{port}") as client:
                await client.send(json.dumps({"action": "boom"}))
                await client.send(json.dumps({"action": "ok"}))
                await asyncio.sleep(0.1)
                await ws_server.broadcast({"type": "pong"})
                reply = json.loads(await asyncio.wait_for(client.recv(), timeout=1.0))
                self.assertEqual(reply, {"type": "pong"})
                self.assertEqual([d["action"] for d in seen], ["boom", "ok"])
            await ws_server.stop()
            self.assertIsNone(ws_server.server)

    async def test_ping_kwargs_passed_to_websockets_serve(self):
        ws_server = VisorWebSocketServer(host="127.0.0.1", port=_free_tcp_port())
        captured = {}

        class _FakeServeCM:
            async def __aenter__(self):
                return MagicMock()

            async def __aexit__(self, *args):
                return False

        def fake_serve(handler, host, port, **kwargs):
            captured.update(kwargs)
            return _FakeServeCM()

        with patch("communication.websocket_server.websockets.serve", side_effect=fake_serve):
            async with ws_server.start():
                self.assertEqual(captured.get("ping_interval"), 15)
                self.assertEqual(captured.get("ping_timeout"), 10)
        self.assertIsNone(ws_server.server)


class TestMainControllerV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mc = _load_main_controller_module()

    def test_hud_host_cli_and_initial_boot_payload_slim(self):
        ctrl, mock_bcast, mock_listen, _, _ = _make_stub_controller(self.mc, hud_host="127.0.0.1")
        mock_bcast.set_target_ip.assert_called_once_with("127.0.0.1")
        self.assertEqual(mock_listen.ack_callback, ctrl._on_udp_ack)

        boot_payload = mock_bcast.send_data.call_args[0][0]
        encoded = json.dumps(boot_payload, separators=(",", ":")).encode("utf-8")
        self.assertEqual(boot_payload["proto_ver"], 2)
        self.assertLess(len(encoded), 512)
        self.assertNotIn("radar_targets", boot_payload)
        self.assertNotIn("ai_results", boot_payload)

    def test_cross_thread_ws_broadcast(self):
        ctrl, _, _, mock_ws, mock_bt = _make_stub_controller(self.mc)
        received = []

        async def fake_ws_broadcast(payload):
            received.append(payload)

        mock_ws.broadcast = fake_ws_broadcast

        loop = asyncio.new_event_loop()
        loop_ready = threading.Event()

        def run_loop():
            asyncio.set_event_loop(loop)
            ctrl._loop = loop
            loop_ready.set()
            loop.run_forever()

        t = threading.Thread(target=run_loop, daemon=True)
        t.start()
        try:
            loop_ready.wait(timeout=1.0)
            ctrl.broadcast_to_clients({"type": "pong", "from": "bt_worker"})
            deadline = time.time() + 1.0
            while not received and time.time() < deadline:
                time.sleep(0.01)
            self.assertEqual(received, [{"type": "pong", "from": "bt_worker"}])
            mock_bt.broadcast.assert_called_with({"type": "pong", "from": "bt_worker"})
        finally:
            loop.call_soon_threadsafe(loop.stop)
            t.join(timeout=1.0)
            loop.close()

    def test_symmetric_command_responses_and_windows_shutdown_guard(self):
        ctrl, mock_bcast, _, _, _ = _make_stub_controller(self.mc)
        sent = []
        ctrl.broadcast_to_clients = lambda p: sent.append(p)

        # ping -> pong
        ctrl.handle_command({"action": "ping"})
        self.assertEqual(sent[-1]["type"], "pong")

        # toggle_recording
        ctrl.handle_command({"action": "toggle_recording", "enabled": True})
        self.assertEqual(sent[-1]["type"], "notification")

        # set_exhibition
        sent.clear()
        ctrl.handle_command({"action": "set_exhibition", "enabled": False})
        self.assertEqual([m["type"] for m in sent], ["exhibition_status", "notification"])

        # start/stop/get trip logs
        sent.clear()
        ctrl.handle_command({"action": "start_trip_log", "label": "Demo"})
        self.assertEqual([m["type"] for m in sent], ["trip_status", "notification"])
        sent.clear()
        ctrl.handle_command({"action": "stop_trip_log"})
        self.assertEqual([m["type"] for m in sent], ["trip_summary", "notification"])
        sent.clear()
        ctrl.handle_command({"action": "get_trip_logs"})
        self.assertEqual([m["type"] for m in sent], ["trip_logs_list"])

        # test_hud_pulse notification routed symmetrically
        sent.clear()
        with patch.object(self.mc.threading, "Thread") as mock_thread:
            ctrl.handle_command({"action": "test_hud_pulse"})
            mock_thread.return_value.start.assert_called_once()
        self.assertEqual([m["type"] for m in sent], ["notification"])

        # system_power target='pi5' guarded on Windows (never executes OS poweroff)
        sent.clear()
        with (
            patch.object(self.mc.os, "name", "nt"),
            patch.object(self.mc.os, "system") as mock_sys,
            patch.object(self.mc.subprocess, "run") as mock_run,
        ):
            ctrl.handle_command({"action": "system_power", "target": "pi5"})
            mock_sys.assert_not_called()
            mock_run.assert_not_called()
        self.assertEqual([m["type"] for m in sent], ["notification"])

    def test_ack_wiring_for_set_hud_config_and_pizero_shutdown(self):
        ctrl, mock_bcast, _, _, _ = _make_stub_controller(self.mc)
        ctrl.broadcast_to_clients = lambda p: None
        calls = []

        def fake_send_with_ack(command, wait_event_fn=None, retries=3, interval=0.15):
            ev = wait_event_fn("cid-1234")
            calls.append((command, ev))
            ctrl._on_udp_ack({"type": "cmd_ack", "cmd_id": "cid-1234", "ok": True}, ("127.0.0.1", 5006))
            return ev.wait(timeout=0.5)

        mock_bcast.send_command_with_ack.side_effect = fake_send_with_ack

        with patch.object(self.mc, "save_config", lambda cfg: None):
            ctrl.handle_command({"action": "set_hud_config", "config": {"brightness": 180}})
        ctrl.handle_command({"action": "system_power", "target": "pizero"})

        deadline = time.time() + 1.0
        while len(calls) < 2 and time.time() < deadline:
            time.sleep(0.01)

        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0]["hud_config"]["brightness"], 180)
        self.assertEqual(calls[1][0]["system_command"], "shutdown")
        self.assertEqual(len(ctrl._pending_acks), 0)

    def test_duplicate_camera_source_guard(self):
        # Configured duplicate source (0 vs "0") outside demo mode disables reader_rear
        ctrl, _, _, _, _ = _make_stub_controller(self.mc, demo_mode=False, cfg_front=0, cfg_rear="0")
        self.assertTrue(ctrl.reader_rear.is_dummy)
        self.assertFalse(ctrl.reader_rear.is_hardware_connected)

        # Runtime actual_source duplicate caught on re-check after start()
        ctrl2, _, _, _, _ = _make_stub_controller(self.mc, demo_mode=False, cfg_front="/dev/video0", cfg_rear="/dev/video1")
        self.assertFalse(ctrl2.reader_rear.is_dummy)
        ctrl2.reader_front.is_hardware_connected = True
        ctrl2.reader_rear.is_hardware_connected = True
        ctrl2.reader_front.actual_source = "/dev/video0"
        ctrl2.reader_rear.actual_source = "/dev/video0"
        ctrl2._check_duplicate_camera_sources()
        self.assertTrue(ctrl2.reader_rear.is_dummy)

        # Demo mode is unaffected
        ctrl_demo, _, _, _, _ = _make_stub_controller(self.mc, demo_mode=True, cfg_front=0, cfg_rear=0)
        self.assertFalse(ctrl_demo.reader_rear.is_dummy)

    def test_no_frame_keepalive_sends_slim_hud_payload(self):
        ctrl, mock_bcast, mock_listen, mock_ws, mock_bt = _make_stub_controller(self.mc)
        mock_listen.get_last_heartbeat.return_value = (0.0, {}, None)
        ctrl.ws_server.broadcast = MagicMock(side_effect=lambda p: asyncio.sleep(0))

        class _NoopWSContext:
            async def __aenter__(self):
                return MagicMock()

            async def __aexit__(self, *args):
                return False

        ctrl.ws_server.start = lambda: _NoopWSContext()
        ctrl.vision_loop = MagicMock(side_effect=lambda: asyncio.sleep(0, result=(None, None, [])))

        sent_hud = []
        # Boot packet already fired in __init__; capture 1st no-frame keepalive tick
        mock_bcast.send_data.side_effect = lambda p: (sent_hud.append(p), setattr(ctrl, "running", False))

        asyncio.run(ctrl.main_loop())

        self.assertEqual(len(sent_hud), 1)
        keepalive = sent_hud[0]
        encoded = json.dumps(keepalive, separators=(",", ":")).encode("utf-8")
        self.assertEqual(keepalive["proto_ver"], 2)
        self.assertLess(len(encoded), 512)
        self.assertNotIn("radar_targets", keepalive)
        self.assertNotIn("ai_results", keepalive)
        self.assertNotIn("pi5_log", keepalive)


if __name__ == "__main__":
    unittest.main()
