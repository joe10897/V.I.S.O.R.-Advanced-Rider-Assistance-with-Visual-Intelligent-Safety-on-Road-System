# Communication

## Overview
Provides the V.I.S.O.R. transport layer connecting the main unit to the mobile companion app and the Pi Zero HUD over Bluetooth RFCOMM/SPP (`VisorBluetoothServer`), LAN UDP telemetry broadcast (`UdpBroadcaster`), UDP heartbeat reception (`UdpListener`), and WebSocket bidirectional messaging (`VisorWebSocketServer`). `__init__.py` is a comment-only package marker with no exports.

## Interface
- `VisorBluetoothServer(name="VISOR_Core", channel=1)` — Native RFCOMM/SPP server with queued command execution and chunked newline-delimited JSON writes `[bluetooth_server.py:VisorBluetoothServer]`
  - `.start()` — Optionally launches `visor_bt_agent.py` and starts `_command_worker`, `_run_server`, and `_send_worker` daemon threads `[bluetooth_server.py:start]`
  - `.broadcast(payload)` — Enqueues a JSON-serializable dict for transmission; bypasses telemetry rate limit for priority types (`snapshot_list`, `snapshot_image`, `calibration_frame`, `trip_summary`, `trip_status`, `trip_logs_list`, `notification`, `pong`) or `alert == 1` `[bluetooth_server.py:broadcast]`
  - `.stop()` — Clears `running`/`client_connected` and closes client and server sockets `[bluetooth_server.py:stop]`
  - Attributes: `name`, `channel`, `server_sock`, `client_sock`, `client_addr`, `running`, `client_connected`, `command_callback`, `send_queue`, `command_queue`, `receiver_thread`, `sender_thread`, `cmd_worker_thread` `[bluetooth_server.py:__init__]`
- `UdpBroadcaster(ip='255.255.255.255', port=5005)` — Background 20 Hz UDP telemetry broadcaster with unicast preference and 1 Hz discovery fallback `[udp_broadcaster.py:UdpBroadcaster]`
  - `.set_target_ip(ip: str)` — Locks onto a HUD unicast IP (ignoring falsy values and `'0.0.0.0'`), updates `last_unicast_seen`, and adds the IP and its `/24` `.255` broadcast address to `broadcast_targets` `[udp_broadcaster.py:set_target_ip]`
  - `.send_data(data: dict)` — Replaces cached `latest_data` under `data_lock` `[udp_broadcaster.py:send_data]`
  - `.send_immediate(data: dict, count: int = 5)` — Immediately sends `data` to all `broadcast_targets` (plus `unicast_ip` if set) `count` times, bypassing `latest_data` and `_seq` `[udp_broadcaster.py:send_immediate]`
  - `.close()` — Stops the worker loop and closes the UDP socket `[udp_broadcaster.py:close]`
- `UdpListener(port=5006)` — Background UDP JSON heartbeat listener bound to `0.0.0.0:<port>` on initialization `[udp_listener.py:UdpListener]`
  - `.start()` — Sets `running = True` and starts the listener daemon thread `[udp_listener.py:start]`
  - `.get_last_heartbeat()` — Returns `(last_received_time, latest_data, last_addr)` `[udp_listener.py:get_last_heartbeat]`
  - `.stop()` — Sets `running = False` and closes the UDP socket `[udp_listener.py:stop]`
- `VisorWebSocketServer(host="0.0.0.0", port=8765)` — Async WebSocket server for bidirectional JSON messaging with the mobile app `[websocket_server.py:VisorWebSocketServer]`
  - `.handler(websocket)` — Async per-client receive loop dispatching parsed JSON to sync or async `command_callback` `[websocket_server.py:handler]`
  - `.broadcast(data: dict)` — Async JSON broadcast to all connected clients using `asyncio.gather(..., return_exceptions=True)` `[websocket_server.py:broadcast]`
  - `.start()` — Returns a `websockets.serve(...)` object configured with `reuse_address=True` (and `reuse_port=True` when `socket.SO_REUSEPORT` exists) `[websocket_server.py:start]`
  - `.stop()` — Closes and awaits `self.server` if assigned `[websocket_server.py:stop]`
  - Attributes: `host`, `port`, `clients`, `server`, `command_callback` `[websocket_server.py:__init__]`

## Invariants
- Single-client RFCOMM listener (`listen(1)`) binds `"00:00:00:00:00:00"` trying channels `[self.channel, 1, 2, 3]` on `errno == 98` and falls back to idle sleep if `socket.AF_BLUETOOTH` or `socket.BTPROTO_RFCOMM` is unavailable `[bluetooth_server.py:_run_server]`.
- `send_queue` and `command_queue` are bounded to `maxsize=30`; when full, the oldest item is dropped via `get_nowait()` before enqueueing `[bluetooth_server.py:__init__]`, `[bluetooth_server.py:_run_server]`, `[bluetooth_server.py:broadcast]`.
- Incoming Bluetooth commands are executed sequentially on a single daemon worker thread (`_command_worker`) and only enqueued when `command_callback` is set `[bluetooth_server.py:_command_worker]`, `[bluetooth_server.py:_run_server]`.
- RFCOMM framing uses newline-delimited UTF-8 JSON (`\n`), transmitting in `512`-byte chunks with a `0.003`s pause when `len(data) > 1024`; stalls exceeding `2.5`s append `b"\n"` and abort the current payload, and `3` consecutive timeouts disconnect the client and flush `send_queue` `[bluetooth_server.py:_run_server]`, `[bluetooth_server.py:_send_worker]`.
- Non-priority Bluetooth broadcasts are rate-limited to one packet per `0.22`s (~4.5 Hz); priority types and `alert == 1` bypass this limit `[bluetooth_server.py:broadcast]`.
- `UdpBroadcaster.__init__` stores `ip` in `self.broadcast_ip` but initializes `self.broadcast_targets` strictly to `{'255.255.255.255', '192.168.4.255'}` until `set_target_ip()` adds targets `[udp_broadcaster.py:__init__]`, `[udp_broadcaster.py:set_target_ip]`.
- `UdpBroadcaster._broadcast_loop` polls at `0.05`s (20 Hz): it unicasts while `(now - last_unicast_seen) < 8.0` and otherwise broadcasts at most every `1.0`s (1 Hz), injecting a monotonically increasing `seq` field into a shallow copy of `latest_data` `[udp_broadcaster.py:_broadcast_loop]`.
- `UdpListener` reads at most `1024` bytes per datagram, binds immediately in `__init__` (catching bind errors without raising), and silently ignores `json.JSONDecodeError` and `socket.timeout` `[udp_listener.py:__init__]`, `[udp_listener.py:_listen_loop]`.
- `VisorWebSocketServer.start()` returns the `websockets.serve(...)` object without assigning `self.server`, so `stop()` only closes a server if the caller assigns `self.server` `[websocket_server.py:start]`, `[websocket_server.py:stop]`.
- `VisorWebSocketServer.handler()` tracks active sockets in `self.clients` and removes each client in `finally`, while ignoring `websockets.exceptions.ConnectionClosedError` and non-JSON payloads `[websocket_server.py:handler]`.

## Side Effects
- Spawns external subprocess `python3 <parent>/visor_bt_agent.py` (stdout/stderr redirected to `DEVNULL`) if present `[bluetooth_server.py:start]`.
- Opens, binds, listens, accepts, sends, receives, and closes `AF_BLUETOOTH`/`BTPROTO_RFCOMM` stream sockets `[bluetooth_server.py:_run_server]`, `[bluetooth_server.py:_send_worker]`, `[bluetooth_server.py:stop]`.
- Spawns daemon threads (`_command_worker`, `_run_server`, `_send_worker`; `UdpBroadcaster.worker_thread`; `UdpListener.thread`) `[bluetooth_server.py:start]`, `[udp_broadcaster.py:__init__]`, `[udp_listener.py:start]`.
- Opens, binds, broadcasts/unicasts, receives, and closes `AF_INET`/`SOCK_DGRAM` UDP sockets (ports `5005` and `5006` by default) `[udp_broadcaster.py:__init__]`, `[udp_broadcaster.py:_broadcast_loop]`, `[udp_broadcaster.py:send_immediate]`, `[udp_broadcaster.py:close]`, `[udp_listener.py:__init__]`, `[udp_listener.py:_listen_loop]`, `[udp_listener.py:stop]`.
- Opens WebSocket server connections and sends JSON messages to connected clients `[websocket_server.py:start]`, `[websocket_server.py:broadcast]`.
- Invokes caller-supplied `command_callback` on received Bluetooth and WebSocket JSON messages `[bluetooth_server.py:_command_worker]`, `[websocket_server.py:handler]`.
- Writes diagnostic logs to stdout via `print()` `[bluetooth_server.py:start]`, `[bluetooth_server.py:_command_worker]`, `[bluetooth_server.py:_run_server]`, `[bluetooth_server.py:_send_worker]`, `[bluetooth_server.py:stop]`, `[udp_broadcaster.py:send_immediate]`, `[udp_listener.py:__init__]`, `[udp_listener.py:_listen_loop]`, `[websocket_server.py:handler]`.

## Verification
- Run: `pytest tests/`
