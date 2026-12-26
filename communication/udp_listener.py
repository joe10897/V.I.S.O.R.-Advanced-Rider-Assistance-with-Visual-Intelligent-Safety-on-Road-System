import json
import socket
import threading
import time


class UdpListener:
    """
    負責監聽來自區域網路的 UDP 封包 (HUD 心跳與 cmd_ack 指令確認)。
    """

    def __init__(self, port=5006):
        self.port = port
        self.running = False
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Allow multiple sockets to bind to this port (useful for development)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.socket.bind(("0.0.0.0", self.port))
            print(f"[INFO] UDP Listener bound to port {self.port}")
        except Exception as e:
            print(f"[ERROR] UDP Bind failed: {e}")

        self.lock = threading.Lock()
        self.latest_data = {}
        self.last_received_time = 0.0
        self.last_addr = None
        self.ack_callback = None
        self.thread = threading.Thread(target=self._listen_loop, daemon=True)

    def start(self):
        self.running = True
        self.thread.start()

    def _listen_loop(self):
        while self.running:
            try:
                self.socket.settimeout(1.0)
                data, addr = self.socket.recvfrom(2048)

                try:
                    payload = json.loads(data.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue

                if not isinstance(payload, dict):
                    continue

                if payload.get("type") == "cmd_ack":
                    cb = self.ack_callback
                    if cb is not None:
                        try:
                            cb(payload, addr)
                        except Exception as cb_err:
                            print(f"[ERROR] UDP ACK callback error: {cb_err}")
                    continue

                now = time.time()
                with self.lock:
                    self.latest_data = payload
                    self.last_received_time = now
                    if addr and addr[0]:
                        self.last_addr = addr[0]

            except socket.timeout:
                continue
            except Exception as e:
                if not self.running:
                    break
                print(f"[ERROR] UDP Listen Error: {e}")
                time.sleep(0.05)

    def get_last_heartbeat(self):
        with self.lock:
            return self.last_received_time, dict(self.latest_data), self.last_addr

    def stop(self):
        self.running = False
        try:
            self.socket.close()
        except Exception:
            pass
