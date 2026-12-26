# live_demo

## Overview
Isolated dual-camera live-demo HTTP/MJPEG telemetry server (`server.py`), web UI shell (`index.html`), and tabletop A4 calibration-mat generator (`calibration/`). Runs ONNX Runtime multi-model inference (`yolo26n_tw_titan`, `yolo26n_coco`, `yolo11n`, or `ensemble`) with a four-stage threat tracker.

## Interface
- `[server.py:run_server]` — Discovers active cameras (or falls back to sample videos), starts front/rear `CameraWorker` pipelines, and serves `ThreadedHTTPServer` on `0.0.0.0:<port>` (default `8080`, accepts numeric CLI port arg).
- `[server.py:discover_active_cameras]` — Probes camera indices `0..3` (`CAP_DSHOW` on Windows), skips frames with mean brightness `< 3.0` (infrared filters), assigns `active_indices[-1]`/`[-2]` to front/rear or falls back to `DEFAULT_REAR_VIDEO`/`DEFAULT_FRONT_VIDEO`.
- `[server.py:YOLOInferenceEngine]` — `TW_CLASS_NAMES`, `COCO_TO_VISOR`, `set_model`, `set_conf_thresh`, `infer(frame, is_sim=False)`; supports `[1,9,2268]` TW, `[1,300,6]` COCO end-to-end, `[1,84,2268]` YOLO11, and `ensemble` (TW + COCO) with `cv2.dnn.NMSBoxes(..., 0.45)`.
- `[server.py:SentinelEngine]` — `WIDTH_PRIORS`, `update(detections, frame_w, frame_h)`; nearest-neighbor tracking (`<120.0` px), EMA smoothing, TTC, pedestrian offload, Schmitt hysteresis (`SAFE`/`CAUTION`/`WARNING`/`CRITICAL`).
- `[server.py:CameraWorker]` — `start`, `set_source`, `request_release_and_wait`, `stop`, `set_model`, `set_conf_thresh`; decoupled daemon `_capture_loop` and `_process_loop`.
- `[server.py:ThreadedHTTPServer]` & `[server.py:TacticalServerHandler]`:
  - `GET /`, `/index.html` — Serves `live_demo/index.html`.
  - `GET /logo.png` — Serves `www/img/logo.png` (fallback `presentation/logo.png`).
  - `GET /calibration`, `/calibration/`, `/calibration/<file>` — Serves `calibration/index.html` or `os.path.basename(path)` from `CALIBRATION_DIR` (`pdf`, `png`, `jpg`, `html`, else `octet-stream`).
  - `GET /stream/front`, `/stream/rear` — MJPEG `multipart/x-mixed-replace; boundary=frame`.
  - `GET /api/telemetry` — Returns JSON telemetry (`active_model`, `conf_thresh`, `front`, `rear`, `kinematics`, `sectors`, `edge_lighting`, `radar_points`, `sim`, `sound`).
  - `POST /api/control` — JSON `action`: `set_model`, `set_conf`, `set_source` (auto-swaps if requested USB index is held by the opposite camera), `swap_cameras`, `trigger_sos`, `cancel_sos`, `set_tilt`, `set_speed`.
- `[server.py:global_state]` — Shared mutable dictionary (`model_choice`, `conf_thresh`, `sim_speed`, `sim_tilt`, `sos_triggered`, `sos_countdown`, `sos_start_time`, `sound_seq`, `sound_event`, `last_sound_time`).
- `[index.html]` (sampled lines 1-200 of 1952) — CSS styling, external Google Fonts / Font Awesome CDN links, ambient glow/edge-aura layers, and header layout. (JS past line 200 was not read.)
- Subdirectories:
  - `calibration`: [./calibration/EGM.md](./calibration/EGM.md) - Printable 1:1 A4 calibration mat generator.

## Invariants
- `[server.py:YOLOInferenceEngine]` — Although `onnxruntime` import is guarded (`ort = None`), `__init__` invokes `ort.SessionOptions()` unconditionally (raises `AttributeError` if missing). `set_conf_thresh` clamps to `[0.08, 0.60]`, and `infer` drops boxes `<12×10` px or `>88%` of frame width and height.
- `[server.py:SentinelEngine]` — `pedestrian` detections are always assigned `SAFE` and excluded from `sectors`, `edge_lighting`, and `max_vrel`/`min_ttc`; non-pedestrian tracks require `hits >= 2` to escalate to `WARNING`/`CRITICAL` and use Schmitt hysteresis (`hold` up to `6`, `CRITICAL` escalates immediately). Distances are clamped to `[0.6, 16.0]` m; TTC is capped at `9.9` s.
- `[server.py:TacticalServerHandler.do_POST]` — `set_tilt` triggers SOS when `|value| > 45` and cancels when `|value| < 30`. `set_model` and `set_conf` write raw values into `global_state` without the alias normalization or `[0.08, 0.60]` clamping performed in `YOLOInferenceEngine`. `json.loads`/casts lack error handling, and no `OPTIONS` CORS preflight handler is implemented.
- `[server.py:global_state]` — Mutated and read across HTTP handler threads without a lock (unlike `CameraWorker.lock`). Sound-event transitions to non-`none` values are suppressed within `2.5` s of `last_sound_time`, delaying escalation (e.g., `warning` -> `critical`/`sos`).
- `[server.py:TacticalServerHandler.do_GET]` — `/calibration/<file>` restricts lookups to `os.path.basename(path)` inside `CALIBRATION_DIR`; `ThreadedHTTPServer.handle_error` suppresses `BrokenPipeError`, `ConnectionResetError`, `ConnectionAbortedError`, and WinError `10053`/`10054`.

## Side Effects
- Opens physical camera devices (`cv2.VideoCapture`, `CAP_DSHOW` on Windows) or local sample videos (`DEFAULT_FRONT_VIDEO`, `DEFAULT_REAR_VIDEO`), using a class-level `_open_lock`.
- Loads ONNX models from `models/` (with fallback to `YOLOv26_DEMO/models/yolo26n_tw_titan.onnx`) via `onnxruntime` CPUExecutionProvider (4 intra-op threads).
- Spawns daemon capture/inference threads and multi-threaded HTTP server bound to `0.0.0.0:<port>`.
- Reads `live_demo/index.html`, `www/img/logo.png` (or `presentation/logo.png`), and files inside `live_demo/calibration/`.
- `[index.html:lines 8-11]` — Loads external CSS/fonts from `fonts.googleapis.com` and `cdnjs.cloudflare.com`.

## Verification
- Run: `pytest tests/`
