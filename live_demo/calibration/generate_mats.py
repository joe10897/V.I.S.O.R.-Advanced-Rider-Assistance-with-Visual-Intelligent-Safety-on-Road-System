# -*- coding: utf-8 -*-
"""
V.I.S.O.R. A4 Tactical Calibration & Model Car Positioning Mat Generator
Generates high-precision 1:1 true-scale printable vector PDFs and 300 DPI PNGs
for tabletop live demo with Front 120° and Rear 160° cameras, including:
1. Overhead / Angled-Down Bird's-Eye View (頂視俯拍專用 · 縱向主車道與防撞)
2. Overhead / Wide 3-Lane Bird's-Eye View (頂視俯拍專用 · 橫向三車道沙盤)
3. Horizontal Front 120° Depth Mat (地表平視 · 前鏡 120° 縱深)
4. Horizontal Rear 160° Blindspot Mat (地表平視 · 後鏡 160° 魚眼盲區)
5. Dual-Optics Combined Mat (雙鏡一體實戰展示台)
Strictly NO emojis.
"""

import os
import math
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.transforms import Affine2D
from matplotlib.backends.backend_pdf import PdfPages

# Setup font preferences for clean Traditional Chinese & Technical Typography
plt.rcParams['font.sans-serif'] = ['Microsoft JhengHei', 'SimHei', 'Segoe UI', 'sans-serif']
plt.rcParams['axes.unicode_minus'] = False
plt.rcParams['pdf.fonttype'] = 42
plt.rcParams['ps.fonttype'] = 42

OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))

# Technical Color Palette (SpaceX / Tesla HUD Clean Engineering Blueprint)
C_NAVY_DARK = "#0f172a"
C_NAVY_MID = "#1e293b"
C_NAVY_LIGHT = "#334155"
C_SLATE_LINE = "#64748b"
C_GRID_SUBTLE = "#e2e8f0"
C_GRID_MAJOR = "#cbd5e1"
C_CYAN_ACCENT = "#0284c7"
C_TEAL_ACCENT = "#0d9488"
C_RED_ALERT = "#dc2626"
C_ORANGE_WARN = "#ea580c"
C_YELLOW_CAUT = "#ca8a04"
C_GREEN_SAFE = "#16a34a"

# Zone Fill Colors (Soft translucent tints for clean paper printing)
FILL_CRITICAL = "#fee2e2"   # Red tint
FILL_WARNING = "#ffedd5"    # Orange tint
FILL_CAUTION = "#fef9c3"    # Yellow tint
FILL_SAFE = "#ecfdf5"       # Green/Cyan tint
FILL_BLINDSPOT = "#fef3c7"   # Amber blindspot tint


def draw_aerial_fiducial_target(ax, cx, cy, size=11):
    """
    Draws high-contrast aerial calibration reticle at corners for top-down camera framing.
    """
    ax.add_patch(patches.Circle((cx, cy), radius=size / 2.0, facecolor="none", edgecolor=C_NAVY_DARK, lw=1.2, zorder=25))
    w1 = patches.Wedge((cx, cy), size / 2.0, 0, 90, facecolor=C_NAVY_DARK, edgecolor="none", zorder=26)
    w2 = patches.Wedge((cx, cy), size / 2.0, 180, 270, facecolor=C_NAVY_DARK, edgecolor="none", zorder=26)
    ax.add_patch(w1)
    ax.add_patch(w2)
    ax.plot(cx, cy, marker='o', markersize=2, color="#ffffff", zorder=27)


def draw_car_top_down_silhouette(ax, cx, cy, heading_deg, length_mm=105, width_mm=45, label="TOYOTA 86", scale_tag="頂視 1:32 / 1:43", is_primary=True):
    """
    Draws an ultra-clean top-down (bird's-eye) sports car footprint with roof panel,
    windshields, hood, side mirrors, headlights/taillights, center crosshair, and heading arrow.
    heading_deg: 0 means heading upward (+Y), +angle rotates clockwise.
    """
    trans = Affine2D().rotate_deg_around(cx, cy, -heading_deg) + ax.transData
    edge_color = C_NAVY_DARK if is_primary else C_SLATE_LINE
    line_w = 1.6 if is_primary else 1.1
    fill_color = "#ffffff" if is_primary else "#f8fafc"

    # 1. Aerodynamic Body Contour
    body = patches.FancyBboxPatch(
        (cx - width_mm / 2.0, cy - length_mm / 2.0),
        width_mm, length_mm,
        boxstyle="round,pad=0,rounding_size=7",
        facecolor=fill_color, edgecolor=edge_color,
        linewidth=line_w, linestyle="-" if is_primary else "--",
        zorder=10, transform=trans
    )
    ax.add_patch(body)

    # 2. Side Rearview Mirrors (Wing Mirrors)
    mw, mh = width_mm * 0.16, length_mm * 0.08
    m_y = cy + length_mm * 0.17
    left_m = patches.FancyBboxPatch(
        (cx - width_mm / 2.0 - mw * 0.85, m_y), mw, mh,
        boxstyle="round,pad=0,rounding_size=2",
        facecolor=C_NAVY_MID, edgecolor=edge_color, lw=0.9,
        zorder=12, transform=trans
    )
    ax.add_patch(left_m)
    right_m = patches.FancyBboxPatch(
        (cx + width_mm / 2.0 - mw * 0.15, m_y), mw, mh,
        boxstyle="round,pad=0,rounding_size=2",
        facecolor=C_NAVY_MID, edgecolor=edge_color, lw=0.9,
        zorder=12, transform=trans
    )
    ax.add_patch(right_m)

    # 3. Front Hood (Engine Bonnet) Line
    hood_y = cy + length_mm * 0.22
    ax.plot([cx - width_mm * 0.38, cx, cx + width_mm * 0.38],
            [hood_y, hood_y + 3, hood_y],
            color=C_SLATE_LINE, lw=1.0, ls="-", zorder=11, transform=trans)

    # 4. Front Windshield (Trapezoid)
    ws_front_w = width_mm * 0.72
    ws_rear_w = width_mm * 0.78
    ws_top = cy + length_mm * 0.20
    ws_bot = cy + length_mm * 0.06
    ws_pts = [
        (cx - ws_front_w / 2.0, ws_top),
        (cx + ws_front_w / 2.0, ws_top),
        (cx + ws_rear_w / 2.0, ws_bot),
        (cx - ws_rear_w / 2.0, ws_bot),
    ]
    ws = patches.Polygon(ws_pts, closed=True, facecolor="#e0f2fe", edgecolor=C_SLATE_LINE, lw=1.0, zorder=11, transform=trans)
    ax.add_patch(ws)

    # 5. Roof Panel
    roof_w = width_mm * 0.74
    roof_len = length_mm * 0.26
    roof_top = cy + length_mm * 0.06
    roof_bot = roof_top - roof_len
    roof = patches.Rectangle(
        (cx - roof_w / 2.0, roof_bot), roof_w, roof_len,
        facecolor="#f1f5f9", edgecolor=C_SLATE_LINE, lw=0.9, ls="-", zorder=11, transform=trans
    )
    ax.add_patch(roof)

    # 6. Rear Windshield (Trapezoid)
    rw_top = roof_bot
    rw_bot = cy - length_mm * 0.30
    rw_front_w = roof_w
    rw_rear_w = width_mm * 0.70
    rw_pts = [
        (cx - rw_front_w / 2.0, rw_top),
        (cx + rw_front_w / 2.0, rw_top),
        (cx + rw_rear_w / 2.0, rw_bot),
        (cx - rw_rear_w / 2.0, rw_bot),
    ]
    rws = patches.Polygon(rw_pts, closed=True, facecolor="#e0f2fe", edgecolor=C_SLATE_LINE, lw=1.0, zorder=11, transform=trans)
    ax.add_patch(rws)

    # 7. Front Headlights & Rear Taillights
    hl_w, hl_h = width_mm * 0.16, length_mm * 0.07
    hl_y = cy + length_mm * 0.44
    ax.add_patch(patches.Rectangle((cx - width_mm * 0.44, hl_y), hl_w, hl_h, facecolor="#fef08a", edgecolor=C_SLATE_LINE, lw=0.8, zorder=12, transform=trans))
    ax.add_patch(patches.Rectangle((cx + width_mm * 0.44 - hl_w, hl_y), hl_w, hl_h, facecolor="#fef08a", edgecolor=C_SLATE_LINE, lw=0.8, zorder=12, transform=trans))

    tl_w, tl_h = width_mm * 0.15, length_mm * 0.05
    tl_y = cy - length_mm * 0.48
    ax.add_patch(patches.Rectangle((cx - width_mm * 0.42, tl_y), tl_w, tl_h, facecolor="#f87171", edgecolor=C_SLATE_LINE, lw=0.8, zorder=12, transform=trans))
    ax.add_patch(patches.Rectangle((cx + width_mm * 0.42 - tl_w, tl_y), tl_w, tl_h, facecolor="#f87171", edgecolor=C_SLATE_LINE, lw=0.8, zorder=12, transform=trans))

    # 8. Large Optical Center Crosshair on Roof
    cs = 8.0
    cross_y = cy - length_mm * 0.07
    ax.plot([cx - cs, cx + cs], [cross_y, cross_y], color=C_NAVY_DARK, lw=1.2, zorder=14, transform=trans)
    ax.plot([cx, cx], [cross_y - cs, cross_y + cs], color=C_NAVY_DARK, lw=1.2, zorder=14, transform=trans)
    ax.plot(cx, cross_y, marker='o', markersize=3.5, color=C_RED_ALERT, zorder=15, transform=trans)

    # 9. Heading Direction Arrow on Hood
    ax.annotate(
        "", xy=(cx, cy + length_mm * 0.45), xytext=(cx, cy + length_mm * 0.22),
        arrowprops=dict(arrowstyle="->,head_width=3.5,head_length=5", color=C_RED_ALERT if is_primary else C_CYAN_ACCENT, lw=1.6),
        zorder=14, transform=trans
    )

    # 10. Labels
    ax.text(cx, cross_y - 2, label, fontsize=7.5, fontweight='bold', color=C_NAVY_DARK,
            ha='center', va='top', zorder=16, transform=trans)
    ax.text(cx, cross_y - 8, scale_tag, fontsize=5.8, color=C_SLATE_LINE,
            ha='center', va='top', zorder=16, transform=trans)


def draw_car_silhouette(ax, cx, cy, heading_deg, length_mm=110, width_mm=46, label="TOYOTA 86", scale_tag="1:32 / 1:43", is_primary=True):
    """
    Standard profile/top hybrid footprint with wheels for ground-level perspective.
    """
    trans = Affine2D().rotate_deg_around(cx, cy, -heading_deg) + ax.transData
    edge_color = C_NAVY_DARK if is_primary else C_SLATE_LINE
    line_w = 1.6 if is_primary else 1.1
    fill_color = "#ffffff" if is_primary else "#f8fafc"

    # Main Chassis Box (Rounded)
    chassis = patches.FancyBboxPatch(
        (cx - width_mm / 2.0, cy - length_mm / 2.0),
        width_mm, length_mm,
        boxstyle="round,pad=0,rounding_size=6",
        facecolor=fill_color, edgecolor=edge_color,
        linewidth=line_w, linestyle="-" if is_primary else "--",
        zorder=10, transform=trans
    )
    ax.add_patch(chassis)

    # Four Wheels
    tw = width_mm * 0.16
    th = length_mm * 0.20
    wheel_offsets = [
        (-width_mm / 2.0 - tw * 0.45, length_mm * 0.25 - th / 2.0),
        (width_mm / 2.0 - tw * 0.55, length_mm * 0.25 - th / 2.0),
        (-width_mm / 2.0 - tw * 0.45, -length_mm * 0.28 - th / 2.0),
        (width_mm / 2.0 - tw * 0.55, -length_mm * 0.28 - th / 2.0),
    ]
    for wx, wy in wheel_offsets:
        wheel = patches.Rectangle(
            (cx + wx, cy + wy), tw, th,
            facecolor=C_NAVY_MID, edgecolor=C_NAVY_DARK,
            linewidth=1.0, zorder=12, transform=trans
        )
        ax.add_patch(wheel)

    # Cabin Outline
    cabin_w = width_mm * 0.76
    cabin_h = length_mm * 0.45
    cabin = patches.Rectangle(
        (cx - cabin_w / 2.0, cy - cabin_h * 0.35),
        cabin_w, cabin_h,
        facecolor="#f1f5f9", edgecolor=C_SLATE_LINE,
        linewidth=0.9, linestyle=":", zorder=11, transform=trans
    )
    ax.add_patch(cabin)

    # Front Windshield Arc
    fw_y = cy + cabin_h * 0.65 - cabin_h * 0.35
    ax.plot([cx - cabin_w * 0.42, cx, cx + cabin_w * 0.42],
            [fw_y - 4, fw_y + 1, fw_y - 4],
            color=C_SLATE_LINE, lw=1.0, zorder=12, transform=trans)

    # Heading Arrow
    ax.annotate(
        "", xy=(cx, cy + length_mm * 0.48), xytext=(cx, cy + length_mm * 0.16),
        arrowprops=dict(arrowstyle="->,head_width=3.5,head_length=5", color=C_RED_ALERT if is_primary else C_CYAN_ACCENT, lw=1.6),
        zorder=14, transform=trans
    )

    # Center Crosshair
    cs = 6.0
    ax.plot([cx - cs, cx + cs], [cy, cy], color=C_NAVY_DARK, lw=1.0, zorder=13, transform=trans)
    ax.plot([cx, cx], [cy - cs, cy + cs], color=C_NAVY_DARK, lw=1.0, zorder=13, transform=trans)
    ax.plot(cx, cy, marker='o', markersize=3, color=C_NAVY_DARK, zorder=14, transform=trans)

    # Label Text
    ax.text(cx, cy - 2, label, fontsize=7.5, fontweight='bold', color=C_NAVY_DARK,
            ha='center', va='center', zorder=14, transform=trans)
    ax.text(cx, cy - 10, scale_tag, fontsize=6.0, color=C_SLATE_LINE,
            ha='center', va='center', zorder=14, transform=trans)


def draw_scale_calibration_ruler(ax, x, y, length_mm=100):
    """
    Draws a 100 mm scale check ruler to verify true 1:1 printing scale.
    """
    ax.text(x, y + 8, "[ 1:1 列印驗證標尺 · SCALE VERIFICATION 100mm ]",
            fontsize=7.5, fontweight='bold', color=C_NAVY_MID, ha='left')
    ax.text(x, y - 9, "若使用實體尺測量此線段正好為 100mm (10.0cm)，即代表無縮放 100% 原始比例列印",
            fontsize=6.5, color=C_SLATE_LINE, ha='left')

    ax.plot([x, x + length_mm], [y, y], color=C_NAVY_DARK, lw=2.0, zorder=20)
    ax.plot([x, x], [y - 4, y + 4], color=C_NAVY_DARK, lw=2.0, zorder=20)
    ax.plot([x + length_mm, x + length_mm], [y - 4, y + 4], color=C_NAVY_DARK, lw=2.0, zorder=20)
    for i in range(1, 10):
        tx = x + i * 10
        h = 3 if i == 5 else 1.8
        ax.plot([tx, tx], [y - h, y + h], color=C_SLATE_LINE, lw=1.0, zorder=20)
        if i in [2, 5, 8]:
            ax.text(tx, y + 2.5, f"{i}cm", fontsize=5.5, color=C_SLATE_LINE, ha='center', va='bottom')

    ax.text(x, y + 3, "0", fontsize=6, fontweight='bold', color=C_NAVY_DARK, ha='center')
    ax.text(x + length_mm, y + 3, "100mm", fontsize=6, fontweight='bold', color=C_NAVY_DARK, ha='center')


def draw_camera_datum(ax, cx, cy, fov_deg=120, label="FRONT OPTICS (120° FOV)"):
    """
    Draws the camera physical mounting datum point and mounting base box.
    """
    bw, bh = 42, 22
    base_box = patches.FancyBboxPatch(
        (cx - bw / 2.0, cy - bh + 2), bw, bh,
        boxstyle="round,pad=0,rounding_size=3",
        facecolor="#e2e8f0", edgecolor=C_NAVY_DARK,
        linewidth=1.6, zorder=20
    )
    ax.add_patch(base_box)

    lens = patches.Circle((cx, cy), radius=7, facecolor="#0284c7", edgecolor=C_NAVY_DARK, lw=1.5, zorder=21)
    ax.add_patch(lens)
    ax.plot(cx, cy, marker='+', markersize=8, color="#ffffff", lw=1.5, zorder=22)

    ax.text(cx, cy - 8, label, fontsize=7.5, fontweight='bold', color=C_NAVY_DARK, ha='center', va='center', zorder=23)
    ax.text(cx, cy - 14, "鏡頭基準線 / LENS DATUM [0, 0]", fontsize=6.5, color=C_SLATE_LINE, ha='center', va='center', zorder=23)

    ax.plot([cx - 45, cx - bw / 2 - 2], [cy, cy], color=C_RED_ALERT, lw=1.2, ls="--", zorder=19)
    ax.plot([cx + bw / 2 + 2, cx + 45], [cy, cy], color=C_RED_ALERT, lw=1.2, ls="--", zorder=19)
    ax.text(cx - 48, cy, "ALIGN", fontsize=6, color=C_RED_ALERT, ha='right', va='center')
    ax.text(cx + 48, cy, "ALIGN", fontsize=6, color=C_RED_ALERT, ha='left', va='center')


def draw_overhead_camera_mount(ax, cx, cy, label="OVERHEAD CAMERA MOUNT / 鏡頭上方俯拍架設基準"):
    """
    Draws the overhead camera stand/mount placement indicator, nadir ground projection,
    and pitch angle guidance for top-down/downward-angled shooting.
    """
    bw, bh = 54, 20
    base_box = patches.FancyBboxPatch(
        (cx - bw / 2.0, cy - bh / 2.0), bw, bh,
        boxstyle="round,pad=0,rounding_size=4",
        facecolor="#f1f5f9", edgecolor=C_NAVY_DARK,
        linewidth=1.5, zorder=20
    )
    ax.add_patch(base_box)

    ax.add_patch(patches.Circle((cx, cy), radius=6.5, facecolor="#0284c7", edgecolor=C_NAVY_DARK, lw=1.4, zorder=21))
    ax.add_patch(patches.Circle((cx, cy), radius=2.5, facecolor="#ffffff", edgecolor=C_NAVY_DARK, lw=1.0, zorder=22))
    ax.plot(cx, cy, marker='+', markersize=8, color=C_RED_ALERT, lw=1.5, zorder=23)

    ax.text(cx, cy + bh / 2.0 + 3.5, label, fontsize=7.5, fontweight='bold', color=C_NAVY_DARK, ha='center', va='bottom', zorder=23)
    ax.text(cx, cy - bh / 2.0 - 4.0, "支架底座線 · 建議高度 H: 25~45cm · 俯角 35°~60° 或 垂直 90°", fontsize=6.2, color=C_SLATE_LINE, ha='center', va='top', zorder=23)

    ax.plot([cx - 85, cx - bw / 2 - 4], [cy, cy], color=C_RED_ALERT, lw=1.2, ls="--", zorder=19)
    ax.plot([cx + bw / 2 + 4, cx + 85], [cy, cy], color=C_RED_ALERT, lw=1.2, ls="--", zorder=19)


# ==============================================================================
# SHEET 1: OVERHEAD BIRD'S-EYE MAT - PORTRAIT (A4: 210 x 297 mm)
# Optimized for overhead/angled-downward camera with longitudinal corridor & cut-ins
# ==============================================================================
def create_overhead_birdeye_portrait(pdf=None):
    fig = plt.figure(figsize=(210 / 25.4, 297 / 25.4), dpi=300)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 210)
    ax.set_ylim(0, 297)
    ax.set_aspect('equal')
    ax.axis('off')

    margin = 7.0
    outer_box = patches.Rectangle((margin, margin), 210 - 2 * margin, 297 - 2 * margin,
                                  facecolor="#ffffff", edgecolor=C_NAVY_DARK, lw=1.5)
    ax.add_patch(outer_box)

    # 4 Corner High-Contrast Aerial Reticles
    draw_aerial_fiducial_target(ax, margin + 5, margin + 5)
    draw_aerial_fiducial_target(ax, 210 - margin - 5, margin + 5)
    draw_aerial_fiducial_target(ax, margin + 5, 297 - margin - 5)
    draw_aerial_fiducial_target(ax, 210 - margin - 5, 297 - margin - 5)

    # Engineering Grid (20mm intervals)
    for gx in range(30, 190, 20):
        ax.plot([gx, gx], [margin + 8, 272], color=C_GRID_SUBTLE, lw=0.5, ls=":", zorder=1)
    for gy in range(40, 270, 20):
        ax.plot([margin + 8, 210 - margin - 8], [gy, gy], color=C_GRID_SUBTLE, lw=0.5, ls=":", zorder=1)

    # Header Banner
    ax.text(105, 287, "V.I.S.O.R.  AUTONOMOUS  SPATIAL  TELEMETRY", fontsize=11, fontweight='heavy',
            color=C_NAVY_DARK, ha='center', va='center')
    ax.text(105, 282, "【鏡頭上方俯拍專用 · 頂視鳥瞰主車道沙盤定位圖】 · OVERHEAD BIRD'S-EYE CALIBRATION MAT",
            fontsize=8.0, fontweight='bold', color=C_CYAN_ACCENT, ha='center', va='center')
    ax.text(105, 277.5, "鏡頭架設於斜上方 (俯角 35°~60° 或垂直 90°) 向下拍攝桌面 · 支援頂視汽車模型連續追蹤與防撞分級",
            fontsize=6.8, color=C_SLATE_LINE, ha='center', va='center')
    ax.plot([25, 185], [275, 275], color=C_GRID_MAJOR, lw=0.8)

    # Camera Mount Base at Bottom
    cam_x, cam_y = 105.0, 32.0

    # Threat Zones (Ground Projected Annular Wedges)
    zones = [
        (0, 65, FILL_CRITICAL, C_RED_ALERT, "CRITICAL ZONE (<2.5m) · 煞停防撞區"),
        (65, 130, FILL_WARNING, C_ORANGE_WARN, "WARNING ZONE (2.5m~5.2m) · 減速預警區"),
        (130, 195, FILL_CAUTION, C_YELLOW_CAUT, "CAUTION ZONE (5.2m~9.5m) · 跟車觀察區"),
        (195, 240, FILL_SAFE, C_GREEN_SAFE, "SAFE CORRIDOR (>9.5m) · 自由通行廊道")
    ]
    for r_in, r_out, fill_c, edge_c, title in zones:
        wedge = patches.Wedge((cam_x, cam_y), r_out, 30, 150, width=(r_out - r_in),
                              facecolor=fill_c, edgecolor=edge_c, lw=0.9, ls="-", alpha=0.5, zorder=2)
        ax.add_patch(wedge)

    # Main Highway Lane Dividers (Dashed lines: Center Lane width 76mm: [-38, +38])
    lane_hw = 38.0
    for dy in range(40, 260, 14):
        ax.plot([cam_x - lane_hw, cam_x - lane_hw], [dy, dy + 8], color=C_CYAN_ACCENT, lw=1.2, ls="-", zorder=4)
        ax.plot([cam_x + lane_hw, cam_x + lane_hw], [dy, dy + 8], color=C_CYAN_ACCENT, lw=1.2, ls="-", zorder=4)

    # Road Centerline (0° Optical Axis)
    ax.plot([cam_x, cam_x], [cam_y + 12, 272], color=C_RED_ALERT, lw=1.5, ls="--", zorder=5)
    ax.text(cam_x, 272, "0° 中心光軸 / 車道分界", fontsize=6.5, fontweight='bold', color=C_RED_ALERT, ha='center', va='bottom')

    # Metric Distance Ticks on Centerline
    for d_mm, d_txt in [(50, "5cm (近距)"), (100, "10cm (中距)"), (150, "15cm (標準)"), (200, "20cm (遠距)")]:
        dy = cam_y + d_mm
        ax.plot([cam_x - 6, cam_x + 6], [dy, dy], color=C_NAVY_DARK, lw=1.4, zorder=6)
        ax.text(cam_x + 8, dy, f"D = {d_mm}mm · {d_txt}", fontsize=5.8, fontweight='bold', color=C_NAVY_MID, ha='left', va='center', zorder=6)

    # Angular Projection Rays
    rays = [
        (-25, C_SLATE_LINE, 1.0, "--", "-25° (左切入線)"),
        (25, C_SLATE_LINE, 1.0, "--", "+25° (右側線)"),
        (-50, C_NAVY_MID, 1.2, "-", "-50° 視野極限"),
        (50, C_NAVY_MID, 1.2, "-", "+50° 視野極限"),
    ]
    for deg, color, lw, ls, txt in rays:
        math_deg = 90.0 - deg
        rx = cam_x + 235 * math.cos(math.radians(math_deg))
        ry = cam_y + 235 * math.sin(math.radians(math_deg))
        ax.plot([cam_x, rx], [cam_y, ry], color=color, lw=lw, ls=ls, zorder=3)
        if ry < 270 and rx > 15 and rx < 195:
            ax.text(rx, ry, txt, fontsize=6, fontweight='bold', color=color,
                    ha='right' if deg < 0 else 'left', va='center', zorder=4)

    # =========================================================================
    # PRE-MARKED OVERHEAD MODEL CAR SILHOUETTES (TOP-DOWN)
    # =========================================================================
    # Target 1: Center Forward Vehicle (Slot 1)
    # cx = 105, cy = 135 (Distance 103mm from camera base)
    draw_car_top_down_silhouette(ax, 105.0, 135.0, heading_deg=0, length_mm=100, width_mm=44,
                                 label="TOYOTA 86", scale_tag="頂視 1:32 / 1:43", is_primary=True)
    ax.text(105, 135 + 56, "【俯拍演示點 1 · 主車道標準目標】", fontsize=7.5, fontweight='bold', color=C_NAVY_DARK, ha='center', va='bottom')
    ax.text(105, 135 + 50, "距離 10.3cm (等效 3.6m) · 示範頂視俯角下 YOLO26n 穩定鎖定與平滑雷達定位", fontsize=6, color=C_SLATE_LINE, ha='center', va='bottom')

    # Target 2: Left Cut-In Vehicle (Slot 2)
    # cx = 50, cy = 145, heading = 25 deg
    c2_x, c2_y = 52.0, 142.0
    draw_car_top_down_silhouette(ax, c2_x, c2_y, heading_deg=25, length_mm=95, width_mm=42,
                                 label="CUT-IN CAR", scale_tag="外側鬼探頭切入位", is_primary=False)
    ax.text(c2_x, c2_y + 53, "【俯拍演示點 2 · 斜向切入目標】", fontsize=7, fontweight='bold', color=C_ORANGE_WARN, ha='center', va='bottom')
    ax.text(c2_x, c2_y + 48, "斜切角 25° · 示範車輛變換車道與橫向敏感度跳變", fontsize=5.5, color=C_SLATE_LINE, ha='center', va='bottom')

    # Target 3: Emergency Close Stop (Slot 3)
    # cx = 105, cy = 65 (Distance 33mm)
    draw_car_top_down_silhouette(ax, 105.0, 65.0, heading_deg=0, length_mm=95, width_mm=42,
                                 label="STOP LINE", scale_tag="極近距煞停臨界", is_primary=False)
    ax.text(105, 65 - 28, "【俯拍演示點 3 · 極近距防撞煞停】", fontsize=7, fontweight='bold', color=C_RED_ALERT, ha='center', va='top')
    ax.text(105, 65 - 34, "距離 3.3cm · 觸發 CRITICAL 紅色警報、頂部警示光暈與蜂鳴音效", fontsize=5.5, color=C_SLATE_LINE, ha='center', va='top')

    # Overhead Camera Mount Datum
    draw_overhead_camera_mount(ax, cam_x, cam_y, label="鏡頭上方架設基準線 (OVERHEAD MOUNT)")

    # Bottom Scale Verification Ruler
    draw_scale_calibration_ruler(ax, 16, 14, length_mm=100)

    # Footnote
    ax.text(194, 12, "V.I.S.O.R. SYSTEM · ISO 216 A4 (210×297mm) · 100% SCALE",
            fontsize=6, color=C_SLATE_LINE, ha='right', va='center')

    out_pdf = os.path.join(OUTPUT_DIR, "VISOR_Overhead_BirdEye_Portrait.pdf")
    out_png = os.path.join(OUTPUT_DIR, "VISOR_Overhead_BirdEye_Portrait.png")
    fig.savefig(out_pdf, format="pdf", dpi=300)
    fig.savefig(out_png, format="png", dpi=300)
    if pdf is not None:
        pdf.savefig(fig)
    plt.close(fig)
    print(f"[+] Generated: {out_pdf}")
    print(f"[+] Generated: {out_png}")
    return out_pdf, out_png


# ==============================================================================
# SHEET 2: OVERHEAD BIRD'S-EYE MAT - LANDSCAPE (A4: 297 x 210 mm)
# Optimized for overhead wide 3-lane tabletop staging & multi-car arena
# ==============================================================================
def create_overhead_birdeye_landscape(pdf=None):
    fig = plt.figure(figsize=(297 / 25.4, 210 / 25.4), dpi=300)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 297)
    ax.set_ylim(0, 210)
    ax.set_aspect('equal')
    ax.axis('off')

    margin = 7.0
    outer_box = patches.Rectangle((margin, margin), 297 - 2 * margin, 210 - 2 * margin,
                                  facecolor="#ffffff", edgecolor=C_NAVY_DARK, lw=1.5)
    ax.add_patch(outer_box)

    # 4 Corner High-Contrast Aerial Reticles
    draw_aerial_fiducial_target(ax, margin + 5, margin + 5)
    draw_aerial_fiducial_target(ax, 297 - margin - 5, margin + 5)
    draw_aerial_fiducial_target(ax, margin + 5, 210 - margin - 5)
    draw_aerial_fiducial_target(ax, 297 - margin - 5, 210 - margin - 5)

    # Engineering Grid (25mm intervals)
    for gx in range(35, 280, 25):
        ax.plot([gx, gx], [margin + 8, 185], color=C_GRID_SUBTLE, lw=0.5, ls=":", zorder=1)
    for gy in range(35, 185, 25):
        ax.plot([margin + 8, 297 - margin - 8], [gy, gy], color=C_GRID_SUBTLE, lw=0.5, ls=":", zorder=1)

    # Header Banner
    ax.text(148.5, 201, "V.I.S.O.R.  AUTONOMOUS  SPATIAL  TELEMETRY", fontsize=11, fontweight='heavy',
            color=C_NAVY_DARK, ha='center', va='center')
    ax.text(148.5, 196, "【鏡頭上方俯拍專用 · 廣角三車道沙盤定位圖】 · OVERHEAD WIDE 3-LANE ARENA MAT",
            fontsize=8.0, fontweight='bold', color=C_ORANGE_WARN, ha='center', va='center')
    ax.text(148.5, 191.5, "鏡頭架設於斜上方向下俯拍 · 橫向完整展開左車道、主車道、右車道，支援多車同時追蹤與死角超車演示",
            fontsize=6.8, color=C_SLATE_LINE, ha='center', va='center')
    ax.plot([40, 257], [188, 188], color=C_GRID_MAJOR, lw=0.8)

    # Camera Mount Base at Bottom Center
    cam_x, cam_y = 148.5, 28.0

    # 3-Lane Corridors (Left Lane: [72.5, 122.5], Center Lane: [122.5, 174.5], Right Lane: [174.5, 224.5])
    lane_w = 52.0
    for dy in range(35, 180, 14):
        ax.plot([cam_x - lane_w / 2.0, cam_x - lane_w / 2.0], [dy, dy + 8], color=C_CYAN_ACCENT, lw=1.2, ls="-", zorder=4)
        ax.plot([cam_x + lane_w / 2.0, cam_x + lane_w / 2.0], [dy, dy + 8], color=C_CYAN_ACCENT, lw=1.2, ls="-", zorder=4)
        ax.plot([cam_x - lane_w * 1.5, cam_x - lane_w * 1.5], [dy, dy + 8], color=C_SLATE_LINE, lw=0.8, ls="--", zorder=3)
        ax.plot([cam_x + lane_w * 1.5, cam_x + lane_w * 1.5], [dy, dy + 8], color=C_SLATE_LINE, lw=0.8, ls="--", zorder=3)

    # Lane Labels at Top
    ax.text(cam_x - lane_w, 184, "【LANE 1: 左側超車道】", fontsize=6.5, fontweight='bold', color=C_SLATE_LINE, ha='center')
    ax.text(cam_x, 184, "【LANE 2: 主車道 (EGO)】", fontsize=6.5, fontweight='bold', color=C_NAVY_DARK, ha='center')
    ax.text(cam_x + lane_w, 184, "【LANE 3: 右側慢車道】", fontsize=6.5, fontweight='bold', color=C_SLATE_LINE, ha='center')

    # Threat Arcs
    zones = [
        (0, 50, FILL_CRITICAL, C_RED_ALERT),
        (50, 105, FILL_WARNING, C_ORANGE_WARN),
        (105, 155, FILL_SAFE, C_GREEN_SAFE)
    ]
    for r_in, r_out, fill_c, edge_c in zones:
        wedge = patches.Wedge((cam_x, cam_y), r_out, 15, 165, width=(r_out - r_in),
                              facecolor=fill_c, edgecolor=edge_c, lw=0.9, ls="-", alpha=0.45, zorder=2)
        ax.add_patch(wedge)

    # Centerline 0°
    ax.plot([cam_x, cam_x], [cam_y + 12, 182], color=C_RED_ALERT, lw=1.4, ls="--", zorder=5)

    # Distance Ticks on 0° axis
    for d_mm, d_txt in [(45, "4.5cm"), (90, "9.0cm"), (140, "14.0cm")]:
        dy = cam_y + d_mm
        ax.plot([cam_x - 5, cam_x + 5], [dy, dy], color=C_NAVY_DARK, lw=1.2, zorder=6)
        ax.text(cam_x + 6, dy, f"D={d_txt}", fontsize=5.5, fontweight='bold', color=C_NAVY_MID, ha='left', va='center', zorder=6)

    # =========================================================================
    # PRE-MARKED TOP-DOWN CAR SILHOUETTES
    # =========================================================================
    # Target 1: Center Leading Vehicle
    draw_car_top_down_silhouette(ax, cam_x, 115.0, heading_deg=0, length_mm=90, width_mm=40,
                                 label="TOYOTA 86", scale_tag="主車道目標 (D=8.7cm)", is_primary=True)

    # Target 2: Left Blindspot Overtaking Vehicle
    draw_car_top_down_silhouette(ax, cam_x - lane_w, 100.0, heading_deg=-5, length_mm=90, width_mm=40,
                                 label="OVERTAKE CAR", scale_tag="左道超車目標", is_primary=False)

    # Target 3: Right Cut-In Vehicle
    draw_car_top_down_silhouette(ax, cam_x + lane_w * 0.75, 125.0, heading_deg=-20, length_mm=90, width_mm=40,
                                 label="CUT-IN CAR", scale_tag="右道切入目標", is_primary=False)

    # Overhead Camera Mount Datum at Bottom Center
    draw_overhead_camera_mount(ax, cam_x, cam_y, label="俯拍鏡頭架設基準 (H: 25~45cm · 俯角 35°~60°)")

    # Scale Calibration Ruler at Bottom Left
    draw_scale_calibration_ruler(ax, 16, 14, length_mm=100)

    # Footnote
    ax.text(280, 14, "V.I.S.O.R. SYSTEM · ISO 216 A4 (297×210mm) · 100% SCALE",
            fontsize=6, color=C_SLATE_LINE, ha='right', va='center')

    out_pdf = os.path.join(OUTPUT_DIR, "VISOR_Overhead_BirdEye_Landscape.pdf")
    out_png = os.path.join(OUTPUT_DIR, "VISOR_Overhead_BirdEye_Landscape.png")
    fig.savefig(out_pdf, format="pdf", dpi=300)
    fig.savefig(out_png, format="png", dpi=300)
    if pdf is not None:
        pdf.savefig(fig)
    plt.close(fig)
    print(f"[+] Generated: {out_pdf}")
    print(f"[+] Generated: {out_png}")
    return out_pdf, out_png


# ==============================================================================
# SHEET 3: HORIZONTAL FRONT 120° DEPTH MAT (A4 Portrait: 210 x 297 mm)
# ==============================================================================
def create_front_depth_mat(pdf=None):
    fig = plt.figure(figsize=(210 / 25.4, 297 / 25.4), dpi=300)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 210)
    ax.set_ylim(0, 297)
    ax.set_aspect('equal')
    ax.axis('off')

    margin = 7.0
    outer_box = patches.Rectangle((margin, margin), 210 - 2 * margin, 297 - 2 * margin,
                                  facecolor="#ffffff", edgecolor=C_NAVY_DARK, lw=1.5)
    ax.add_patch(outer_box)
    inner_box = patches.Rectangle((margin + 1.8, margin + 1.8), 210 - 2 * (margin + 1.8), 297 - 2 * (margin + 1.8),
                                  facecolor="none", edgecolor=C_GRID_MAJOR, lw=0.8, ls=":")
    ax.add_patch(inner_box)

    # Corner Reticles
    draw_aerial_fiducial_target(ax, margin + 5, margin + 5)
    draw_aerial_fiducial_target(ax, 210 - margin - 5, margin + 5)
    draw_aerial_fiducial_target(ax, margin + 5, 297 - margin - 5)
    draw_aerial_fiducial_target(ax, 210 - margin - 5, 297 - margin - 5)

    # Header Banner
    ax.text(105, 287, "V.I.S.O.R.  AUTONOMOUS  SPATIAL  TELEMETRY", fontsize=11, fontweight='heavy',
            color=C_NAVY_DARK, ha='center', va='center')
    ax.text(105, 282, "【前鏡頭 120° 縱向深距測試與模型車定位圖】 · FRONT OPTICS 120° TACTICAL DEPTH MAT",
            fontsize=8.5, fontweight='bold', color=C_CYAN_ACCENT, ha='center', va='center')
    ax.text(105, 277.5, "適用於桌上 Live Demo · YOLO26n / YOLO11n 實車距離估算、煞停警示與橫向切入展示",
            fontsize=7, color=C_SLATE_LINE, ha='center', va='center')
    ax.plot([25, 185], [275, 275], color=C_GRID_MAJOR, lw=0.8)

    cam_x, cam_y = 105.0, 32.0

    zones = [
        (0, 65, FILL_CRITICAL, C_RED_ALERT, "CRITICAL ZONE (<2.5m) · 緊急煞停防撞區", "TTC < 1.4s · 觸發緊急蜂鳴警報與紅色 HUD 框"),
        (65, 130, FILL_WARNING, C_ORANGE_WARN, "WARNING ZONE (2.5m~5.2m) · 減速預警區", "TTC < 2.4s · 視覺預警提示與聲響預告"),
        (130, 195, FILL_CAUTION, C_YELLOW_CAUT, "CAUTION ZONE (5.2m~9.5m) · 跟車觀察區", "目標鎖定與連續距離/相對速度追蹤"),
        (195, 240, FILL_SAFE, C_GREEN_SAFE, "SAFE CORRIDOR (>9.5m) · 安全通行廊道", "綠色常態框 · 自主巡航安全視野")
    ]

    for r_in, r_out, fill_c, edge_c, title, desc in zones:
        wedge = patches.Wedge((cam_x, cam_y), r_out, 30, 150, width=(r_out - r_in),
                              facecolor=fill_c, edgecolor=edge_c, lw=1.0, ls="-", alpha=0.55, zorder=2)
        ax.add_patch(wedge)
        mid_r = (r_in + r_out) / 2.0
        label_ang_deg = 32.0
        lx = cam_x + mid_r * math.cos(math.radians(label_ang_deg))
        ly = cam_y + mid_r * math.sin(math.radians(label_ang_deg))
        ax.text(lx + 2, ly, f"R = {int(mid_r)}mm", fontsize=6, fontweight='bold', color=edge_c, ha='left', va='center')

    rays = [
        (0, C_RED_ALERT, 2.0, "-", "0° (光軸基準 BORESIGHT)"),
        (-15, C_SLATE_LINE, 0.9, "--", "-15°"),
        (15, C_SLATE_LINE, 0.9, "--", "+15°"),
        (-30, C_CYAN_ACCENT, 1.2, "-", "-30° (切入主監控線)"),
        (30, C_CYAN_ACCENT, 1.2, "-", "+30° (切入主監控線)"),
        (-45, C_SLATE_LINE, 0.9, "--", "-45°"),
        (45, C_SLATE_LINE, 0.9, "--", "+45°"),
        (-60, C_NAVY_DARK, 1.8, "-", "-60° (120° FOV 極限)"),
        (60, C_NAVY_DARK, 1.8, "-", "+60° (120° FOV 極限)"),
    ]

    max_ray_len = 240.0
    for deg, color, lw, ls, txt in rays:
        math_deg = 90.0 - deg
        rx = cam_x + max_ray_len * math.cos(math.radians(math_deg))
        ry = cam_y + max_ray_len * math.sin(math.radians(math_deg))
        ax.plot([cam_x, rx], [cam_y, ry], color=color, lw=lw, ls=ls, zorder=3)

        tx = cam_x + (max_ray_len + 4) * math.cos(math.radians(math_deg))
        ty = cam_y + (max_ray_len + 4) * math.sin(math.radians(math_deg))
        if ty < 274:
            ax.text(tx, ty, txt, fontsize=6.5, fontweight='bold', color=color,
                    ha='center' if deg == 0 else ('right' if deg < 0 else 'left'),
                    va='bottom' if deg == 0 else 'center', zorder=4)

    dist_ticks = [
        (50, "5.0 cm (等效 1.8m)"),
        (100, "10.0 cm (等效 3.5m)"),
        (150, "15.0 cm (等效 5.8m)"),
        (200, "20.0 cm (等效 8.8m)"),
    ]
    for d_mm, d_txt in dist_ticks:
        dy = cam_y + d_mm
        ax.plot([cam_x - 8, cam_x + 8], [dy, dy], color=C_NAVY_DARK, lw=1.2, zorder=5)
        ax.text(cam_x + 10, dy, d_txt, fontsize=6, fontweight='bold', color=C_NAVY_MID, ha='left', va='center', zorder=5)

    legend_box = patches.FancyBboxPatch(
        (margin + 3, 240), 55, 30,
        boxstyle="round,pad=0,rounding_size=3",
        facecolor="#ffffff", edgecolor=C_GRID_MAJOR, lw=0.8, zorder=8
    )
    ax.add_patch(legend_box)
    ax.text(margin + 5, 267, "[ 威脅分級閥值說明 ]", fontsize=6.5, fontweight='bold', color=C_NAVY_DARK)
    ax.text(margin + 5, 261, "紅色: 0~6.5cm (煞停 <2.5m)", fontsize=5.5, color=C_RED_ALERT)
    ax.text(margin + 5, 255, "橙色: 6.5~13cm (減速 2.5~5.2m)", fontsize=5.5, color=C_ORANGE_WARN)
    ax.text(margin + 5, 249, "黃色: 13~19.5cm (跟車 5.2~9.5m)", fontsize=5.5, color=C_YELLOW_CAUT)
    ax.text(margin + 5, 243, "綠色: 19.5cm+ (安全 >9.5m)", fontsize=5.5, color=C_GREEN_SAFE)

    # Pre-marked Car Targets
    draw_car_top_down_silhouette(ax, 105.0, 125.0, heading_deg=0, length_mm=100, width_mm=44,
                                 label="TOYOTA 86", scale_tag="演示點 1 · 正方直行標準位", is_primary=True)
    ax.text(105, 125 + 56, "【演示點 1 · 前方標準直行】", fontsize=7.5, fontweight='bold', color=C_NAVY_DARK, ha='center', va='bottom')
    ax.text(105, 125 + 50, "距離 9.3cm (等效 3.3m) · 示範 YOLO26n 穩定鎖定與平滑雷達指標", fontsize=6, color=C_SLATE_LINE, ha='center', va='bottom')

    c2_x, c2_y = 52.0, 134.0
    draw_car_top_down_silhouette(ax, c2_x, c2_y, heading_deg=25, length_mm=95, width_mm=42,
                                 label="CUT-IN CAR", scale_tag="演示點 2 · 鬼探頭切入位", is_primary=False)
    ax.text(c2_x, c2_y + 54, "【演示點 2 · 左側切入】", fontsize=7, fontweight='bold', color=C_ORANGE_WARN, ha='center', va='bottom')
    ax.text(c2_x, c2_y + 49, "角度 -28° · 示範橫向敏感度與預警跳變", fontsize=5.5, color=C_SLATE_LINE, ha='center', va='bottom')

    draw_car_top_down_silhouette(ax, 105.0, 62.0, heading_deg=0, length_mm=95, width_mm=42,
                                 label="COLLISION STOP", scale_tag="演示點 3 · 極近距煞停位", is_primary=False)
    ax.text(105, 62 - 27, "【演示點 3 · 極近距防撞煞停】", fontsize=7, fontweight='bold', color=C_RED_ALERT, ha='center', va='top')
    ax.text(105, 62 - 33, "距離 3.0cm · 立即觸發 CRITICAL 警報、紅色光帶與蜂鳴音效", fontsize=5.5, color=C_SLATE_LINE, ha='center', va='top')

    draw_camera_datum(ax, cam_x, cam_y, fov_deg=120, label="前鏡頭 120° (USB Camera 2)")
    draw_scale_calibration_ruler(ax, 15, 14, length_mm=100)

    ax.text(195, 12, "V.I.S.O.R. SYSTEM · ISO 216 A4 (210×297mm) · 100% SCALE",
            fontsize=6, color=C_SLATE_LINE, ha='right', va='center')

    out_pdf = os.path.join(OUTPUT_DIR, "VISOR_Front_120_Depth_Mat.pdf")
    out_png = os.path.join(OUTPUT_DIR, "VISOR_Front_120_Depth_Mat.png")
    fig.savefig(out_pdf, format="pdf", dpi=300)
    fig.savefig(out_png, format="png", dpi=300)
    if pdf is not None:
        pdf.savefig(fig)
    plt.close(fig)
    print(f"[+] Generated: {out_pdf}")
    print(f"[+] Generated: {out_png}")
    return out_pdf, out_png


# ==============================================================================
# SHEET 4: REAR 160° BLINDSPOT CALIBRATION MAT (A4 Landscape: 297 x 210 mm)
# ==============================================================================
def create_rear_blindspot_mat(pdf=None):
    fig = plt.figure(figsize=(297 / 25.4, 210 / 25.4), dpi=300)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 297)
    ax.set_ylim(0, 210)
    ax.set_aspect('equal')
    ax.axis('off')

    margin = 7.0
    outer_box = patches.Rectangle((margin, margin), 297 - 2 * margin, 210 - 2 * margin,
                                  facecolor="#ffffff", edgecolor=C_NAVY_DARK, lw=1.5)
    ax.add_patch(outer_box)
    inner_box = patches.Rectangle((margin + 1.8, margin + 1.8), 297 - 2 * (margin + 1.8), 210 - 2 * (margin + 1.8),
                                  facecolor="none", edgecolor=C_GRID_MAJOR, lw=0.8, ls=":")
    ax.add_patch(inner_box)

    draw_aerial_fiducial_target(ax, margin + 5, margin + 5)
    draw_aerial_fiducial_target(ax, 297 - margin - 5, margin + 5)
    draw_aerial_fiducial_target(ax, margin + 5, 210 - margin - 5)
    draw_aerial_fiducial_target(ax, 297 - margin - 5, 210 - margin - 5)

    ax.text(148.5, 201, "V.I.S.O.R.  AUTONOMOUS  SPATIAL  TELEMETRY", fontsize=11, fontweight='heavy',
            color=C_NAVY_DARK, ha='center', va='center')
    ax.text(148.5, 196, "【後鏡頭 160° 魚眼超廣角與左右後視盲區定位圖】 · REAR FISHEYE 160° BLINDSPOT MAT",
            fontsize=8.5, fontweight='bold', color=C_ORANGE_WARN, ha='center', va='center')
    ax.text(148.5, 191.5, "專用測試桌上左右死角超車 (BLIND-L / BLIND-R)、快速逼近追尾預警與車側光暈連動",
            fontsize=7, color=C_SLATE_LINE, ha='center', va='center')
    ax.plot([40, 257], [189, 189], color=C_GRID_MAJOR, lw=0.8)

    cam_x, cam_y = 148.5, 28.0
    r_max = 160.0

    wedge_all = patches.Wedge((cam_x, cam_y), r_max, 10, 170, facecolor="#f8fafc", edgecolor=C_GRID_MAJOR, lw=1.0, zorder=1)
    ax.add_patch(wedge_all)

    wedge_bl = patches.Wedge((cam_x, cam_y), r_max, 125, 165, width=125,
                             facecolor=FILL_BLINDSPOT, edgecolor=C_ORANGE_WARN, lw=1.2, ls="--", alpha=0.6, zorder=2)
    ax.add_patch(wedge_bl)

    wedge_br = patches.Wedge((cam_x, cam_y), r_max, 15, 55, width=125,
                             facecolor=FILL_BLINDSPOT, edgecolor=C_ORANGE_WARN, lw=1.2, ls="--", alpha=0.6, zorder=2)
    ax.add_patch(wedge_br)

    wedge_tail = patches.Wedge((cam_x, cam_y), 110, 70, 110, width=80,
                               facecolor=FILL_WARNING, edgecolor=C_RED_ALERT, lw=1.2, ls="-", alpha=0.45, zorder=2)
    ax.add_patch(wedge_tail)

    wedge_crit = patches.Wedge((cam_x, cam_y), 50, 10, 170,
                               facecolor=FILL_CRITICAL, edgecolor=C_RED_ALERT, lw=1.2, ls="-", alpha=0.55, zorder=3)
    ax.add_patch(wedge_crit)

    for d_mm, d_txt in [(50, "5.0 cm (近距防撞)"), (100, "10.0 cm (中距預警)"), (150, "15.0 cm (遠距監控)")]:
        arc = patches.Arc((cam_x, cam_y), d_mm * 2, d_mm * 2, angle=0, theta1=10, theta2=170,
                          edgecolor=C_SLATE_LINE, lw=0.9, ls=":", zorder=3)
        ax.add_patch(arc)
        ax.text(cam_x, cam_y + d_mm + 1.5, f"R = {d_mm}mm · {d_txt}", fontsize=5.5, color=C_SLATE_LINE,
                ha='center', va='bottom', zorder=4)

    rear_rays = [
        (0, C_RED_ALERT, 2.0, "-", "180° 正後方光軸 (TAILGATE)"),
        (-20, C_SLATE_LINE, 1.0, "--", "-20° 追尾逼近走廊"),
        (20, C_SLATE_LINE, 1.0, "--", "+20° 追尾逼近走廊"),
        (-40, C_ORANGE_WARN, 1.4, "-", "BLIND-L 左盲區起始 (-40°)"),
        (40, C_ORANGE_WARN, 1.4, "-", "BLIND-R 右盲區起始 (+40°)"),
        (-60, C_ORANGE_WARN, 1.1, "--", "-60° 左後死角"),
        (60, C_ORANGE_WARN, 1.1, "--", "+60° 右後死角"),
        (-80, C_NAVY_DARK, 2.0, "-", "-80° (160° 魚眼極限)"),
        (80, C_NAVY_DARK, 2.0, "-", "+80° (160° 魚眼極限)"),
    ]

    for deg, color, lw, ls, txt in rear_rays:
        math_deg = 90.0 - deg
        rx = cam_x + (r_max + 3) * math.cos(math.radians(math_deg))
        ry = cam_y + (r_max + 3) * math.sin(math.radians(math_deg))
        ax.plot([cam_x, rx], [cam_y, ry], color=color, lw=lw, ls=ls, zorder=4)

        tx = cam_x + (r_max + 6) * math.cos(math.radians(math_deg))
        ty = cam_y + (r_max + 6) * math.sin(math.radians(math_deg))
        if ty < 190 and tx > 12 and tx < 285:
            ax.text(tx, ty, txt, fontsize=6.5, fontweight='bold', color=color,
                    ha='center' if deg == 0 else ('right' if deg < 0 else 'left'),
                    va='bottom' if deg == 0 else 'center', zorder=5)

    ax.text(cam_x - 85, cam_y + 90, "【左側盲區監控區】\nBLIND-L SECTOR (-35°~-75°)\n觸發左側邊界琥珀/紅光光暈",
            fontsize=7, fontweight='bold', color=C_ORANGE_WARN, ha='center', va='center', zorder=6)
    ax.text(cam_x + 85, cam_y + 90, "【右側盲區監控區】\nBLIND-R SECTOR (+35°~+75°)\n觸發右側邊界琥珀/紅光光暈",
            fontsize=7, fontweight='bold', color=C_ORANGE_WARN, ha='center', va='center', zorder=6)
    ax.text(cam_x, cam_y + 138, "【正後方急速逼近走廊】\nTTC < 2.0s 追尾警示",
            fontsize=7, fontweight='bold', color=C_RED_ALERT, ha='center', va='center', zorder=6)

    # Pre-marked Car Footprints
    r1_x, r1_y = 58.0, 99.0
    draw_car_top_down_silhouette(ax, r1_x, r1_y, heading_deg=-15, length_mm=95, width_mm=42,
                                 label="TOYOTA 86", scale_tag="演示點 R1 · 左後死角超車", is_primary=True)
    ax.text(r1_x, r1_y + 54, "【演示點 R1 · 左盲區超車】", fontsize=7.5, fontweight='bold', color=C_ORANGE_WARN, ha='center')
    ax.text(r1_x, r1_y + 49, "距離 11.5cm · 示範 BLIND-L 觸發與螢幕左緣呼吸光", fontsize=5.8, color=C_SLATE_LINE, ha='center')

    r2_x, r2_y = 239.0, 99.0
    draw_car_top_down_silhouette(ax, r2_x, r2_y, heading_deg=15, length_mm=95, width_mm=42,
                                 label="TOYOTA 86", scale_tag="演示點 R2 · 右後死角超車", is_primary=False)
    ax.text(r2_x, r2_y + 54, "【演示點 R2 · 右盲區超車】", fontsize=7.5, fontweight='bold', color=C_ORANGE_WARN, ha='center')
    ax.text(r2_x, r2_y + 49, "距離 11.5cm · 示範 BLIND-R 觸發與螢幕右緣光暈", fontsize=5.8, color=C_SLATE_LINE, ha='center')

    r3_x, r3_y = 148.5, 95.0
    draw_car_top_down_silhouette(ax, r3_x, r3_y, heading_deg=0, length_mm=95, width_mm=42,
                                 label="TAILGATER", scale_tag="演示點 R3 · 急速逼近車輛", is_primary=False)
    ax.text(r3_x, r3_y + 53, "【演示點 R3 · 後方逼近追尾】", fontsize=7.5, fontweight='bold', color=C_RED_ALERT, ha='center')
    ax.text(r3_x, r3_y + 48, "距離 6.7cm · 示範快速逼近 TTC 縮小與音效警報", fontsize=5.8, color=C_SLATE_LINE, ha='center')

    draw_camera_datum(ax, cam_x, cam_y, fov_deg=160, label="後鏡頭 160° (USB Camera 1 · 魚眼鏡頭)")
    draw_scale_calibration_ruler(ax, 16, 14, length_mm=100)

    ax.text(280, 14, "V.I.S.O.R. SYSTEM · ISO 216 A4 (297×210mm) · 100% SCALE",
            fontsize=6, color=C_SLATE_LINE, ha='right', va='center')

    out_pdf = os.path.join(OUTPUT_DIR, "VISOR_Rear_160_Blindspot_Mat.pdf")
    out_png = os.path.join(OUTPUT_DIR, "VISOR_Rear_160_Blindspot_Mat.png")
    fig.savefig(out_pdf, format="pdf", dpi=300)
    fig.savefig(out_png, format="png", dpi=300)
    if pdf is not None:
        pdf.savefig(fig)
    plt.close(fig)
    print(f"[+] Generated: {out_pdf}")
    print(f"[+] Generated: {out_png}")
    return out_pdf, out_png


# ==============================================================================
# SHEET 5: DUAL-OPTICS COMBINED STAGING MAT (A4 Landscape: 297 x 210 mm)
# ==============================================================================
def create_dual_combined_mat(pdf=None):
    fig = plt.figure(figsize=(297 / 25.4, 210 / 25.4), dpi=300)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 297)
    ax.set_ylim(0, 210)
    ax.set_aspect('equal')
    ax.axis('off')

    margin = 7.0
    outer_box = patches.Rectangle((margin, margin), 297 - 2 * margin, 210 - 2 * margin,
                                  facecolor="#ffffff", edgecolor=C_NAVY_DARK, lw=1.5)
    ax.add_patch(outer_box)
    inner_box = patches.Rectangle((margin + 1.8, margin + 1.8), 297 - 2 * (margin + 1.8), 210 - 2 * (margin + 1.8),
                                  facecolor="none", edgecolor=C_GRID_MAJOR, lw=0.8, ls=":")
    ax.add_patch(inner_box)

    draw_aerial_fiducial_target(ax, margin + 5, margin + 5)
    draw_aerial_fiducial_target(ax, 297 - margin - 5, margin + 5)
    draw_aerial_fiducial_target(ax, margin + 5, 210 - margin - 5)
    draw_aerial_fiducial_target(ax, 297 - margin - 5, 210 - margin - 5)

    ax.text(148.5, 201, "V.I.S.O.R.  AUTONOMOUS  SPATIAL  TELEMETRY", fontsize=11, fontweight='heavy',
            color=C_NAVY_DARK, ha='center', va='center')
    ax.text(148.5, 196, "【前後雙鏡一體化桌面實戰展示台】 · DUAL-OPTICS COMBINED ARENA MAT",
            fontsize=8.5, fontweight='bold', color=C_TEAL_ACCENT, ha='center', va='center')
    ax.text(148.5, 191.5, "一張 A4 即可同時擺放前鏡 120° 與後鏡 160° 進行雙鏡聯動展示，提供標準車位與刻度",
            fontsize=7, color=C_SLATE_LINE, ha='center', va='center')
    ax.plot([30, 267], [189, 189], color=C_GRID_MAJOR, lw=0.8)

    ax.plot([148.5, 148.5], [margin + 2, 189], color=C_GRID_MAJOR, lw=1.2, ls="--")
    ax.text(148.5, 105, "DUAL ZONE DIVIDER", fontsize=6, color=C_SLATE_LINE, ha='center', va='center', rotation=90)

    # LEFT HALF: FRONT 120° OPTICS
    f_cam_x, f_cam_y = 74.25, 28.0
    ax.text(f_cam_x, 184, "【LEFT ZONE: 前鏡頭 120° 視角區】", fontsize=8, fontweight='bold', color=C_CYAN_ACCENT, ha='center')

    f_wedge = patches.Wedge((f_cam_x, f_cam_y), 135, 30, 150, width=115,
                            facecolor=FILL_SAFE, edgecolor=C_CYAN_ACCENT, lw=1.0, ls="-", alpha=0.35)
    ax.add_patch(f_wedge)

    f_crit = patches.Wedge((f_cam_x, f_cam_y), 55, 30, 150,
                           facecolor=FILL_CRITICAL, edgecolor=C_RED_ALERT, lw=1.0, ls="-", alpha=0.45)
    ax.add_patch(f_crit)

    for deg in [-50, -25, 0, 25, 50]:
        math_deg = 90.0 - deg
        rx = f_cam_x + 135 * math.cos(math.radians(math_deg))
        ry = f_cam_y + 135 * math.sin(math.radians(math_deg))
        ax.plot([f_cam_x, rx], [f_cam_y, ry], color=C_SLATE_LINE if deg != 0 else C_RED_ALERT,
                lw=1.5 if deg == 0 else 0.8, ls="-" if deg == 0 else "--")
        ax.text(rx, ry + 2, f"{deg}°", fontsize=6, color=C_NAVY_DARK, ha='center', va='bottom')

    draw_car_top_down_silhouette(ax, f_cam_x, 115.0, heading_deg=0, length_mm=90, width_mm=40,
                                 label="TOYOTA 86", scale_tag="前鏡標準目標 (8.7cm)", is_primary=True)
    draw_camera_datum(ax, f_cam_x, f_cam_y, fov_deg=120, label="前鏡頭 (Index 2)")

    # RIGHT HALF: REAR 160° BLINDSPOT OPTICS
    r_cam_x, r_cam_y = 222.75, 28.0
    ax.text(r_cam_x, 184, "【RIGHT ZONE: 後鏡頭 160° 盲區視角】", fontsize=8, fontweight='bold', color=C_ORANGE_WARN, ha='center')

    r_wedge_bl = patches.Wedge((r_cam_x, r_cam_y), 135, 125, 165, width=100,
                               facecolor=FILL_BLINDSPOT, edgecolor=C_ORANGE_WARN, lw=1.0, ls="--", alpha=0.55)
    ax.add_patch(r_wedge_bl)
    r_wedge_br = patches.Wedge((r_cam_x, r_cam_y), 135, 15, 55, width=100,
                               facecolor=FILL_BLINDSPOT, edgecolor=C_ORANGE_WARN, lw=1.0, ls="--", alpha=0.55)
    ax.add_patch(r_wedge_br)

    r_crit = patches.Wedge((r_cam_x, r_cam_y), 50, 10, 170,
                           facecolor=FILL_CRITICAL, edgecolor=C_RED_ALERT, lw=1.0, ls="-", alpha=0.45)
    ax.add_patch(r_crit)

    for deg in [-70, -45, 0, 45, 70]:
        math_deg = 90.0 - deg
        rx = r_cam_x + 135 * math.cos(math.radians(math_deg))
        ry = r_cam_y + 135 * math.sin(math.radians(math_deg))
        ax.plot([r_cam_x, rx], [r_cam_y, ry], color=C_SLATE_LINE if deg != 0 else C_RED_ALERT,
                lw=1.5 if deg == 0 else 0.8, ls="-" if deg == 0 else "--")
        ax.text(rx, ry + 2, f"{deg}°", fontsize=6, color=C_NAVY_DARK, ha='center', va='bottom')

    rb_x = r_cam_x + 95 * math.sin(math.radians(45))
    rb_y = r_cam_y + 95 * math.cos(math.radians(45))
    draw_car_top_down_silhouette(ax, rb_x, rb_y, heading_deg=15, length_mm=90, width_mm=40,
                                 label="BLINDSPOT CAR", scale_tag="右盲區超車位", is_primary=False)
    draw_camera_datum(ax, r_cam_x, r_cam_y, fov_deg=160, label="後鏡頭 (Index 1)")

    draw_scale_calibration_ruler(ax, 98.5, 14, length_mm=100)

    out_pdf = os.path.join(OUTPUT_DIR, "VISOR_Dual_Combined_Mat.pdf")
    out_png = os.path.join(OUTPUT_DIR, "VISOR_Dual_Combined_Mat.png")
    fig.savefig(out_pdf, format="pdf", dpi=300)
    fig.savefig(out_png, format="png", dpi=300)
    if pdf is not None:
        pdf.savefig(fig)
    plt.close(fig)
    print(f"[+] Generated: {out_pdf}")
    print(f"[+] Generated: {out_png}")
    return out_pdf, out_png


def create_all_in_one_pack():
    """
    Bundles all 5 sheets into a unified multi-page vector PDF for convenient 1-click printing.
    """
    pack_pdf_path = os.path.join(OUTPUT_DIR, "VISOR_A4_Calibration_Pack.pdf")
    print(f"[*] Compiling comprehensive 5-page calibration pack: {pack_pdf_path}...")

    with PdfPages(pack_pdf_path) as pdf:
        # Page 1: Overhead Bird's-Eye View (Portrait - 210x297mm)
        create_overhead_birdeye_portrait(pdf=pdf)
        # Page 2: Overhead Bird's-Eye View (Landscape - 297x210mm)
        create_overhead_birdeye_landscape(pdf=pdf)
        # Page 3: Front 120° Depth (Portrait - 210x297mm)
        create_front_depth_mat(pdf=pdf)
        # Page 4: Rear 160° Blindspot (Landscape - 297x210mm)
        create_rear_blindspot_mat(pdf=pdf)
        # Page 5: Dual Combined Arena (Landscape - 297x210mm)
        create_dual_combined_mat(pdf=pdf)

    print(f"[+] Successfully generated all A4 calibration files in: {OUTPUT_DIR}")


if __name__ == "__main__":
    create_all_in_one_pack()
