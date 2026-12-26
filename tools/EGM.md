# tools

## Overview
Offline dataset assembly, naturalistic-riding hard-example mining/analytics, and local UDP HUD heartbeat simulation utilities. (Test scripts `test_clients.py` and `test_dual_cam_labels.py` are explicitly excluded from this contract.)

## Interface
- `[build_visor_titan.py]` — CLI dataset builder merging BDD100K and Taiwan traffic datasets into 5-class YOLO format (`UNIFIED_CLASSES`: `0:pedestrian`, `1:scooter`, `2:car`, `3:bicycle`, `4:truck`):
  - Functions: `parse_label_file`, `scan_bdd_dataset`, `scan_tw_datasets`, `assemble_dataset`, `main`.
  - Constants: `UNIFIED_CLASSES`, `BDD_MAP`, `TW_DATASETS` (`Taiwan-Traffic-Dataset-v2.0-3`, `Blind-Spot-Detection-3`, `Blind-Spot-Detection.v7i.yolo26`).
  - CLI flags: `--bdd-dir` (`bdd100k/bdd100k_yolo`), `--tw-dir` (`YOLOv26_DEMO`), `--out-dir` (`datasets/visor_titan`), `--max-large` (`4500`), `--max-dense` (`3500`), `--max-neg` (`1000`), `--dry-run`.
- `[mine_hard_examples.py]` — Naturalistic-riding Stage A (1 FPS sampling), Stage B (hard/rare/random mining), lean-angle bucketing, and ride-level dataset split pipeline:
  - Functions: `load_ride_csv`, `sample_regular_1fps`, `classify_candidate`, `compute_lean_angle_buckets`, `split_rides_by_session`, `select_mining_quota`, `run_pipeline`, `main` (plus `_safe_float`, `_safe_int`, `_percentile`).
  - CLI flags: `--trips-dir` (`trips`), `--input` (optional single CSV), `--output` (`mining_manifest.json`), `--fps` (`1.0`), `--target-count` (`500`), `--split-rides`, `--holdout-route`, `--seed` (`42`).
- `[hud_simulator.py:simulate_hud_heartbeat]` — Sends JSON UDP heartbeat datagrams (`device: "PiZero_HUD"`, `status: "active"`, `timestamp`, `battery: 80..100`) to `127.0.0.1:5006` every `1.0` s until `KeyboardInterrupt`.

## Invariants
- `[build_visor_titan.py:scan_bdd_dataset]` — Uses `random.seed(42)` before shuffling; classifies `large_vehicle` when mapped `car`/`truck` (`2`/`4`) has `w*h >= 0.12`, `dense_traffic` when `valid_traffic_count >= 3`, and `negative` when `valid_traffic_count == 0`; `val` quotas are `int(max_* * 0.2)`; matches only `.jpg` images (whereas `scan_tw_datasets` checks `.jpg`, `.png`, `.jpeg`).
- `[build_visor_titan.py:TW_DATASETS]` — Maps `helmet` (ID `0`) to `pedestrian` (ID `0`) in both Blind-Spot datasets; retains close-range scooter labels without relabeling.
- `[build_visor_titan.py:assemble_dataset]` — Uses a backslash inside an f-string expression (`replace('\\', '/')`), requiring Python 3.12+; computes unused `rel_train`/`rel_val` variables and writes `visor_titan.yaml` to `os.path.dirname(output_dir)` with an absolute `path`.
- `[mine_hard_examples.py:load_ride_csv]` — Falls back across legacy/new column names (`roll`/`tilt_deg`, `yaw`/`heading`, `detected_class`/`threat_class`, `inference_latency_ms` -> `1000/fps`) and optional `{ride_id}_meta.json`.
- `[mine_hard_examples.py:sample_regular_1fps]` — Deduplicates rows into integer buckets `int(math.floor(elapsed_sec / (1.0 / max(0.1, sample_fps))))`.
- `[mine_hard_examples.py:classify_candidate]` — Reasons: `flagged` (`hard_example_flag == 1`), `low_confidence` (`0 < conf < 0.35`), `high_lean_angle` (`|roll| > 10.0`), `alert_triggered` (`alert_triggered == 1` or `alert_level in ("danger", "warning", "critical")`), `rain_{W2|W3|W4}`, `illum_{night|dusk|backlight}`. Category precedence favors `rare` unless `0 < conf < 0.35` or `alert_triggered == 1` (in which case `hard`).
- `[mine_hard_examples.py:split_rides_by_session]` — Splits strictly by whole `ride_id` (60/20/20 rounded; `holdout_route` pinned to `test`); when `--split-rides` is enabled, `run_pipeline` mines candidates exclusively from `split_group == "train"`.
- `[mine_hard_examples.py:select_mining_quota]` — Targets 50% `hard`, 30% `random`, 20% `rare` (remainder); backfills shortfalls in order `hard -> rare -> random`, deduplicating on `(ride_id, elapsed_sec, front_frame_id)`.
- `[mine_hard_examples.py:compute_lean_angle_buckets]` — Bins `|roll|` into `0-5`, `5-10`, `10-15`, `>15` (`>=15`). Note: `main` scans all `.csv` files in `--trips-dir` (not limited to `trip_*.csv`).

## Side Effects
- `[build_visor_titan.py:assemble_dataset]` — Creates `<out-dir>/{train,val}/{images,labels}`, copies source images with `shutil.copy2`, writes YOLO `.txt` label files and `<parent_of_out-dir>/visor_titan.yaml` (skipped under `--dry-run`). Reconfigures `sys.stdout`/`sys.stderr` to UTF-8 on `win32`.
- `[mine_hard_examples.py:run_pipeline]` — Reads CSV/`_meta.json` files and writes JSON manifest to `--output` (creating parent dirs). Reconfigures `sys.stdout`/`sys.stderr` to UTF-8 on `win32`.
- `[hud_simulator.py:simulate_hud_heartbeat]` — Opens a UDP socket and transmits packets to `127.0.0.1:5006`.

## Verification
- Run: `pytest tests/`
