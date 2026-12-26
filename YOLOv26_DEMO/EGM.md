# YOLOv26_DEMO

## Overview
Computer-vision perception, lane detection, spatial threat-fusion, HUD rendering, offline demo, dataset/training, and presentation-maintenance scripts for the V.I.S.O.R. motorcycle rider-assistance pipeline (`YOLOv26_DEMO/`). At runtime, `VisorCore` pairs `TaiwanTrafficEngine` (YOLOv26n ONNX Runtime or PyTorch Ultralytics) with an optional front-camera lane engine (`CVLaneMagnetEngine`, `UFLDv2Engine`, or `LSTR_Engine`) and dual `SpatialFusion` instances to produce four-direction threat alerts. Offline utilities cover Roboflow inference (`engine_roboflow.py`), video replay (`main_demo.py`, `visualizer_hud.py`), dataset preparation/merging/training/extreme-condition evaluation (`prepare_data.py`, `merge_datasets.py`, `train_yolo26n_tw.py`, `eval_extreme.py`), and HTML slide text tooling (`extract_slide_texts.py`, `find_chinese.py`, `translate_exact.py`).

## Interface
- **Pipeline facade (`visor_core.py`)**
  - `VisorCore(model_path=None, imgsz=(288, 384), rect=True, focal_length_front=260, focal_length_rear=185, fov_front=120, fov_rear=173)` `[visor_core.py:VisorCore.__init__]`
  - `VisorCore.fusion` (property returning `self.fusion_rear`) `[visor_core.py:VisorCore.fusion]`
  - `VisorCore.enable_lane(lane_model="cv_magnet", skip_frames=0)` — selects `"cv_magnet"`, `"ufld"`, or LSTR `"onnx"` fallback `[visor_core.py:VisorCore.enable_lane]`
  - `VisorCore.process_front(frame) -> (results, lanes)` `[visor_core.py:VisorCore.process_front]`
  - `VisorCore.process_rear(frame) -> (results, {})` `[visor_core.py:VisorCore.process_rear]`
  - `VisorCore.detections_to_threats(fusion_results, camera="rear") -> dict | None` — returns highest-priority `{direction, level, message, dist, class_name, ttc}` `[visor_core.py:VisorCore.detections_to_threats]`
  - `VisorCore.build_logs(all_detections, threat_data) -> list[dict]` `[visor_core.py:VisorCore.build_logs]`
- **Object detection engines (`engine_yolo26.py`, `engine_roboflow.py`)**
  - `TaiwanTrafficEngine.TITAN_CLASSES = {0: "pedestrian", 1: "scooter", 2: "car", 3: "bicycle", 4: "truck"}` `[engine_yolo26.py:TaiwanTrafficEngine.TITAN_CLASSES]`
  - `TaiwanTrafficEngine(model_path=None, device="cpu", imgsz=(288, 384), rect=True)` `[engine_yolo26.py:TaiwanTrafficEngine.__init__]`
  - `TaiwanTrafficEngine.infer(frame, conf=0.15) -> list[{"bbox": [x1,y1,x2,y2], "class": str, "conf": float}]` `[engine_yolo26.py:TaiwanTrafficEngine.infer]`
  - `safe_delattr(self, name)` — installed on `torch.nn.Module.__delattr__` at module import `[engine_yolo26.py:safe_delattr]`
  - `RoboflowTaiwanEngine(api_key=<default>)` and `RoboflowTaiwanEngine.infer(frame_path) -> list[dict]` — queries `taiwan-traffic-dataset-v2.0/3` and `blind-spot-detection-tjabj/3` `[engine_roboflow.py:RoboflowTaiwanEngine]`
- **Lane detection engines (`engine_cv_lane.py`, `engine_lstr.py`, `engine_ufld.py`)**
  - `CVLaneMagnetEngine(skip_frames=0)` and `.infer(frame) -> {"left": [[x, y], ...], "right": [[x, y], ...]}` `[engine_cv_lane.py:CVLaneMagnetEngine]`
  - `LSTR_Engine.VARIANTS` (`"onnx"`, `"tusimple"`, `"culane"`), `LSTR_Engine(variant="onnx", weight_path=None, skip_frames=0)`, `.preprocess(frame)`, `.infer(frame) -> {"left": [[x, y], ...], "right": [[x, y], ...]}` `[engine_lstr.py:LSTR_Engine]`
  - Inline LSTR neural modules/config exported from `engine_lstr.py`: `system_configs`, `PositionEmbeddingSine`, `PositionEmbeddingLearned`, `build_position_encoding`, `build_transformer`, `BasicBlock`, `MLP`, `FrozenBatchNorm2d`, `LSTRNet` `[engine_lstr.py:LSTRNet]`
  - `UFLDv2Engine(model_path=None, use_cuda=False, skip_frames=0)`, `.preprocess(frame)`, `.infer(frame) -> {"left": [[x, y], ...], "right": [[x, y], ...]}` `[engine_ufld.py:UFLDv2Engine]`
- **Spatial fusion & HUD (`spatial_fusion.py`, `visualizer_hud.py`)**
  - Module constants `TTC_CRITICAL = 1.2`, `TTC_WARNING = 2.0`, `TTC_CAUTION = 3.0`, `CLASS_WIDTHS` (`car: 1.8`, `scooter: 0.7`, `motorcycle: 0.7`, `truck: 2.5`, `bus: 2.5`, `bicycle: 0.6`) `[spatial_fusion.py:TTC_CRITICAL]`
  - `SpatialFusion(config=None, focal_length=260, camera="rear", fov=173)`, `.get_bottom_center(bbox)`, `.process(detections, lanes, frame_size) -> list[dict]` returning `{class, confidence, bbox, distance, lane_status, lane_offset, ttc, rel_speed, threat_level, is_threat}` `[spatial_fusion.py:SpatialFusion]`
  - `VisualizerHUD()` and `.draw(frame, fusion_results, lanes) -> frame` `[visualizer_hud.py:VisualizerHUD.draw]`
- **Demo CLI (`main_demo.py`)**
  - `resolve_video_path(video_arg)` `[main_demo.py:resolve_video_path]`
  - `main()` CLI flags: `--video`, `--roboflow`, `--no-display`, `--max-frames`, `--skip`, `--lane-fp16`, `--lane-model {cv_magnet,ufld,lstr}`, `--device`, `--imgsz`, `--scale`, `--no-lane`, `--output`/`-o`, `--yolo-model`/`--weights` `[main_demo.py:main]`
- **Training, dataset & evaluation scripts (`prepare_data.py`, `merge_datasets.py`, `train_yolo26n_tw.py`, `eval_extreme.py`)**
  - `ROBOFLOW_API_KEY`, `download_datasets()` `[prepare_data.py:download_datasets]`
  - `UNIFIED_NAMES`, `SRC_MAP`, `SPLITS`, `rewrite_labels(src_labels_dir, dst_labels_dir, cls_map)`, `main()` `[merge_datasets.py:rewrite_labels]`
  - Script entry point (`__main__`): trains `models/yolo26n.pt` on `datasets/visor_unified.yaml`, deploys `best.pt` to `models/yolo26n_tw.pt`, calls `eval_extreme` `[train_yolo26n_tw.py:__main__]`
  - `eval_extreme(model_path, source_dir, output_dir="runs/visor_extreme") -> (det_counts, images_with_dets)` and CLI positional args `sys.argv[1]` (model path), `sys.argv[2]` (source dir) `[eval_extreme.py:eval_extreme]`
- **Presentation HTML utilities (`extract_slide_texts.py`, `find_chinese.py`, `translate_exact.py`)**
  - `extract_texts()` — extracts HTML text tags from slides 2–15 of `presentation.html` `[extract_slide_texts.py:extract_texts]`
  - `find_chinese()` — reports up to 31 lines matching `[\u4e00-\u9fff]` outside speaker-notes markers `[find_chinese.py:find_chinese]`
  - `translate_exact_html()` — replaces exact Chinese HTML blocks across slides 2, 3, 5, 6, 8–13 in `presentation.html` `[translate_exact.py:translate_exact_html]`

## Invariants
- Side blind-spot threats (`direction` in `("left", "right")`) emitted by `VisorCore.detections_to_threats` are always capped at `"caution"` (never `"danger"` or `"warning"`); rear camera maps `cx < 0.32 * fw` to `"left"`, `cx > 0.68 * fw` to `"right"`, and center to `"rear"`, while non-rear cameras always map to `"front"`; priority selects `"danger"` > `"warning"` > `"caution"` across `["front", "rear", "left", "right"]` `[visor_core.py:VisorCore.detections_to_threats]`.
- `VisorCore.detections_to_threats` reads `self._last_fw` (defaulting to `640` if `process_front`/`process_rear` has not yet been called) `[visor_core.py:VisorCore.detections_to_threats]`.
- `VisorCore.enable_lane` passes `skip_frames=skip_frames or 2` for `"ufld"`, and its exception fallback calls `LSTR_Engine(variant="onnx", skip_frames=skip_frames)` without guarding against `LSTR_Engine is None` (caught by inner `except Exception`) `[visor_core.py:VisorCore.enable_lane]`.
- `TaiwanTrafficEngine._infer_onnx` expects static/dynamic 4D NCHW float32 RGB input normalized to `[0, 1]`, raw transposed output layout `[N, 4+C]` (`preds[:, :4]` center-format `cx,cy,bw,bh` in input pixel space, `preds[:, 4:]` class scores with no objectness column), and NMS IoU threshold `0.45`; ONNX and PyTorch inference both swallow all exceptions and return `[]` `[engine_yolo26.py:TaiwanTrafficEngine._infer_onnx]`, `[engine_yolo26.py:TaiwanTrafficEngine._infer_pytorch]`.
- `TaiwanTrafficEngine` globally overrides `torch.nn.Module.__delattr__` with `safe_delattr` to ignore `AttributeError` `[engine_yolo26.py:safe_delattr]`.
- `CVLaneMagnetEngine` sets `self.num_points = 26` (overwriting line 18's `25`) and indexes hardcoded rows `self.y_eval = np.linspace(330, 625, 26).astype(int)` directly into `gray[y, :]` (requires input frame height `> 625`); ignores `y < 355` during peak search, requires `>= 4` points per side with `slope_r > 0.18` / `slope_l < -0.18`, updates `learned_corridor_bot` only when `420 < measured_w < 980`, and slew-rate clamps smoothing steps to `[-6.0, 6.0]` px/frame with `alpha = 0.18` `[engine_cv_lane.py:CVLaneMagnetEngine.infer]`.
- `LSTR_Engine` and `UFLDv2Engine` preprocess BGR OpenCV frames directly with ImageNet mean/std without BGR-to-RGB conversion, output 25 points over `y_grid_norm`/`y_eval_norm = np.linspace(0.48, 0.96, 25)`, and apply parallel-projection corridor fallback with point-space EMA slew-rate clamps (`alpha=0.25`, `±12.0` px for LSTR; `alpha=0.30`, `±14.0` px for UFLD) `[engine_lstr.py:LSTR_Engine._lanes_to_points]`, `[engine_ufld.py:UFLDv2Engine.infer]`.
- `LSTR_Engine._lanes_to_points` accepts only queries with `label == 1`, `score >= 0.45`, and `upper = c[1] >= 0.60`; in `_eval_curve`, when `ys_norm - p[1] == 0`, `1e-4 * np.sign(0)` evaluates to `0.0` (division-by-zero edge case) `[engine_lstr.py:LSTR_Engine._eval_curve]`, `[engine_lstr.py:LSTR_Engine._lanes_to_points]`.
- `UFLDv2Engine.infer` only assigns `exist_logits` in the `self.is_v2` branch (`len(outputs) >= 4`); non-v2 models leave `exist_logits` unbound (`UnboundLocalError`) `[engine_ufld.py:UFLDv2Engine.infer]`.
- `UFLDv2Engine._fit_lane` requires `>= 5` points in `[0.48*h, 0.98*h]` and rejects quadratic fits extending beyond `[-50, w + 50]` `[engine_ufld.py:UFLDv2Engine._fit_lane]`.
- `SpatialFusion.process` discards `class == "pedestrian"`, ignores unused `__init__` arg `config`, expects `det['conf']` to be present, matches tracks within Euclidean distance `< threshold_px + 1` (`91` px default), clamps raw speed to `[-15.0, 25.0]` m/s when `dt > 0.015`, requires `smooth_spd > 0.6` m/s and `_track_age >= 3` before setting `closing = True`, assigns `ttc = 9.9` otherwise, enforces edge margins (`0.02` rear, `0.08` front), marks `LEFT_LANE`/`RIGHT_LANE` always `"safe"`, requires `up_cnt >= 2` to escalate and `hold_count >= 4` (5 non-matching frames) to downgrade, and prunes stale track dicts except `_track_age` `[spatial_fusion.py:SpatialFusion.process]`, `[spatial_fusion.py:SpatialFusion._estimate_speed]`, `[spatial_fusion.py:SpatialFusion._match_prev]`.
- `SpatialFusion.process` computes monocular distance as `max(0.5, (CLASS_WIDTHS.get(cls, 1.8) * focal_length) / max(1, x2 - x1) - dist_offset)` (`dist_offset = 0.4` rear, `0.8` front) smoothed with `0.35 * raw + 0.65 * prev` `[spatial_fusion.py:SpatialFusion.process]`.
- `VisualizerHUD.draw` skips boxes narrower than `30` px, draws lane carpet only when both `'left'` and `'right'` contain `> 2` points, draws `_draw_detailed_panel` only when `threat_level in ("critical", "warning") and ttc < 3.0`, and `_draw_compact_tag` when `lane_status == "IN_LANE" and dist < 35.0` `[visualizer_hud.py:VisualizerHUD.draw]`.
- `RoboflowTaiwanEngine.infer` concatenates results from both models without bbox deduplication/NMS; `RoboflowTaiwanEngine.__init__`, `main_demo.py`, and `prepare_data.py` embed a hardcoded default Roboflow API key `[engine_roboflow.py:RoboflowTaiwanEngine.infer]`, `[engine_roboflow.py:RoboflowTaiwanEngine.__init__]`, `[main_demo.py:main]`, `[prepare_data.py:ROBOFLOW_API_KEY]`.
- `main_demo.py` always runs `CVLaneMagnetEngine(skip_frames=0)` regardless of `--skip`, uses `SpatialFusion(camera="front", focal_length=260)`, and enables `cv2.imshow` only when `not args.no_display and os.name == "nt"` `[main_demo.py:main]`.
- `merge_datasets.py` maps both `helmet` (`0`) and `pedestrian` (`1`) in `Blind-Spot-Detection-3` to unified class `0` (`pedestrian`), reclassifies mapped `scooter` (`1`) boxes with normalized area `w * h > 0.15` to `car` (`2`), and copies only images that have a matching `.txt` label file `[merge_datasets.py:SRC_MAP]`, `[merge_datasets.py:rewrite_labels]`, `[merge_datasets.py:main]`.
- `eval_extreme.py` derives condition names from `fn.split("_")[0]` and divides `images_with_dets / total_img` without guarding against `total_img == 0` `[eval_extreme.py:eval_extreme]`.
- `extract_slide_texts.py`, `find_chinese.py`, and `translate_exact.py` hardcode `C:\Users\USER\Desktop\motorcycle_assist\YOLOv26_DEMO\presentation.html` `[extract_slide_texts.py:extract_texts]`, `[find_chinese.py:find_chinese]`, `[translate_exact.py:translate_exact_html]`.

## Side Effects
- `visor_core.py` prepends its directory to `sys.path` on import `[visor_core.py:sys.path.insert]`; `VisorCore.enable_lane` prints status messages to stdout `[visor_core.py:VisorCore.enable_lane]`.
- `engine_yolo26.py` monkey-patches `torch.nn.Module.__delattr__` globally on import, calls `torch.set_num_threads(4)` in PyTorch mode, loads model weights from disk, and prints initialization messages `[engine_yolo26.py:safe_delattr]`, `[engine_yolo26.py:TaiwanTrafficEngine.__init__]`.
- `engine_lstr.py` reads `.onnx`/`.pkl` weights from disk, mutates the module-global `system_configs` singleton in PyTorch mode, updates internal temporal/cache state, and prints status/warning logs `[engine_lstr.py:LSTR_Engine.__init__]`, `[engine_lstr.py:system_configs]`.
- `engine_ufld.py` and `engine_cv_lane.py` update internal temporal/cache state and print initialization messages; `engine_ufld.py` reads ONNX model weights from disk `[engine_ufld.py:UFLDv2Engine.__init__]`, `[engine_cv_lane.py:CVLaneMagnetEngine.__init__]`.
- `engine_roboflow.py` issues two sequential outbound HTTPS calls per `infer()` invocation to `https://serverless.roboflow.com` `[engine_roboflow.py:RoboflowTaiwanEngine.infer]`.
- `spatial_fusion.py` reads wall-clock `time.time()` and mutates tracking dicts plus dynamic `_spd_{track_id}` instance attributes `[spatial_fusion.py:SpatialFusion._estimate_speed]`, `[spatial_fusion.py:SpatialFusion.process]`.
- `visualizer_hud.py` mutates the input `frame` NumPy array in-place via OpenCV drawing primitives `[visualizer_hud.py:VisualizerHUD.draw]`.
- `main_demo.py` reads input video and model files, creates output directories (`os.makedirs`), writes output MP4 video (`mp4v`), writes (and leaves) `<out_dir>/temp_frame.jpg` in `--roboflow` mode, calls Roboflow HTTPS endpoints when `--roboflow` is set, opens a GUI window via `cv2.imshow` on Windows unless `--no-display`, prints progress/summary stats, and calls `sys.exit(1)` if the video is missing `[main_demo.py:main]`.
- `prepare_data.py` downloads datasets over the network via Roboflow SDK, creates `YOLOv26_DEMO/datasets` relative to CWD, and calls `os.chdir("YOLOv26_DEMO/datasets")` `[prepare_data.py:download_datasets]`.
- `merge_datasets.py` deletes `datasets/visor_unified` recursively (`shutil.rmtree`), copies images, writes rewritten `.txt` label files, and writes `datasets/visor_unified.yaml` `[merge_datasets.py:main]`.
- `train_yolo26n_tw.py` runs GPU training writing to `runs/visor_train/yolo26n_tw_v2` (`exist_ok=True`), overwrites `models/yolo26n_tw.pt` via `shutil.copy2`, and invokes `eval_extreme` reading `..\img2blur\extreme_images` `[train_yolo26n_tw.py:__main__]`.
- `eval_extreme.py` creates `output_dir` (default `runs/visor_extreme`), reads images from `source_dir` and model weights, and prints a stats table to stdout `[eval_extreme.py:eval_extreme]`.
- `extract_slide_texts.py` and `find_chinese.py` read `presentation.html` and print to stdout `[extract_slide_texts.py:extract_texts]`, `[find_chinese.py:find_chinese]`.
- `translate_exact.py` reads and overwrites `presentation.html` in-place (UTF-8) and prints replacement diagnostics `[translate_exact.py:translate_exact_html]`.

## Verification
- Run: `pytest tests/`
