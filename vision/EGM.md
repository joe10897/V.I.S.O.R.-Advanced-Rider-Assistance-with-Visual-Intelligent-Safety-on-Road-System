# Vision

## Overview
Provides the V.I.S.O.R. computer vision and media subsystem: camera discovery and low-latency frame acquisition (`frame_reader.py`), YOLOv8 vehicle detection (`detector.py`), centroid tracking with bounding-box history (`tracker.py`), distance/looming/lane/tilt threat fusion (`fusion.py`), async snapshot and MP4 dashcam/sentry recording (`recorder.py`), drawing/geometry helpers (`utils.py`), and simulated sensor telemetry (`sensor_sim.py`). `__init__.py` is empty.

## Interface
- `Detection` (dataclass) — Fields `class_id: int`, `class_name: str`, `confidence: float`, `bbox: list[int]` (`[x1, y1, x2, y2]`) `[detector.py:Detection]`
- `Detector(model_name="yolov8n.pt", device=None, conf_threshold=0.25)` — Ultralytics YOLOv8 detector wrapper (`VEHICLE_CLASSES = [2, 3, 5, 7]`) `[detector.py:Detector]`, `[detector.py:VEHICLE_CLASSES]`
  - `.detect(frame, filter_vehicles=True) -> list[Detection]` — Runs inference at `imgsz=320` and optionally filters to `VEHICLE_CLASSES` `[detector.py:detect]`
- `detect_pi5_mipi_cameras() -> list[int]` — Probes Pi 5 MIPI-CSI camera indices via `rpicam-hello --list-cameras` `[frame_reader.py:detect_pi5_mipi_cameras]`
- `check_is_capture_device(dev_path) -> tuple[bool, str, str]` — Uses Linux V4L2 `VIDIOC_QUERYCAP` ioctl (with OpenCV read fallback) to reject metadata-only nodes `[frame_reader.py:check_is_capture_device]`
- `find_usb_cameras() -> list[str]` — Lists numerically sorted `/dev/video*` USB capture nodes deduplicated by `bus_info` `[frame_reader.py:find_usb_cameras]`
- `FrameReader(video_source, width=640, height=480, rotate=0, camera_type=None, role="auto")` — Non-blocking camera reader supporting USB V4L2/MJPG, Pi 5 MIPI-CSI (`Picamera2`, `rpicam-vid` UDP, V4L2 fallback), and video files/streams, with standby frame generation and automatic reconnection `[frame_reader.py:FrameReader]`
  - `.start()`, `.run()`, `.get_frame_properties()`, `.read(timeout=0.05)`, `.stop()` `[frame_reader.py:start]`, `[frame_reader.py:run]`, `[frame_reader.py:get_frame_properties]`, `[frame_reader.py:read]`, `[frame_reader.py:stop]`
- `KNOWN_WIDTHS`, `LOOMING_FRAME_COUNT` (`8`), `LOOMING_AREA_INCREASE_RATIO` (`1.3`), `REAR_THREAT_CONF_THRESHOLD` (`0.25`), `LANE_X_RATIO_MIN` (`0.25`), `LANE_X_RATIO_MAX` (`0.75`) `[fusion.py:KNOWN_WIDTHS]`, `[fusion.py:LOOMING_FRAME_COUNT]`, `[fusion.py:LOOMING_AREA_INCREASE_RATIO]`, `[fusion.py:REAR_THREAT_CONF_THRESHOLD]`, `[fusion.py:LANE_X_RATIO_MIN]`, `[fusion.py:LANE_X_RATIO_MAX]`
- `Fusion(frame_width, frame_height, config=None)` — Distance, looming, lane position, threat level, and tilt alert evaluator `[fusion.py:Fusion]`
  - `.estimate_distance(bbox, class_name)`, `.detect_looming(bbox_history)`, `.is_in_lane(det)`, `.get_side_position(det)`, `.classify_threat(det, class_name, bbox_history)`, `.is_tilt_alert(sensor_data)` `[fusion.py:estimate_distance]`, `[fusion.py:detect_looming]`, `[fusion.py:is_in_lane]`, `[fusion.py:get_side_position]`, `[fusion.py:classify_threat]`, `[fusion.py:is_tilt_alert]`
- `DashcamRecorder(fps=15.0, width=640, height=480, output_base="recordings")` — Dual-camera snapshot, continuous MP4 dashcam, and pre-event sentry recording manager `[recorder.py:DashcamRecorder]`
  - `.take_snapshot(frame_front=None, frame_rear=None)`, `.list_snapshots()`, `.get_snapshot_base64(filename, max_width=240)`, `.delete_snapshot(filename)`, `.toggle_recording(force_state=None)`, `.add_frame(frame)`, `.trigger_sentry_event(post_event_secs=10)` (alias `trigger_event`), `.cleanup()` `[recorder.py:take_snapshot]`, `[recorder.py:list_snapshots]`, `[recorder.py:get_snapshot_base64]`, `[recorder.py:delete_snapshot]`, `[recorder.py:toggle_recording]`, `[recorder.py:add_frame]`, `[recorder.py:trigger_sentry_event]`, `[recorder.py:trigger_event]`, `[recorder.py:cleanup]`
- `SensorSim()` — Simulated speed and lean-angle generator with `.step(dt=0.1)` returning `{'timestamp', 'speed_kmh', 'tilt_deg'}` `[sensor_sim.py:SensorSim]`, `[sensor_sim.py:step]`
- `CentroidTracker(max_disappeared=10, max_distance=60, history_length=10)` — Greedy Euclidean centroid tracker with bounded centroid and bbox histories `[tracker.py:CentroidTracker]`
  - `.register(centroid, rect)`, `.deregister(objectID)`, `.update(rects)` `[tracker.py:register]`, `[tracker.py:deregister]`, `[tracker.py:update]`
- `bbox_to_centroid(bbox)`, `bbox_area(bbox)`, `draw_label(img, text, pos, bg=(0,0,0), fg=(255,255,255))` `[utils.py:bbox_to_centroid]`, `[utils.py:bbox_area]`, `[utils.py:draw_label]`

## Invariants
- `Detector.detect()` hardcodes `imgsz=320`, truncates bbox coordinates to ints, and returns only COCO IDs `[2, 3, 5, 7]` when `filter_vehicles=True` `[detector.py:VEHICLE_CLASSES]`, `[detector.py:detect]`.
- `Detector.__init__` selects `'cuda'` when `torch.cuda.is_available()` else `'cpu'` if `device is None` `[detector.py:__init__]`.
- `FrameReader.q` has `maxsize=1` and drops the oldest unread frame before inserting the newest frame; while `is_dummy` is `True`, hardware reconnection retries occur only when `now - last_reconnect_attempt > 4.0`s `[frame_reader.py:__init__]`, `[frame_reader.py:run]`.
- `FrameReader._attempt_connection()` holds `self.init_lock` and enforces role isolation so `role == "rear"` does not fall back to `nodes[0]` when fewer than 2 USB cameras are present (unless `video_source` itself is an existing `/dev/video*` path) `[frame_reader.py:_attempt_connection]`.
- `FrameReader._open_usb_camera()` requests `MJPG`, `30` FPS, and `CAP_PROP_BUFFERSIZE = 1` via OpenCV, while its `v4l2-ctl` pre-configuration hardcodes `width=640,height=480,pixelformat=MJPG` `[frame_reader.py:_open_usb_camera]`.
- `check_is_capture_device()` requires `V4L2_CAP_VIDEO_CAPTURE` (`0x00000001`) without `V4L2_CAP_META_CAPTURE` (`0x00800000`), and `find_usb_cameras()` restricts candidates to `/sys/class/video4linux/<node>/device` realpaths containing `"usb"` deduplicated by `bus_info` `[frame_reader.py:check_is_capture_device]`, `[frame_reader.py:find_usb_cameras]`.
- `FrameReader._open_mipi_csi_camera()` streams `rpicam-vid` MJPEG over `udp://127.0.0.1:<8000 + int(source_idx)>` `[frame_reader.py:_open_mipi_csi_camera]`.
- `Fusion.estimate_distance()` returns `float('inf')` if `class_name` is absent from `KNOWN_WIDTHS` or `bbox[2] - bbox[0] <= 0` `[fusion.py:estimate_distance]`.
- `Fusion.detect_looming()` requires at least `8` history entries (`LOOMING_FRAME_COUNT`), `past_area > 0`, and `current_area > past_area * 1.3` `[fusion.py:detect_looming]`.
- `Fusion.classify_threat()` returns `(None, dist)` if `det.confidence < 0.25` or `dist >= self.warning_dist` (strict `<` checks for inner threat branches); outputs are `'DANGEROUSLY_CLOSE'`, `'IN_LANE_APPROACHING'`, `'SIDE_APPROACHING'`, or `None`. Out-of-lane objects trigger only if looming or `dist < 1.5` `[fusion.py:classify_threat]`.
- `Fusion.is_in_lane()` uses strict bounds `0.25 * w < cx < 0.75 * w`; `Fusion.is_tilt_alert()` compares `abs(tilt_deg) > self.tilt_alert_threshold` `[fusion.py:is_in_lane]`, `[fusion.py:is_tilt_alert]`. (`rear_threat_cy_threshold` is loaded in `__init__` and not referenced in `classify_threat` `[fusion.py:__init__]`.)
- `DashcamRecorder` strips directory components with `os.path.basename(filename)` in `get_snapshot_base64()` and `delete_snapshot()`, bounds `pre_event_buffer` to `int(fps * 5)` frames, uses `mp4v` for video writers, and guards recording/sentry state with `self.lock` `[recorder.py:__init__]`, `[recorder.py:get_snapshot_base64]`, `[recorder.py:delete_snapshot]`, `[recorder.py:toggle_recording]`, `[recorder.py:add_frame]`, `[recorder.py:trigger_sentry_event]`, `[recorder.py:cleanup]`.
- `DashcamRecorder.take_snapshot()` copies non-None frames and returns planned filenames before the background daemon thread writes them `[recorder.py:take_snapshot]`.
- `SensorSim.step()` clamps returned `speed_kmh >= 0.0` (while `self.speed` stays unclamped) and `tilt_deg` to `[-25, 25]` `[sensor_sim.py:step]`.
- `CentroidTracker` keeps `objects`, `disappeared`, `history`, and `bbox_history` key-synchronized, bounds history deques to `maxlen=history_length`, rejects matches with centroid distance `> max_distance`, deregisters when `disappeared[oid] > max_disappeared`, and monotonically increments `nextObjectID` `[tracker.py:register]`, `[tracker.py:deregister]`, `[tracker.py:update]`.
- `bbox_area()` returns a non-negative value via `max(0, ...)` and `bbox_to_centroid()` returns truncated integer `(cx, cy)` `[utils.py:bbox_area]`, `[utils.py:bbox_to_centroid]`.

## Side Effects
- `Detector` loads YOLO model weights from `model_name` via `ultralytics.YOLO`, runs CPU/CUDA inference, and prints initialization messages `[detector.py:__init__]`, `[detector.py:detect]`.
- `frame_reader.py` invokes external CLI commands `rpicam-hello`, `v4l2-ctl`, and `rpicam-vid` (`start_new_session=True`), sends signals `15`/`9` via `os.killpg` (or `proc.kill()`), opens `/dev/video*` with `os.open`/`fcntl.ioctl`, inspects `/sys/class/video4linux/*`, opens camera devices (`Picamera2`, OpenCV `VideoCapture` V4L2/FFMPEG/default) and localhost UDP streams, spawns a daemon capture thread, and prints logs `[frame_reader.py:detect_pi5_mipi_cameras]`, `[frame_reader.py:check_is_capture_device]`, `[frame_reader.py:find_usb_cameras]`, `[frame_reader.py:_open_usb_camera]`, `[frame_reader.py:_open_mipi_csi_camera]`, `[frame_reader.py:_attempt_connection]`, `[frame_reader.py:start]`, `[frame_reader.py:stop]`.
- `DashcamRecorder` creates `<output_base>/{snapshots,videos,events}` directories, writes/reads/lists/deletes JPEG snapshots and MP4 videos on disk, spawns daemon threads on `take_snapshot()`, and prints status/error messages `[recorder.py:__init__]`, `[recorder.py:take_snapshot]`, `[recorder.py:list_snapshots]`, `[recorder.py:get_snapshot_base64]`, `[recorder.py:delete_snapshot]`, `[recorder.py:toggle_recording]`, `[recorder.py:add_frame]`, `[recorder.py:trigger_sentry_event]`, `[recorder.py:cleanup]`.
- `SensorSim.step()` mutates `self.t`/`self.speed` and draws from Python's global `random` module `[sensor_sim.py:step]`.
- `draw_label()` mutates the passed `img` array in-place via OpenCV `[utils.py:draw_label]`.
- `fusion.py` and `tracker.py` have no external side effects (pure in-memory computation/state).

## Verification
- Run: `pytest tests/`
