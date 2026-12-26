import importlib
import json
import os
import socket
import sys
import threading
import time
import types
import unittest
from unittest.mock import patch

from PIL import Image

from hud.display_backend import (
    HeadlessOledBackend,
    LumaOledBackend,
    SCREEN_H,
    SCREEN_W,
    VirtualOledBackend,
)


def _make_hud_client(backend=None, **kwargs):
    from hud.hud_client import HudClient

    if backend is None:
        backend = HeadlessOledBackend()
    kwargs.setdefault("port", 0)
    kwargs.setdefault("hb_port", 0)
    return HudClient(backend=backend, **kwargs)


class _TrackingLock:
    """Wrap threading.Lock so tests can verify critical sections are held."""

    def __init__(self):
        self._lock = threading.Lock()
        self._local = threading.local()

    @property
    def held_by_current_thread(self) -> bool:
        return getattr(self._local, "depth", 0) > 0

    def __enter__(self):
        self._lock.acquire()
        self._local.depth = getattr(self._local, "depth", 0) + 1
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self._local.depth = max(0, getattr(self._local, "depth", 1) - 1)
        self._lock.release()
        return False


class TestHudV2(unittest.TestCase):
    def test_import_hud_client_without_luma(self):
        orig_luma = {k: v for k, v in sys.modules.items() if k == "luma" or k.startswith("luma.")}
        try:
            for key in list(orig_luma):
                sys.modules.pop(key, None)
            with patch.dict(sys.modules, {"luma": None, "luma.core": None, "luma.oled": None}):
                sys.modules.pop("hud.hud_client", None)
                mod = importlib.import_module("hud.hud_client")
                self.assertTrue(hasattr(mod, "HudClient"))
                client = mod.HudClient(port=0, headless=True)
                try:
                    self.assertIsInstance(client.device, HeadlessOledBackend)
                    self.assertTrue(client.virtual_mode)
                finally:
                    client.sock.close()
        finally:
            sys.modules.update(orig_luma)

    def test_headless_backend_render_mirror_flip_invert(self):
        from hud.hud_client import HudCanvas

        backend = HeadlessOledBackend(preferred_model="SH1106")
        client = _make_hud_client(backend=backend, mirror=False, flip_v=False)
        try:
            # Draw asymmetric pixel near top-left (x=2, y=3)
            with HudCanvas(client) as draw:
                draw.point((2, 3), fill="white")
            self.assertEqual(backend.frames_rendered, 1)
            self.assertEqual(backend.last_image.getpixel((2, 3)), 255)
            self.assertEqual(backend.last_image.getpixel((SCREEN_W - 1 - 2, 3)), 0)

            # Horizontal mirror
            client.mirror = True
            client.flip_v = False
            with HudCanvas(client) as draw:
                draw.point((2, 3), fill="white")
            self.assertEqual(backend.frames_rendered, 2)
            self.assertEqual(backend.last_image.getpixel((SCREEN_W - 1 - 2, 3)), 255)
            self.assertEqual(backend.last_image.getpixel((2, 3)), 0)

            # Horizontal mirror + vertical flip
            client.flip_v = True
            with HudCanvas(client) as draw:
                draw.point((2, 3), fill="white")
            self.assertEqual(backend.frames_rendered, 3)
            self.assertEqual(backend.last_image.getpixel((SCREEN_W - 1 - 2, SCREEN_H - 1 - 3)), 255)

            # Contrast, invert, clear, close
            backend.contrast(80)
            self.assertEqual(backend.contrast_level, 80)
            backend.invert(True)
            self.assertTrue(backend.inverted)
            backend.clear()
            self.assertTrue(backend.cleared)
            backend.close()
            self.assertTrue(backend.closed)
        finally:
            client.sock.close()

    def test_luma_backend_lazy_probe_order_and_contrast(self):
        calls = []

        class _FakeDev:
            def __init__(self, serial, width, height, rotate):
                self.serial = serial
                self.contrast_val = None
                self.inverted = None
                self.cleared = False
                calls.append(("dev", serial[0], serial[1], width, height, rotate))

            def contrast(self, val):
                self.contrast_val = val

            def invert(self, enabled):
                self.inverted = enabled

            def clear(self):
                self.cleared = True

        def _fake_i2c(port, address):
            calls.append(("i2c", port, address))
            if address == 0x3C:
                raise OSError("no ack at 0x3C")
            return (port, address)

        def _make_driver(name):
            def _ctor(serial, width, height, rotate):
                calls.append(("ctor", name, serial[1]))
                if name == "SH1106":
                    raise OSError("not sh1106")
                return _FakeDev(serial, width, height, rotate)
            return _ctor

        fake_luma = types.ModuleType("luma")
        fake_core = types.ModuleType("luma.core")
        fake_iface = types.ModuleType("luma.core.interface")
        fake_serial = types.ModuleType("luma.core.interface.serial")
        fake_serial.i2c = _fake_i2c
        fake_oled = types.ModuleType("luma.oled")
        fake_device = types.ModuleType("luma.oled.device")
        fake_device.sh1106 = _make_driver("SH1106")
        fake_device.ssd1306 = _make_driver("SSD1306")

        with patch.dict(
            sys.modules,
            {
                "luma": fake_luma,
                "luma.core": fake_core,
                "luma.core.interface": fake_iface,
                "luma.core.interface.serial": fake_serial,
                "luma.oled": fake_oled,
                "luma.oled.device": fake_device,
            },
        ):
            backend = LumaOledBackend(port=1, preferred_model="SH1106", rotate=2)
            self.assertTrue(backend.init())
            self.assertEqual(backend.model_name, "SSD1306")
            self.assertEqual(backend.address, 0x3D)
            self.assertEqual(backend._device.contrast_val, 200)
            i2c_addrs = [c[2] for c in calls if c[0] == "i2c"]
            self.assertEqual(i2c_addrs, [0x3C, 0x3D, 0x3C, 0x3D])
            backend.close()

    def test_virtual_oled_falls_back_to_headless_when_gui_unavailable(self):
        with patch.dict(sys.modules, {"tkinter": None}):
            backend = VirtualOledBackend(preferred_model="SSD1306", scale=4)
            self.assertTrue(backend.is_headless_fallback)
            img = Image.new("1", (SCREEN_W, SCREEN_H), 0)
            backend.display(img)
            self.assertEqual(backend.frames_rendered, 1)
            backend.contrast(120)
            self.assertEqual(backend.contrast_level, 120)
            backend.invert(True)
            self.assertTrue(backend.inverted)
            backend.close()
            self.assertTrue(backend.closed)

    def test_cold_boot_waits_10s_before_offline_demo(self):
        client = _make_hud_client()
        try:
            events = []

            def _fake_lost(now, waiting=False):
                events.append(("lost", waiting))
                client.running = False

            def _fake_demo(now):
                events.append(("demo", True))
                client.running = False

            with patch.object(client, "_render_lost_signal", side_effect=_fake_lost), \
                 patch.object(client, "_render_offline_demo", side_effect=_fake_demo):
                # 5s after cold boot: stay in waiting / lost signal state
                client.last_received = 0.0
                client._boot_time = time.time() - 5.0
                client.running = True
                client._render_loop()
                self.assertEqual(events[-1], ("lost", True))

                # 11s after cold boot: enter offline demo
                client._boot_time = time.time() - 11.0
                client.running = True
                client._render_loop()
                self.assertEqual(events[-1], ("demo", True))
        finally:
            client.sock.close()

    def test_hud_rotate_empty_string_does_not_crash(self):
        with patch.dict(os.environ, {"HUD_ROTATE": ""}, clear=False):
            client = _make_hud_client()
            try:
                self.assertEqual(client.rotate_val, 0)
            finally:
                client.sock.close()

    def test_invalid_model_falls_back_to_sh1106(self):
        for bad_model in ("INVALID", "", "OLED99"):
            client = _make_hud_client(model=bad_model)
            try:
                self.assertEqual(client.preferred_model, "SH1106")
                self.assertEqual(client.device_model, "SH1106")
            finally:
                client.sock.close()

        client_ok = _make_hud_client(model="ssd1306")
        try:
            self.assertEqual(client_ok.preferred_model, "SSD1306")
            self.assertEqual(client_ok.device_model, "SSD1306")
        finally:
            client_ok.sock.close()

    def test_pi5_ip_accesses_protected_by_data_lock(self):
        client = _make_hud_client()
        lock = _TrackingLock()
        client.data_lock = lock
        recorded_states = []

        class _CheckedClient:
            def __getattribute__(self, name):
                if name == "pi5_ip":
                    recorded_states.append(("read", lock.held_by_current_thread))
                return object.__getattribute__(client, name)

            def __setattr__(self, name, value):
                if name == "pi5_ip":
                    recorded_states.append(("write", lock.held_by_current_thread))
                object.__setattr__(client, name, value)

        proxy = _CheckedClient()
        hb_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        hb_sock.bind(("127.0.0.1", 0))
        hb_port = hb_sock.getsockname()[1]
        hb_sock.settimeout(1.0)

        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            client.hb_port = hb_port
            payload = json.dumps({"seq": 1, "speed": 42}).encode("utf-8")
            sender.sendto(payload, ("127.0.0.1", client.port))

            # Run receiver until packet processed
            def _stop_after_sleep(_secs):
                client.running = False

            t = threading.Thread(target=lambda: (time.sleep(0.05), setattr(client, "running", False)))
            t.start()
            from hud.hud_client import HudClient
            HudClient._network_receiver_loop(proxy)
            t.join(timeout=2.0)

            self.assertEqual(client.pi5_ip, "127.0.0.1")

            # Run one heartbeat iteration and verify lock held on pi5_ip read and proto_ver==2
            client.running = True
            with patch("hud.hud_client.time.sleep", side_effect=_stop_after_sleep):
                HudClient._heartbeat_loop(proxy)

            hb_data, _ = hb_sock.recvfrom(2048)
            hb_json = json.loads(hb_data.decode("utf-8"))
            self.assertEqual(hb_json["proto_ver"], 2)

            self.assertTrue(recorded_states, "Expected pi5_ip accesses to be recorded")
            self.assertTrue(
                all(held for _, held in recorded_states),
                f"pi5_ip accessed without data_lock: {recorded_states}",
            )
        finally:
            sender.close()
            hb_sock.close()
            client.sock.close()

    def test_dynamic_model_switch_resets_last_brightness_and_guards_types(self):
        backend = HeadlessOledBackend(preferred_model="SH1106")
        client = _make_hud_client(backend=backend)
        try:
            client.last_brightness = 55
            backend.contrast_level = 55

            # Switch SH1106 -> SSD1306 while requesting brightness=55;
            # resetting last_brightness=200 inside init_oled() forces re-application.
            client._render_telemetry(
                {
                    "speed": 50,
                    "tilt": 5,
                    "warning": {"direction": None, "level": "warning", "dist": 6.0},
                    "hud_config": {"oled_model": "SSD1306", "brightness": 55},
                },
                time.time(),
            )
            self.assertEqual(client.device_model, "SSD1306")
            self.assertEqual(client.last_brightness, 55)
            self.assertEqual(backend.contrast_level, 55)

            # Non-string oled_model and None warning direction must not crash
            client._render_telemetry(
                {
                    "speed": 30,
                    "tilt": -2,
                    "warning": {"direction": None, "level": "danger", "dist": 2.5},
                    "hud_config": {"oled_model": 12345, "brightness": 180},
                },
                time.time(),
            )
            self.assertEqual(client.device_model, "SSD1306")
            self.assertEqual(backend.contrast_level, 180)
            self.assertGreaterEqual(backend.frames_rendered, 2)
        finally:
            client.sock.close()

    def test_udp_cmd_id_sends_ack_loopback(self):
        ack_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        ack_sock.bind(("127.0.0.1", 0))
        hb_port = ack_sock.getsockname()[1]
        ack_sock.settimeout(2.0)

        client = _make_hud_client(hb_port=hb_port)
        recv_thread = threading.Thread(target=client._network_receiver_loop, daemon=True)
        recv_thread.start()

        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            pkt = json.dumps({"cmd_id": "abc12345", "seq": 7, "speed": 65}).encode("utf-8")
            sender.sendto(pkt, ("127.0.0.1", client.port))

            raw_ack, _ = ack_sock.recvfrom(1024)
            ack = json.loads(raw_ack.decode("utf-8"))
            self.assertEqual(
                ack,
                {"type": "cmd_ack", "cmd_id": "abc12345", "ok": True, "proto_ver": 2},
            )
        finally:
            client.running = False
            recv_thread.join(timeout=2.0)
            sender.close()
            ack_sock.close()
            client.sock.close()

    def test_virtual_shutdown_sends_ack_and_never_calls_os_system(self):
        ack_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        ack_sock.bind(("127.0.0.1", 0))
        hb_port = ack_sock.getsockname()[1]
        ack_sock.settimeout(2.0)

        client = _make_hud_client(hb_port=hb_port)
        self.assertTrue(client.virtual_mode)

        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            pkt = json.dumps({"system_command": "shutdown", "cmd_id": "shut0001"}).encode("utf-8")
            with patch("hud.hud_client.os.system") as mock_system, \
                 patch("hud.hud_client.os.name", "posix"):
                sender.sendto(pkt, ("127.0.0.1", client.port))
                client._network_receiver_loop()

                mock_system.assert_not_called()
                self.assertTrue(client.shutdown_requested)
                self.assertFalse(client.running)

            raw_ack, _ = ack_sock.recvfrom(1024)
            ack = json.loads(raw_ack.decode("utf-8"))
            self.assertEqual(
                ack,
                {"type": "cmd_ack", "cmd_id": "shut0001", "ok": True, "proto_ver": 2},
            )
        finally:
            sender.close()
            ack_sock.close()
            client.sock.close()

    def test_heartbeat_closes_socket_on_exit(self):
        client = _make_hud_client()
        created_socks = []
        orig_socket = socket.socket

        def _spy_socket(*args, **kwargs):
            s = orig_socket(*args, **kwargs)
            created_socks.append(s)
            return s

        try:
            with patch("hud.hud_client.socket.socket", side_effect=_spy_socket), \
                 patch("hud.hud_client.time.sleep", side_effect=lambda _t: setattr(client, "running", False)):
                client._heartbeat_loop()

            self.assertEqual(len(created_socks), 1)
            self.assertEqual(created_socks[0].fileno(), -1)
        finally:
            client.sock.close()


if __name__ == "__main__":
    unittest.main()
