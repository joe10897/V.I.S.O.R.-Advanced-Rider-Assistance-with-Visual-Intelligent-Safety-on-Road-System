# V.I.S.O.R. (`motorcycle_assist`) Blueprint

## System Overview
V.I.S.O.R. (Visual Intelligent Safety on Road) is a distributed motorcycle rider-assistance system spanning four runtime nodes:
1. **Raspberry Pi 5 Core (`main_controller.py`, `vision/`, `YOLOv26_DEMO/`, `communication/`)**: Dual USB/CSI camera ingestion, asymmetric Ping-Pong YOLOv26n + lane detection + `SpatialFusion` threat pipeline, dashcam/sentry recording, CSV blackbox trip logging (`trip_logger.py`), and multi-protocol transport (UDP `:5005`/`:5006`, WebSocket `:8765`, Bluetooth RFCOMM Ch.1).
2. **Raspberry Pi Zero 2W HUD (`hud/hud_client.py`)**: Standalone 128x64 I2C OLED (`SH1106` default / `SSD1306`) helmet display receiving UDP telemetry on `:5005` and sending 2.0s heartbeats to `:5006`.
3. **Android Cordova Mobile App (`www/`)**: React UI bundled via esbuild (`www/build.mjs`) connecting over WebSocket `:8765` or Bluetooth RFCOMM, with offline speed-camera alerts (`GeoUtils.js`, `speed_cameras_data.js`), E-SOS SMS, and Cloudflare/Supabase client adapters.
4. **Cloudflare Serverless Backend & Dashboard (`dashboard/`)**: `visor-api` Worker (`dashboard/worker/src/index.ts`) fronting Cloudflare D1 (`visor-db`, 10 tables) and optional R2 (`VISOR_MEDIA`), with LINE Messaging API SOS push/webhook and static dashboard UI (`dashboard/index.html`).

Existing human-maintained bilingual showcase documentation remains untouched in `README.md`.

```mermaid
flowchart LR
    subgraph Pi5["Raspberry Pi 5 Core"]
        Cam["vision/FrameReader (USB/CSI)"] --> Ctrl["main_controller.py (20Hz Loop)"]
        Ctrl --> AI["YOLOv26_DEMO/VisorCore"]
        Ctrl --> Log["trip_logger.py (trips/ CSV)"]
        Ctrl --> Rec["vision/DashcamRecorder"]
        Ctrl --> UDPB["communication/UdpBroadcaster (:5005)"]
        UDPL["communication/UdpListener (:5006)"] --> Ctrl
        Ctrl <--> WS["communication/VisorWebSocketServer (:8765)"]
        Ctrl <--> BT["communication/VisorBluetoothServer (RFCOMM Ch.1)"]
    end

    subgraph PiZero["Raspberry Pi Zero 2W HUD"]
        Hud["hud/hud_client.py"] --> OLED["I2C OLED 128x64 (SH1106/SSD1306, 0x3C/0x3D)"]
    end

    subgraph Mobile["Android Cordova App (www/)"]
        App["www/js/app.jsx + www/lib/js/CloudflareClient.js"]
    end

    subgraph Cloud["Cloudflare Backend (dashboard/)"]
        Worker["visor-api Worker (dashboard/worker/src/index.ts)"] <--> D1[("D1 visor-db (10 tables)")]
        Worker -.-> R2[("R2 VISOR_MEDIA (optional)")]
        Worker <--> LINE["LINE Messaging API"]
    end

    UDPB -->|"UDP 20Hz Unicast / 1Hz Bcast :5005"| Hud
    Hud -->|"UDP Heartbeat 2.0s :5006"| UDPL
    WS <-->|"Wi-Fi JSON"| App
    BT <-->|"BT JSON (512B chunks)"| App
    App <-->|"HTTPS REST / Auth"| Worker
```

## Local Interface & Invariants
- **Core Controller (`main_controller.py`)**:
  - `MainController(video_source=None, demo_mode=False, exhibition_mode=False)` with `start()`, `main_loop()`, `vision_loop()`, `handle_command(data)`, `broadcast_to_clients(payload)`, `get_cpu_temp()`, `_generate_exhibition_telemetry(now)`; CLI flags `--demo`, `--exhibition`, `--source`, `--visual` `[main_controller.py:MainController]`.
  - `handle_command` actions: `ping`, `set_sentry`, `take_snapshot`/`snapshot`, `get_snapshots`, `get_snapshot_image`, `delete_snapshot`, `toggle_recording`, `set_hud_config`, `set_exhibition`, `app_sync`, `system_power` (`target`: `pi5`|`pizero`), `telemetry_sync`, `start_trip_log`, `stop_trip_log`, `get_trip_logs`, `get_calibration_frame`, `test_hud_pulse` `[main_controller.py:handle_command]`.
  - Ping-Pong scheduler executes at most 1 camera inference per tick (`ThreadPoolExecutor(max_workers=2)`), preempting rear 2:1 when `cached_rear_threat.level == 'danger'`, expiring caches after `0.8`s, and targeting 20 Hz (`sleep_t = max(0.005, 0.050 - elapsed)`) `[main_controller.py:vision_loop]`, `[main_controller.py:main_loop]`.
  - Disables `reader_rear` if both readers open the same `actual_source` outside demo mode; suppresses front FCW to `'caution'` when `active_speed < 3.0` and `speed_source == 'gps'`; exhibition cycle wraps modulo `32.0`s `[main_controller.py:__init__]`, `[main_controller.py:main_loop]`, `[main_controller.py:_generate_exhibition_telemetry]`.
  - Note (verified defects): `system_power target='pi5'` lacks an `os.name != 'nt'` guard; `handle_command` drops WebSocket broadcasts on `RuntimeError` when called outside an event loop; `payload['alert']` sets `1` only for `front`/`rear` danger while `hud_payload['alert']` sets `1` for any danger; `main_controller.py:169` defaults `flip_v=True` whereas `config.json:48` sets `false`; `config.json` `conf_threshold` and `thresholds` are not passed to `VisorCore`.
- **Configuration (`config.json`, `config_loader.py`)**:
  - `DEFAULT_CONFIG`, `load_config(path='config.json')`, `save_config(config, path='config.json')` `[config_loader.py:load_config]`. Shallow 1-level section merge over `DEFAULT_CONFIG`; note `DEFAULT_CONFIG` omits `hud_config`, `source_front`/`source_rear`, `imgsz`, `rect`, `lane_model` and defaults `model_path` to `'yolov8n.pt'` (vs `config.json` `'models/yolo26n_tw_titan.onnx'`).
- **Trip Blackbox Logger (`trip_logger.py`)**:
  - `TripLogger(output_dir='trips')` with `start_trip`, `log_step`, `stop_trip`, `get_status`, `list_trips`, `cleanup` writing 48-column CSVs, `*_meta.json`, and `*_thesis_report.md` `[trip_logger.py:TripLogger]`. Queue `maxsize=3000` drops rows silently on `queue.Full`; flags `hard_example_flag=1` on `conf < 0.35`, `|roll| > 10.0`, `alert_triggered == 1`, `W2`/`W3`/`W4`, or `Backlight`/`Dusk`/`Night`.
- **Bluetooth Auto-Pairing Agent (`visor_bt_agent.py`)**:
  - BlueZ `org.bluez.Agent1` at `/test/agent` registered as `NoInputNoOutput` default agent (`AuthorizeService`, `RequestPinCode` -> `'0000'`, `RequestPasskey` -> `UInt32(0)`, `RequestConfirmation`, `DisplayPasskey`, `RequestAuthorization`, `Cancel`); marks paired devices `Trusted=True` `[visor_bt_agent.py:Agent]`.
- **Launch, Deploy & Training Root Scripts**:
  - `run.sh`: Stops conflicting services if outside systemd, kills ports `8765`/`5005`/`5006` and `/dev/video0..3`, forces `640x480 MJPG 30fps` on `/dev/video0`/`/dev/video2`, runs `sdptool add SP` + background `visor_bt_agent.py`, then `exec python3 -u main_controller.py "$@"` (note: `exec` renders the `trap` at line 66 unreachable) `[run.sh:exec]`.
  - `deploy.ps1` (`-pi_host`, 14 files), `deploy_to_pi5.py` (`--code-only`, `--check`, 30 entries; note `mkdir -p` omits `scripts` and `models/lstr_180x320`), `deploy_to_pizero.py` (`--check`, pushes only `hud_client.py` to dual paths as `visor_hud`, uses `ssh -t`).
  - Legacy/probe scripts: `main.py` (standalone YOLOv8n prototype), `check_camera_ws.py` (`ws://pi5:8765`), `check_dual_{cameras,picamera2,subprocess,v4l2}.py` (legacy CSI IMX219/OV5647 checks), `train_5060.py` (trains `yolo26n_titan_v1`, copies `.pt` without ONNX export).
  - Config/manifest files: `visor.service` (`User=pi5`, `run.sh`, `KillMode=mixed`), `config.xml` (`com.visor.MKXXV` v`1.1.12`), `requirements.txt` (5 unpinned deps; omits `psutil`, `dbus`, `gi`, `picamera2`), `package.json` (`build`, `build:watch`, `cordova-android@^14.0.1`, `esbuild@^0.28.1`), `VISOR.desktop`, `VISOR_Demo.desktop`.

## Subdirectories & System Boundaries
- **communication**: [./communication/EGM.md](./communication/EGM.md) - Bluetooth RFCOMM/SPP server, 20Hz/1Hz UDP broadcaster, UDP heartbeat listener, and async WebSocket server.
- **vision**: [./vision/EGM.md](./vision/EGM.md) - USB/MIPI-CSI async `FrameReader`, legacy YOLOv8 `Detector`, `CentroidTracker`, `Fusion`, `DashcamRecorder`, `SensorSim`, and geometry helpers.
- **YOLOv26_DEMO**: [./YOLOv26_DEMO/EGM.md](./YOLOv26_DEMO/EGM.md) - Primary `VisorCore` perception facade, `TaiwanTrafficEngine` (YOLOv26n), lane engines (`CVLaneMagnetEngine`, `LSTR_Engine`, `UFLDv2Engine`), `SpatialFusion` TTC/hysteresis engine, HUD visualizer, demo CLI, and dataset/training scripts.
- **hud**: [./hud/EGM.md](./hud/EGM.md) - Standalone Pi Zero 2W 128x64 I2C OLED (`SH1106`/`SSD1306`) UDP HUD client with optical mirror/flip and 2.0s heartbeats.
- **dashboard**: [./dashboard/EGM.md](./dashboard/EGM.md) - Web management dashboard UI, Cloudflare D1 (10-table) / Supabase DDL schemas, and [./dashboard/worker/EGM.md](./dashboard/worker/EGM.md) (`visor-api` Worker).
- **www**: [./www/EGM.md](./www/EGM.md) - Apache Cordova mobile app web root, esbuild config, Jest config, React app source ([./www/js/EGM.md](./www/js/EGM.md)), and first-party utilities ([./www/lib/EGM.md](./www/lib/EGM.md)).
- **scripts**: [./scripts/EGM.md](./scripts/EGM.md) - Pi 5 / Pi Zero 2W deployment scripts, systemd units, AP/BT setup scripts, launchers, and hardware diagnostics.
- **tools**: [./tools/EGM.md](./tools/EGM.md) - Offline dataset builder (`build_visor_titan.py`), naturalistic-riding hard-example miner (`mine_hard_examples.py`), and localhost UDP heartbeat simulator (`hud_simulator.py`).
- **live_demo**: [./live_demo/EGM.md](./live_demo/EGM.md) - Standalone dual-camera HTTP/MJPEG ONNX demo server and A4 calibration mat generator ([./live_demo/calibration/EGM.md](./live_demo/calibration/EGM.md)).
- **showcase**: [./showcase/EGM.md](./showcase/EGM.md) - Interactive presentation card-tilt and autonomous simulation JS subsystem ([./showcase/js/EGM.md](./showcase/js/EGM.md)).
- **Pruned non-code / test / asset directories (no `EGM.md` generated)**: `tests/` (Pytest suite), `docs/`, `conductor/`, `lib/` (vendored JS/CSS), `presentation/` (slides/GIFs/videos), and gitignored datasets/models/media (`bdd100k/`, `bdd_mini/`, `datasets/`, `models/`, `recordings/`, `events/`, `trips/`, `sample_videos/`, `報告/`).

## Global Invariants
- **UDP Transport & Heartbeat Contract**: Pi 5 broadcasts/unicasts HUD packets on UDP `:5005` (20 Hz unicast when `< 8.0`s since heartbeat, else 1 Hz broadcast with monotonic `seq`); Pi Zero 2W reports heartbeats every `2.0`s on UDP `:5006` and enters `SIGNAL LOST` after `5.0`s / offline demo after `10.0`s.
- **Bluetooth RFCOMM Framing**: Single-client RFCOMM channel `1` uses newline-delimited UTF-8 JSON, `512`-byte chunked writes for payloads `> 1024` bytes, bounded queues (`maxsize=30`, drop-oldest), single sequential `_command_worker`, and `0.22`s rate limit for non-priority packets.
- **Hardware Defaults**: Default cameras are USB `/dev/video0` (front, 120°, `f=260`) and `/dev/video2` (rear, 173°, `f=185`) at `640x480` MJPG; default AI input is 4:3 rectangular `[288, 384]`; default OLED model is `SH1106` (`128x64`, I2C bus `1`, `0x3C`/`0x3D`, `mirror=True`, `flip_v=False`).
- **Cloudflare D1 Schema Contract**: Canonical table allowlist in `dashboard/worker/src/index.ts` covers 9 of 10 tables in `d1_schema.sql` (`users` is restricted to `/api/auth/*`); aggregate columns keep the `total_breaking` spelling.
- **Cross-System Divergence (Track in v2.0)**: Multiple conflicting systemd units (`visor.service` vs `visor-core.service`; 3 `visor-hud.service` definitions), split deploy scripts (`deploy.ps1`, `deploy_to_pi5.py`, `deploy_to_pizero.py`), unpinned/incomplete `requirements.txt`, and unversioned UDP/WS/BT JSON payloads.

## Global Side Effects
- **Edge Hardware & OS**: Accesses V4L2/MIPI-CSI cameras (`/dev/video*`), I2C bus `1` (`0x3C`/`0x3D`), BlueZ D-Bus/RFCOMM/SDP, NetworkManager (`VISOR_AP`), system clock (`sudo date -s`), and OS poweroff (`systemctl poweroff` / `sudo poweroff`).
- **Network Ports**: Binds TCP `8765` (WebSocket), UDP `5005`/`5006` (HUD telemetry/heartbeat), HTTP `8080` (`live_demo/server.py`), and MJPEG ports `8000`/`8001` (CSI streams / app references).
- **Local Disk**: Writes `config.json`, `trips/` CSV/JSON/MD logs, `recordings/{snapshots,videos,events}/`, `www/js/app.bundle.js`, dataset/model artifacts (`datasets/`, `models/`, `runs/`), and calibration PDFs/PNGs.
- **External Cloud APIs**: Cloudflare Worker + D1 (`visor-db`) + optional R2 (`VISOR_MEDIA`), LINE Messaging API, OpenRouter/Gemini AI endpoints, Open-Meteo weather API, Roboflow API, MOI NPA OpenData CSV (`corsproxy.io` fallback), and CartoDB map tiles.

## System Verification
- Run: `pytest tests/`
- Frontend Bundle: `npm run build`
