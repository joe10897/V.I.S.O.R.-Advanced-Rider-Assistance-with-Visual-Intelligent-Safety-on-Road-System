# V.I.S.O.R. v1.0 → v2.0.0-alpha.2 Technical Revision Report

- **Repository**: `https://github.com/joe10897/V.I.S.O.R.-Advanced-Rider-Assistance-with-Visual-Intelligent-Safety-on-Road-System`
- **Baseline Tag**: `v1.0-stable` (`master` / `62f6bf251`)
- **Current Release Tag**: `v2.0.0-alpha.2` (`feat/v2-upgrade` / `537eaf0d7`, pushed to `origin`)
- **Diff Scale**:
  - `v1.0-stable..v2.0.0-alpha.2`: `70 files changed, +14,296 / -646` (11 commits, including docs, Cloudflare backend, `live_demo`, and tests)
  - `v2.0.0-alpha.0..v2.0.0-alpha.2` (Sprint 1–2 debugging and deployment toolchain): `34 files changed, +4,249 / -654`

---

## 1. Root Cause → Fix Matrix

| # | Subsystem | v1.0 Defect / Root Cause | v2.0 Fix | Files |
|---|---|---|---|---|
| 1 | Shared Protocol | UDP `:5005`/`:5006` JSON lacked schema versioning, byte-size budget, and command acknowledgments (fire-and-forget) | Added stdlib-only `visor_protocol` (`PROTO_VERSION=2`) defining `TelemetryPacket`, `HudHeartbeatPacket`, `SystemCommandPacket`, and `CommandAckPacket`; `build_hud_payload()` applies 5-stage trimming under `512B` (`486B` measured compact JSON); decoder remains backward-compatible with v1 packets | `visor_protocol/{__init__,constants,schema,codec}.py` |
| 2 | Bluetooth RFCOMM | `consecutive_timeouts` was never reset after disconnect (a single subsequent stall dropped the link); telemetry could evict priority messages; `broadcast()` blocked up to `0.1s`; `visor_bt_agent.py` subprocess leaked | Split `priority_queue(30)` and `send_queue(30)` (priority-first drain, non-blocking `put_nowait`); added non-`dict` guard; reset `consecutive_timeouts` on every accept and timeout-disconnect; tracked and terminated `_bt_agent_proc` in `stop()`; exposed `tx_count`, `tx_errors`, `reconnect_count`, `last_rx_time`; added `"exhibition_status"` to priority types | `communication/bluetooth_server.py`, `visor_protocol/constants.py` |
| 3 | UDP Transport | `UdpListener` exited permanently on invalid UTF-8 without locking heartbeat state; `broadcast_targets` grew unbounded; commands lacked retry | Caught `UnicodeDecodeError`/`JSONDecodeError` and transient socket errors; protected heartbeat state with `self.lock`; routed `cmd_ack` via callback without overwriting heartbeats; bounded `broadcast_targets` to base broadcasts plus active unicast IP and its `/24`; added `send_command_with_ack()` (`cmd_id`, 3 retries, `150ms` interval) | `communication/udp_listener.py`, `communication/udp_broadcaster.py` |
| 4 | WebSocket | `self.server` was never assigned so `stop()` was a no-op; callback exceptions terminated the client socket; no keepalive ping timeout | Wrapped `websockets.serve` in `_WebSocketServeContext` preserving `async with` and populating `self.server`; isolated callback exceptions with `try/except`; enabled `ping_interval=15, ping_timeout=10` (with `TypeError` fallback) | `communication/websocket_server.py` |
| 5 | Main Controller | BT worker replies dropped silently when called outside an event loop (`RuntimeError`); boot/keepalive sent bloated UDP payloads; `system_power` lacked Windows guard; duplicate-camera guard ran before `start()` (dead code); `set_hud_config` temporarily zeroed speed/tilt | Used `run_coroutine_threadsafe` for cross-thread WS broadcasts; routed all command replies symmetrically to WS and BT; switched boot, keepalive, and pulse packets to `build_hud_payload()`; added `--hud-host` loopback flag; guarded `pi5` shutdown on `os.name != 'nt'`; checked normalized sources pre-start and real `str`/`int` `actual_source` post-start; preserved `_last_speed`/`_last_tilt`/`_last_speed_source` on `set_hud_config` | `main_controller.py` |
| 6 | HUD Client | Top-level `import luma` blocked Windows import/testing; `pi5_ip` raced across threads; cold boot skipped straight into offline demo; `HUD_ROTATE=""` crashed; dynamic model switch skipped contrast re-apply; `hb_sock` leaked; heartbeat omitted `type`/`oled_model` | Extracted `hud/display_backend.py` HAL (`LumaOledBackend` lazy import, `HeadlessOledBackend`, `VirtualOledBackend`); locked `pi5_ip` under `data_lock`; waited `10s` from `_boot_time` before entering offline demo; sanitized `HUD_ROTATE` and validated model names; reset `last_brightness=200` in `init_oled()`; closed `hb_sock` in `try/finally`; added `proto_ver=2`, `type="hud_heartbeat"`, `oled_model`; replied with `cmd_ack` for `cmd_id`; blocked OS shutdown on Windows/virtual mode | `hud/display_backend.py`, `hud/hud_client.py` |
| 7 | Mobile App | WS opened once without reconnect; BT watchdog `clear()` at `6s` wiped incoming `pong`; BT recovery marked Wi-Fi WS offline; `playWarningSound('silent')` emitted a `440Hz` tone | Implemented `connectWebSocket()` with exponential backoff (`1s→2s→4s→8s→10s` cap), `5s` ping, `JSON.parse` guard, and unmount cleanup; removed `bluetoothSerial.clear()` from the `6s` ping branch; serialized BT reconnects via `btConnectingRef`/`btReconnectTimerRef`; decoupled connection state (`wsConnectedRef \|\| btConnectedRef`); made `'silent'` unlock `AudioContext` without oscillators | `www/index.html` |
| 8 | Speed-Camera Math | `GeoUtils.calculateBearing` used `cos(φ1)·sin(φ2)` instead of `sin(φ1)·cos(φ2)` in the second term; `normalizeAngleDiff(0, 350)` returned `350` due to JS signed remainder | Fixed second term to `Math.sin(φ1) * Math.cos(φ2) * Math.cos(Δλ)`; fixed `normalizeAngleDiff` to `Math.abs(((((a - b) % 360) + 540) % 360) - 180)` | `www/lib/js/GeoUtils.js` |
| 9 | Cloud Client | `signUp` did not persist session; `limit(50)` window eviction emitted spurious `DELETE`; `unsubscribe()` did not cancel `INITIAL_SESSION` timer; `Authorization` header check was case-sensitive | Persisted `signUp` session and emitted `SIGNED_IN`; suppressed `DELETE` unless `rows.length < 50` and enforced `sub.event`; cancelled timer on `unsubscribe()`; matched `Authorization` case-insensitively | `www/lib/js/CloudflareClient.js` |
| 10 | Trip Logger | `_write_worker` raced `stop_trip()` closing CSV handles; `total_alerts` double-counted `event_danger_count`; `rcw_alerts` aliased `event_danger_count`; empty FPS fell back to hardcoded `22.4 FPS` / `44.6ms`; `list_trips()` skipped non-`trip_*.csv` files | Guarded flush/close under `self.lock`; tracked `fcw`, `bsd` (`left`/`right`), and `rcw` (`rear`) independently (`total_alerts = fcw + bsd + rcw`); returned `0.0` when no positive FPS samples exist; scanned all `*.csv` regular files in `list_trips()` | `trip_logger.py` |
| 11 | Cloudflare Worker | Invalid/expired JWT fell through as anonymous; `verifyJwt` skipped `alg`/`exp` checks; `select` omitted forced `user_id` scoping; `upsert` lacked composite `onConflict`; malformed JSON/URI returned `500` | Enforced `HS256`, finite numeric `exp`, and `try/catch` decode; returned `401` on invalid `Authorization`; checked all `user_id` filters (`403`) and injected `user_id` on `select`/`update`/`delete`; rejected unauthenticated writes to `line_contact_person`/`ai_report` (`401`); supported comma-separated composite `onConflict` (matching `day_ride`/`month_ride`); returned `400` on malformed JSON/URI; checked JWT on `handleSendSos` when provided and logged LINE push errors | `dashboard/worker/src/index.ts` |
| 12 | Deployment & Deps | 3 divergent deploy scripts dropped files; `deploy_pi5.sh` lacked `\` line continuations and used CRLF; 3 conflicting Pi Zero systemd units; 5-line unsplit `requirements.txt` | Split dependencies into `requirements/{base,pi5,pizero,dev-win}.txt` (Pi Zero restricted to `luma.oled` + `Pillow`); fixed `deploy_pi5.sh` continuations and LF endings; unified `deploy/systemd/{visor,visor-hud}.service` (LF); added `deploy/manifest.json` and `tools/visor_deploy.py` (in-memory `tar.gz` over SSH, SHA-256 digests, non-TTY ProxyJump relay, post-deploy health check) | `requirements/*`, `scripts/deploy_pi5.sh`, `deploy/*`, `tools/visor_deploy.py` |

---

## 2. Verification Evidence (Executed Outputs)

1. **Targeted Pytest Suite (10 files, `-W error::RuntimeWarning`)**:
   - Result: **`52 passed in 10.35s`** (0 warnings, 0 errors).
   - Coverage: `test_v2_connectivity.py` (18), `test_hud_v2.py` (12), `test_trip_logger_v2.py` (4), `test_visor_deploy.py` (4), `test_road_ready_integration.py` (4), `test_config_loading.py` (3), `test_setup_ap.py` (2), `test_udp.py` (2), `test_trip_logger.py` (2), `test_websocket.py` (1).
2. **Full `pytest tests/` Status**: **`57 passed, 6 failed`** (0 collection errors).
   - All 6 failures are pre-existing environment/legacy test issues: 5 async tests require `pytest-asyncio` (not installed in global Python); `test_main_controller.py` calls removed method `generate_dummy_data()`.
3. **Cross-Module Loopback Smoke Test**: `UdpBroadcaster` → `HudClient(headless=True)` → `UdpListener` verified telemetry/heartbeat `proto_ver=2`, `set_hud_config` ACK, and `shutdown` ACK with zero OS poweroff; compact JSON telemetry payload measured `486B` (`<512B`).
4. **JavaScript Runtime Checks**:
   - `GeoUtils.js`: `normalizeAngleDiff(0, 350) === 10`, `calculateBearing(25.0, 121.5 → 25.0, 121.6) = 89.9789°`.
   - `CloudflareClient.js`: verified `signUp` persistence, `unsubscribe()` timer cancellation, case-insensitive `Authorization`, `sub.event` filtering, and no spurious `DELETE` at `limit(50)`.
   - `www/index.html`: verified WS backoff delays `[1000, 2000, 4000, 8000, 10000, 10000]` ms, `btClearCalls: 0`, `connectedWhileWsActive: true`, and zero-oscillator `'silent'` audio unlock.
5. **Cloudflare Worker Live Deployment & E2E (`https://visor-api.842679135jjj.workers.dev`, `2026-12-26T17:09:55Z`)**:
   - Preserved all 4 bindings: `ALLOWED_ORIGIN`, `AUTH_SECRET`, `UPLOAD_SECRET`, `VISOR_DB` (D1, 10 tables).
   - **`5 / 5 PASS`**: `GET /health`→`200` (`d1_ok: true`), invalid JWT→`401`, unauthenticated write to `line_contact_person`→`401`, read of `nr_collection_todos`→`200`, malformed webhook JSON→`400`.
   - *Note: An initial base64-encoded upload introduced a single-character corruption (`t.metiod`), caught immediately by live E2E and replaced by a direct function-serialized redeploy that passed 5/5.*
6. **Android APK Build**: `npx cordova build android` → `BUILD SUCCESSFUL in 31s`, output `VISOR_v2.0.1_Connectivity_debug.apk` (`8,439,288` bytes).
7. **Deployment Dry-Run**: `python tools/visor_deploy.py --target all --code-only --dry-run` → Exit `0` (Pi 5: `34` files / `76,990B`; Pi Zero 2W: `9` files / `15,336B`).

---

## 3. Incomplete Work & Known Limitations (Follow-Up Required)

1. **Physical Pi 5 & Pi Zero 2W Deployment / Road Test Pending**: The development host was not connected to `VISOR_System` (`192.168.4.1:22` timed out). Verification to date covers unit tests, loopback smoke tests, and `--dry-run` archives only. A live deploy (`python tools/visor_deploy.py --target all --code-only --install-service`) and >10-minute on-vehicle endurance test are still required.
2. **Legacy Test Suite Cleanup**: `requirements/dev-win.txt` declares `pytest-asyncio>=0.23`, but the global Python environment does not yet have it installed, and `tests/test_main_controller.py` still references the removed `generate_dummy_data()` method.
3. **Backward-Compatible Worker Write Exception**: Unauthenticated writes remain permitted on `ride_history`, `day_ride`, `month_ride`, and `nr_*` tables to preserve compatibility with the current unauthenticated dashboard and legacy importers; tighten once all clients authenticate.
4. **Known Unresolved v1.0 Defects Logged in `docs/2026-12-27_DRIFT_REPORT.md`**:
   - `YOLOv26_DEMO/spatial_fusion.py`: Schmitt-trigger hysteresis runs only inside the `IN_LANE` branch; `UNKNOWN` (all rear-camera frames) switches threat levels on a single frame.
   - `www/js/app.jsx`: `cameraAlert` TDZ ordering risk and `total_breaking`/`braking` key mismatch (the packaged APK currently runs inline scripts in `www/index.html`).
   - `scripts/diag_dual_csi.py` lacks an `if __name__ == "__main__":` guard; `train_5060.py` omits ONNX export; three `YOLOv26_DEMO/` scripts contain hardcoded Roboflow API keys.
   - `dashboard/d1_schema.sql` and `dashboard/worker/src/index.ts` retain the legacy `total_breaking` column spelling for existing-data compatibility.
