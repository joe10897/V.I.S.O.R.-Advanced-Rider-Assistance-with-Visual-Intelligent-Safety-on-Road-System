import json
import os
import queue
import socket
import subprocess
import threading
import time

from visor_protocol import is_priority_bt_packet


class VisorBluetoothServer:
    """
    V.I.S.O.R. 原生藍牙通訊伺服器 (Native RFCOMM / SPP) - V2 強化抗斷訊與零阻塞架構
    1. 雙佇列隔離 (priority_queue / send_queue)：
       一般遙測永遠無法擠掉高優先級回應 (pong / trip_summary / notification / snapshot_* / alert==1)。
    2. 零阻塞廣播 (put_nowait) 與事件喚醒發送：
       高優先級封包永遠優先被 _send_worker 排空發送。
    3. 連線逾時狀態重置與健康計數器：
       每次新連線 accept 與逾時斷線例外處理皆重置 consecutive_timeouts = 0，
       並維護 tx_count / tx_errors / reconnect_count / last_rx_time。
    """

    def __init__(self, name="VISOR_Core", channel=1):
        self.name = name
        self.channel = channel
        self.server_sock = None
        self.client_sock = None
        self.client_addr = None
        self.running = False
        self.client_connected = False
        self.command_callback = None

        self.priority_queue = queue.Queue(maxsize=30)
        self.send_queue = queue.Queue(maxsize=30)
        self.command_queue = queue.Queue(maxsize=30)
        self._tx_event = threading.Event()
        self._state_lock = threading.Lock()

        self.receiver_thread = None
        self.sender_thread = None
        self.cmd_worker_thread = None
        self._bt_agent_proc = None
        self._last_telemetry_time = 0.0

        # Health & diagnostics counters
        self.consecutive_timeouts = 0
        self.tx_count = 0
        self.tx_errors = 0
        self.reconnect_count = 0
        self.last_rx_time = 0.0
        self._has_connected_once = False

    def start(self):
        print(f"[INFO] 啟動原生藍牙 RFCOMM 伺服器 (頻道 {self.channel}, 名稱: {self.name})...")

        # 確保免螢幕自動配對代理人運行 (無接螢幕時自動批准配對碼，支援 Pixel 7a 等新手機)
        try:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            agent_path = os.path.join(base_dir, "visor_bt_agent.py")
            if os.path.exists(agent_path):
                self._bt_agent_proc = subprocess.Popen(
                    ["python3", agent_path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                print("[BT] 藍牙免螢幕自動配對代理人已在背景運作 (NoInputNoOutput)")
        except Exception:
            self._bt_agent_proc = None

        self.running = True
        self.cmd_worker_thread = threading.Thread(target=self._command_worker, daemon=True)
        self.cmd_worker_thread.start()
        self.receiver_thread = threading.Thread(target=self._run_server, daemon=True)
        self.receiver_thread.start()
        self.sender_thread = threading.Thread(target=self._send_worker, daemon=True)
        self.sender_thread.start()

    def _drain_queue(self, q: queue.Queue):
        while not q.empty():
            try:
                q.get_nowait()
            except queue.Empty:
                break

    def _reset_consecutive_timeouts(self):
        with self._state_lock:
            self.consecutive_timeouts = 0

    def _command_worker(self):
        """專屬單一指令工作執行緒：依序非同步處理手機指令，完全不建立額外系統執行緒"""
        while self.running:
            try:
                cmd = self.command_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            try:
                if self.command_callback:
                    self.command_callback(cmd)
            except Exception as e:
                print(f"[BT] 指令執行異常: {e}")

    def _on_client_accepted(self, client_sock, client_info):
        """Reset per-session state whenever a new RFCOMM client connects."""
        with self._state_lock:
            self.consecutive_timeouts = 0
            if self._has_connected_once:
                self.reconnect_count += 1
            else:
                self._has_connected_once = True
            self.client_sock = client_sock
            self.client_addr = client_info
            self.client_connected = True

    def _run_server(self):
        while self.running:
            try:
                if hasattr(socket, "AF_BLUETOOTH") and hasattr(socket, "BTPROTO_RFCOMM"):
                    if self.server_sock:
                        try:
                            self.server_sock.close()
                        except Exception:
                            pass

                    self.server_sock = socket.socket(
                        socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM
                    )
                    self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

                    bind_addr = "00:00:00:00:00:00"
                    bound = False
                    for ch in [self.channel, 1, 2, 3]:
                        try:
                            self.server_sock.bind((bind_addr, ch))
                            self.channel = ch
                            bound = True
                            break
                        except OSError as b_err:
                            if b_err.errno == 98:  # Address already in use
                                time.sleep(0.5)
                                continue
                            raise b_err

                    if not bound:
                        time.sleep(1.5)
                        continue

                    self.server_sock.listen(1)
                    print(f"[BT] 藍牙序列埠伺服器監聽中 (頻道 {self.channel})，等待手機連線...")

                    while self.running:
                        try:
                            client_sock, client_info = self.server_sock.accept()
                            client_sock.settimeout(2.0)
                            self._on_client_accepted(client_sock, client_info)
                            print(f"[BT] 📱 手機已透過藍牙連線！裝置位址: {client_info}")

                            buffer = ""
                            while self.running and self.client_connected:
                                try:
                                    data = self.client_sock.recv(1024)
                                    if not data:
                                        break
                                    self.last_rx_time = time.time()
                                    buffer += data.decode("utf-8", errors="replace")
                                    lines = buffer.split("\n")
                                    buffer = lines.pop()
                                    for line in lines:
                                        line = line.strip()
                                        if line and self.command_callback:
                                            try:
                                                parsed = json.loads(line)
                                                if self.command_queue.full():
                                                    try:
                                                        self.command_queue.get_nowait()
                                                    except queue.Empty:
                                                        pass
                                                self.command_queue.put_nowait(parsed)
                                            except Exception as parse_e:
                                                print(f"[BT] 指令格式錯誤: {parse_e}")
                                except (socket.timeout, TimeoutError):
                                    # 手機純接收遙測未發送指令時超時為正常現象，繼續保持連線
                                    continue
                                except Exception as rx_e:
                                    if self.running and self.client_connected:
                                        print(f"[BT] 接收異常中斷: {rx_e}")
                                    break

                            print("[BT] 手機藍牙連線已斷開。")
                            self.client_connected = False
                            try:
                                if self.client_sock:
                                    self.client_sock.close()
                            except Exception:
                                pass
                            self.client_sock = None
                        except Exception:
                            if self.running:
                                self.client_connected = False
                                time.sleep(0.5)
                else:
                    print("[WARN] 本機 Python 不支援 AF_BLUETOOTH，進入模擬模式。")
                    time.sleep(5)
            except Exception:
                if self.running:
                    time.sleep(2)

    def _next_outbound_payload(self):
        """Always drain priority_queue before send_queue."""
        self._tx_event.clear()
        try:
            return self.priority_queue.get_nowait()
        except queue.Empty:
            pass
        try:
            return self.send_queue.get_nowait()
        except queue.Empty:
            return None

    def _send_worker(self):
        """專屬後台發送執行緒，優先排空高優先級佇列再發送一般遙測"""
        while self.running:
            payload = self._next_outbound_payload()
            if payload is None:
                self._tx_event.wait(timeout=0.1)
                continue

            sock = self.client_sock
            if self.client_connected and sock:
                packet_failed = False
                try:
                    data = (json.dumps(payload) + "\n").encode("utf-8")
                    chunk_size = 512
                    total_sent = 0
                    start_tx = time.time()

                    while total_sent < len(data) and self.client_connected:
                        try:
                            sent = sock.send(data[total_sent:total_sent + chunk_size])
                            if sent == 0:
                                raise ConnectionResetError("BT socket sent 0 bytes")
                            total_sent += sent
                            self._reset_consecutive_timeouts()
                            if len(data) > 1024:
                                time.sleep(0.003)  # 釋放時間槽讓 RFCOMM 緩衝區平滑清空
                        except (socket.timeout, TimeoutError):
                            if time.time() - start_tx > 2.5:
                                packet_failed = True
                                with self._state_lock:
                                    self.consecutive_timeouts += 1
                                    timeouts = self.consecutive_timeouts
                                self.tx_errors += 1
                                print(f"[BT] 單封包傳輸嚴重堵塞 (>2.5s)，補齊換行符號以維持封包分界 (連續 {timeouts} 次)")
                                try:
                                    sock.send(b"\n")
                                except Exception:
                                    pass
                                break
                            time.sleep(0.01)
                            continue

                    if not packet_failed and total_sent == len(data):
                        self.tx_count += 1

                    with self._state_lock:
                        timeouts = self.consecutive_timeouts
                    if timeouts >= 3:
                        print(f"[BT] 藍牙連續發送逾時 {timeouts} 次，鏈路死結，主動重置連線")
                        raise TimeoutError("Consecutive RFCOMM timeouts")

                except Exception as tx_e:
                    print(f"[BT] 發送封包中斷或逾時: {tx_e}")
                    if not packet_failed:
                        self.tx_errors += 1
                    # Reset timeout counter on disconnect so next client starts clean
                    self._reset_consecutive_timeouts()
                    self.client_connected = False
                    try:
                        if self.client_sock:
                            self.client_sock.close()
                    except Exception:
                        pass
                    self.client_sock = None
                    self._drain_queue(self.priority_queue)
                    self._drain_queue(self.send_queue)

    def broadcast(self, payload):
        """
        嚴格零阻塞廣播：將封包推入對應優先級佇列，永不等待鎖或佇列空間
        """
        if not isinstance(payload, dict):
            return
        if not self.client_connected:
            return

        is_priority = is_priority_bt_packet(payload)

        # 針對藍牙 SPP 頻寬進行遙測平滑限速 (約 4.5Hz)，高優先級通知、校正圖與照片則 100% 立即排入
        if not is_priority:
            now = time.time()
            if now - self._last_telemetry_time < 0.22:
                return
            self._last_telemetry_time = now

        target_q = self.priority_queue if is_priority else self.send_queue
        try:
            if target_q.full():
                try:
                    target_q.get_nowait()
                except queue.Empty:
                    pass
            target_q.put_nowait(payload)
            self._tx_event.set()
        except queue.Full:
            pass
        except Exception:
            pass

    def stop(self):
        self.running = False
        self.client_connected = False
        self._tx_event.set()
        if self._bt_agent_proc is not None:
            try:
                if self._bt_agent_proc.poll() is None:
                    self._bt_agent_proc.terminate()
                    try:
                        self._bt_agent_proc.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        self._bt_agent_proc.kill()
            except Exception:
                pass
            self._bt_agent_proc = None
        if self.client_sock:
            try:
                self.client_sock.close()
            except Exception:
                pass
            self.client_sock = None
        if self.server_sock:
            try:
                self.server_sock.close()
            except Exception:
                pass
            self.server_sock = None
        print("[INFO] 藍牙伺服器已停止。")
