import socket
import json
import threading
import time

class UdpBroadcaster:
    """
    負責將 V.I.S.O.R. 的儀表數據透過獨立高效能背景線程 (20Hz) 發送至區域網路 (Pi Zero HUD)。
    具備單播優先防風暴機制、封包序號追蹤與斷線自動廣播探測，避免 2.4GHz 廣播干擾藍牙傳輸。
    """
    def __init__(self, ip='255.255.255.255', port=5005):
        self.broadcast_ip = ip
        self.port = port
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        
        self.latest_data = {}
        self.data_lock = threading.Lock()
        self.running = True
        self.broadcast_targets = {'255.255.255.255', '192.168.4.255'}
        self.unicast_ip = None
        self.last_unicast_seen = 0.0
        self._seq = 0
        self._last_discovery_bcast = 0.0
        
        # 啟動獨立 20Hz 恆定背景執行緒 (每 50ms 一次，永不阻塞)
        self.worker_thread = threading.Thread(target=self._broadcast_loop, daemon=True)
        self.worker_thread.start()

    def set_target_ip(self, ip: str):
        if ip and ip != '0.0.0.0':
            with self.data_lock:
                self.unicast_ip = ip
                self.last_unicast_seen = time.time()
                self.broadcast_targets.add(ip)
                if '.' in ip:
                    subnet_broadcast = '.'.join(ip.split('.')[:3]) + '.255'
                    self.broadcast_targets.add(subnet_broadcast)

    def send_data(self, data: dict):
        """
        主迴圈更新最新遙測數據快取 (0ms 耗時)
        """
        with self.data_lock:
            self.latest_data = data

    def send_immediate(self, data: dict, count: int = 5):
        """
        立即直接透過 socket 發送高優先級指令封包（如 shutdown / system_command），
        繞過 latest_data 快取與定時迴圈，並連發 count 次確保 UDP 必定送達。
        """
        try:
            message = json.dumps(data).encode('utf-8')
            with self.data_lock:
                targets = set(self.broadcast_targets)
                if self.unicast_ip:
                    targets.add(self.unicast_ip)
            for _ in range(count):
                for target in targets:
                    try:
                        self.socket.sendto(message, (target, self.port))
                    except Exception:
                        pass
                time.sleep(0.01)
        except Exception as e:
            print(f"[UDP_BROADCASTER] send_immediate error: {e}")

    def _broadcast_loop(self):
        """
        獨立背景定時發送迴圈：
        - 已鎖定 HUD 單播 IP (<8s 心跳)：純 Unicast 20Hz 穩定發送，避免 L2 廣播風暴干擾 2.4GHz 藍牙
        - 尚未發現 HUD 或逾時離線：降頻至 1Hz 廣播探測，兼顧自動重連與射頻靜音
        """
        while self.running:
            now = time.time()
            with self.data_lock:
                data_copy = dict(self.latest_data) if self.latest_data else None
                unicast_ip = self.unicast_ip
                last_seen = self.last_unicast_seen
                targets = set(self.broadcast_targets)

            if data_copy:
                use_unicast = bool(unicast_ip and (now - last_seen) < 8.0)
                should_send = use_unicast or ((now - self._last_discovery_bcast) >= 1.0)
                if should_send:
                    try:
                        self._seq += 1
                        data_copy["seq"] = self._seq
                        message = json.dumps(data_copy).encode('utf-8')
                        if use_unicast:
                            self.socket.sendto(message, (unicast_ip, self.port))
                        else:
                            self._last_discovery_bcast = now
                            for target in targets:
                                try:
                                    self.socket.sendto(message, (target, self.port))
                                except Exception:
                                    pass
                    except Exception:
                        pass

            time.sleep(0.05)  # 20 Hz 恆定檢查/單播節拍

    def close(self):
        self.running = False
        try:
            self.socket.close()
        except Exception:
            pass
