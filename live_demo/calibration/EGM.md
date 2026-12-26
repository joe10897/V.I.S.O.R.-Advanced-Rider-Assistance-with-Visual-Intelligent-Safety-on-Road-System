# live_demo/calibration

## Overview
Generates 1:1 true-scale printable ISO 216 A4 calibration and model-car positioning mats (vector PDFs and 300 DPI PNGs) for tabletop live demonstrations with front 120° and rear 160° cameras.

## Interface
- `[generate_mats.py:create_all_in_one_pack]` — Main entrypoint bundling all 5 calibration sheets into `VISOR_A4_Calibration_Pack.pdf` and saving individual PDF/PNG outputs.
- Sheet generators:
  - `[generate_mats.py:create_overhead_birdeye_portrait]` — A4 Portrait (210×297 mm) -> `VISOR_Overhead_BirdEye_Portrait.{pdf,png}`.
  - `[generate_mats.py:create_overhead_birdeye_landscape]` — A4 Landscape (297×210 mm) -> `VISOR_Overhead_BirdEye_Landscape.{pdf,png}`.
  - `[generate_mats.py:create_front_depth_mat]` — A4 Portrait (210×297 mm) -> `VISOR_Front_120_Depth_Mat.{pdf,png}`.
  - `[generate_mats.py:create_rear_blindspot_mat]` — A4 Landscape (297×210 mm) -> `VISOR_Rear_160_Blindspot_Mat.{pdf,png}`.
  - `[generate_mats.py:create_dual_combined_mat]` — A4 Landscape (297×210 mm) -> `VISOR_Dual_Combined_Mat.{pdf,png}`.
- Drawing helpers: `draw_aerial_fiducial_target`, `draw_car_top_down_silhouette`, `draw_car_silhouette` (unused helper), `draw_scale_calibration_ruler` (100 mm check ruler), `draw_camera_datum`, `draw_overhead_camera_mount`.
- Constants: `OUTPUT_DIR`, palette/fill hex constants (`C_*`, `FILL_*`).

## Invariants
- `[generate_mats.py]` — Figures use exact inch conversion `mm / 25.4` with `ax.set_aspect('equal')`, `set_xlim`/`set_ylim` in millimeters, and `dpi=300` so outputs remain 1:1 true scale at 100% print scale.
- `[generate_mats.py:OUTPUT_DIR]` — All generated artifacts are written alongside `generate_mats.py`.

## Side Effects
- Mutates global `matplotlib.rcParams` at import time (`font.sans-serif`, `axes.unicode_minus`, `pdf.fonttype=42`, `ps.fonttype=42`).
- Writes 11 files to `OUTPUT_DIR`: 5 individual PDFs, 5 individual 300-DPI PNGs, and `VISOR_A4_Calibration_Pack.pdf`. Logs filenames to stdout.

## Verification
- Run: `pytest tests/`
