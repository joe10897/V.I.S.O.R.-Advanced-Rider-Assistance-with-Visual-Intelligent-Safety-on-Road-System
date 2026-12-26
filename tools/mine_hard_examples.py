#!/usr/bin/env python3
"""
V.I.S.O.R. Hard Example Mining & Naturalistic Riding Analytics Tool
==================================================================
實作《V.I.S.O.R. Real-World Naturalistic Riding Validation Study》核心資料管線：
1. Stage A (Regular 1 FPS Sampling)：自連續 20Hz 路測 CSV 精煉每秒 1 幀候選樣本，消除時序高度冗餘。
2. Stage B (Hard Example Mining)：標記並挖掘低信心度 (<0.35)、高傾角 (|Roll| > 10°)、警報觸發、夜間與雨天困難樣本，
   依 30% Random + 50% Hard + 20% Rare 配額輸出微調清單 (`mining_manifest.json`)。
3. 量化分析：計算 Operational TrafficDensity 與 P33/P66 分位數，以及山道 IMU 傾角分箱 (`0-5°`, `5-10°`, `10-15°`, `>15°`) 分析。
4. Ride-level Split (`--split-rides`)：嚴格以「整趟騎乘 (Ride)」為單位切分 60% Train / 20% Val / 20% Test，杜絕 Temporal Leakage。
"""

import argparse
import csv
import json
import math
import os
import random
import sys
import time
from typing import Any, Dict, List, Optional

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        if val is None or val == "":
            return default
        return int(float(val))
    except (TypeError, ValueError):
        return default


def _percentile(sorted_vals: List[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def load_ride_csv(csv_path: str) -> Dict[str, Any]:
    """讀取單筆 trip CSV 及其搭配的 _meta.json（向下相容 26 欄舊版與 48 欄新版）"""
    ride_id = os.path.splitext(os.path.basename(csv_path))[0]
    meta_path = os.path.join(os.path.dirname(csv_path), f"{ride_id}_meta.json")
    meta: Dict[str, Any] = {}
    if os.path.exists(meta_path):
        try:
            with open(meta_path, "r", encoding="utf-8") as mf:
                meta = json.load(mf)
        except Exception:
            meta = {}

    rows: List[Dict[str, Any]] = []
    with open(csv_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for idx, raw in enumerate(reader):
            ts = _safe_float(raw.get("timestamp"))
            elapsed = _safe_float(raw.get("elapsed_sec"), float(idx) * 0.05)
            roll = _safe_float(raw.get("roll"), _safe_float(raw.get("tilt_deg")))
            conf = _safe_float(raw.get("confidence"))
            dets = _safe_int(raw.get("detections_count"))
            fps = _safe_float(raw.get("fps"))
            lat_ms = _safe_float(raw.get("inference_latency_ms"), (1000.0 / fps if fps > 0 else 0.0))
            alert_lvl = str(raw.get("alert_level", "none")).lower()
            alert_trig = _safe_int(raw.get("alert_triggered"), 1 if alert_lvl in ("danger", "warning", "critical") else 0)
            weather = str(raw.get("weather") or meta.get("weather") or "W0")
            illum = str(raw.get("illumination") or meta.get("illumination") or "Daylight")
            route_id = str(raw.get("route_id") or meta.get("route_id") or "R1")
            road_type = str(raw.get("road_type") or meta.get("road_type") or "都會幹道")
            time_slot = str(raw.get("time_slot") or meta.get("time_slot") or "T3")
            hard_flag = _safe_int(raw.get("hard_example_flag"))

            rows.append({
                "ride_id": str(raw.get("ride_id") or ride_id),
                "route_id": route_id,
                "road_type": road_type,
                "weather": weather,
                "illumination": illum,
                "time_slot": time_slot,
                "timestamp": ts,
                "elapsed_sec": elapsed,
                "speed_kmh": _safe_float(raw.get("speed_kmh")),
                "roll": roll,
                "pitch": _safe_float(raw.get("pitch")),
                "yaw": _safe_float(raw.get("yaw"), _safe_float(raw.get("heading"))),
                "front_frame_id": _safe_int(raw.get("front_frame_id"), idx + 1),
                "rear_frame_id": _safe_int(raw.get("rear_frame_id"), idx + 1),
                "detected_class": str(raw.get("detected_class") or raw.get("threat_class") or ""),
                "confidence": conf,
                "detections_count": dets,
                "fps": fps,
                "inference_latency_ms": lat_ms,
                "cpu_temp": _safe_float(raw.get("cpu_temp")),
                "alert_level": alert_lvl,
                "alert_triggered": alert_trig,
                "hard_example_flag": hard_flag,
            })

    return {"ride_id": ride_id, "csv_path": csv_path, "meta": meta, "rows": rows}


def sample_regular_1fps(rows: List[Dict[str, Any]], sample_fps: float = 1.0) -> List[Dict[str, Any]]:
    """Stage A：依時間間隔 (預設 1.0 秒 / 1 FPS) 抽取候選幀，去除連續重複冗餘"""
    if not rows:
        return []
    interval = 1.0 / max(0.1, sample_fps)
    sampled: List[Dict[str, Any]] = []
    seen_buckets = set()
    for row in rows:
        bucket = int(math.floor(row["elapsed_sec"] / interval))
        if bucket not in seen_buckets:
            seen_buckets.add(bucket)
            sampled.append(row)
    return sampled


def classify_candidate(row: Dict[str, Any]) -> Dict[str, Any]:
    """Stage B：判定單一候選幀屬於 random / hard / rare，並標註觸發原因標籤"""
    reasons: List[str] = []
    conf = row["confidence"]
    abs_roll = abs(row["roll"])
    weather = row["weather"]
    illum = row["illumination"]

    if row["hard_example_flag"] == 1:
        reasons.append("flagged")
    if 0.0 < conf < 0.35:
        reasons.append("low_confidence")
    if abs_roll > 10.0:
        reasons.append("high_lean_angle")
    if row["alert_triggered"] == 1 or row["alert_level"] in ("danger", "warning", "critical"):
        reasons.append("alert_triggered")
    if weather in ("W2", "W3", "W4"):
        reasons.append(f"rain_{weather}")
    if illum in ("Night", "Dusk", "Backlight"):
        reasons.append(f"illum_{illum.lower()}")

    is_rare = (
        weather in ("W2", "W3", "W4")
        or illum in ("Night", "Dusk", "Backlight")
        or abs_roll > 15.0
    )
    is_hard = (
        (0.0 < conf < 0.35)
        or abs_roll > 10.0
        or row["alert_triggered"] == 1
        or row["hard_example_flag"] == 1
    )

    if is_rare and not (0.0 < conf < 0.35 or row["alert_triggered"] == 1):
        category = "rare"
    elif is_hard:
        category = "hard"
    elif is_rare:
        category = "rare"
    else:
        category = "random"

    return {
        "ride_id": row["ride_id"],
        "route_id": row["route_id"],
        "road_type": row["road_type"],
        "time_slot": row["time_slot"],
        "weather": weather,
        "illumination": illum,
        "timestamp": row["timestamp"],
        "elapsed_sec": row["elapsed_sec"],
        "front_frame_id": row["front_frame_id"],
        "rear_frame_id": row["rear_frame_id"],
        "detected_class": row["detected_class"],
        "confidence": row["confidence"],
        "roll_deg": row["roll"],
        "detections_count": row["detections_count"],
        "alert_triggered": row["alert_triggered"],
        "category": category,
        "reasons": reasons,
    }


def compute_lean_angle_buckets(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """依照 PDF 第 4 頁將 IMU |Roll| 切分 4 個傾角分箱，分析偵測表現"""
    buckets_def = [
        ("0-5", 0.0, 5.0),
        ("5-10", 5.0, 10.0),
        ("10-15", 10.0, 15.0),
        (">15", 15.0, 999.0),
    ]
    raw_groups: Dict[str, List[Dict[str, Any]]] = {name: [] for name, _, _ in buckets_def}
    for r in rows:
        ar = abs(r["roll"])
        for name, lo, hi in buckets_def:
            if (name == ">15" and ar >= lo) or (name != ">15" and lo <= ar < hi):
                raw_groups[name].append(r)
                break

    summary: Dict[str, Dict[str, Any]] = {}
    for name, grp in raw_groups.items():
        if not grp:
            summary[name] = {
                "samples": 0,
                "avg_detections": 0.0,
                "avg_confidence": 0.0,
                "low_conf_ratio": 0.0,
                "avg_fps": 0.0,
            }
            continue
        confs = [r["confidence"] for r in grp if r["confidence"] > 0.0]
        low_confs = [c for c in confs if c < 0.35]
        fps_vals = [r["fps"] for r in grp if r["fps"] > 0.0]
        summary[name] = {
            "samples": len(grp),
            "avg_detections": round(sum(r["detections_count"] for r in grp) / len(grp), 2),
            "avg_confidence": round(sum(confs) / len(confs), 3) if confs else 0.0,
            "low_conf_ratio": round(len(low_confs) / len(confs), 3) if confs else 0.0,
            "avg_fps": round(sum(fps_vals) / len(fps_vals), 1) if fps_vals else 0.0,
        }
    return summary


def split_rides_by_session(
    ride_ids: List[str],
    ride_routes: Dict[str, str],
    holdout_route: Optional[str] = None,
    seed: int = 42,
) -> Dict[str, str]:
    """嚴格以整趟騎乘 (Ride) 為單元切分 Train 60% / Val 20% / Test 20%，絕不切割單趟影格"""
    rng = random.Random(seed)
    assignments: Dict[str, str] = {}
    remaining: List[str] = []

    for rid in ride_ids:
        if holdout_route and ride_routes.get(rid) == holdout_route:
            assignments[rid] = "test"
        else:
            remaining.append(rid)

    rng.shuffle(remaining)
    n = len(remaining)
    if n == 0:
        return assignments
    if n == 1:
        assignments[remaining[0]] = "train"
        return assignments
    if n == 2:
        assignments[remaining[0]] = "train"
        assignments[remaining[1]] = "test" if not holdout_route else "val"
        return assignments

    n_train = max(1, int(round(n * 0.6)))
    n_val = max(1, int(round(n * 0.2)))
    if n_train + n_val >= n and not holdout_route:
        n_train = max(1, n - 2)
        n_val = 1

    for idx, rid in enumerate(remaining):
        if idx < n_train:
            assignments[rid] = "train"
        elif idx < n_train + n_val:
            assignments[rid] = "val"
        else:
            assignments[rid] = "test"
    return assignments


def select_mining_quota(
    candidates: List[Dict[str, Any]],
    target_count: int,
    seed: int = 42,
) -> List[Dict[str, Any]]:
    """依 PDF 第 9 頁配比選取微調樣本：30% Random + 50% Hard + 20% Rare"""
    if not candidates:
        return []
    rng = random.Random(seed)
    limit = min(target_count, len(candidates)) if target_count > 0 else len(candidates)

    pools = {
        "random": [c for c in candidates if c["category"] == "random"],
        "hard": [c for c in candidates if c["category"] == "hard"],
        "rare": [c for c in candidates if c["category"] == "rare"],
    }
    for key in pools:
        rng.shuffle(pools[key])

    q_hard = int(round(limit * 0.50))
    q_random = int(round(limit * 0.30))
    q_rare = max(0, limit - q_hard - q_random)

    selected: List[Dict[str, Any]] = []
    take_hard = pools["hard"][:q_hard]
    take_random = pools["random"][:q_random]
    take_rare = pools["rare"][:q_rare]
    selected.extend(take_hard)
    selected.extend(take_random)
    selected.extend(take_rare)

    # 若某些類別不足配額，優先自 hard -> rare -> random 遞補，維持高資訊量
    if len(selected) < limit:
        used_keys = {(s["ride_id"], s["elapsed_sec"], s["front_frame_id"]) for s in selected}
        leftovers = pools["hard"][len(take_hard):] + pools["rare"][len(take_rare):] + pools["random"][len(take_random):]
        for item in leftovers:
            key = (item["ride_id"], item["elapsed_sec"], item["front_frame_id"])
            if key not in used_keys:
                selected.append(item)
                used_keys.add(key)
            if len(selected) >= limit:
                break

    return selected


def run_pipeline(
    csv_files: List[str],
    output_path: str,
    sample_fps: float = 1.0,
    target_count: int = 500,
    do_split: bool = False,
    holdout_route: Optional[str] = None,
    seed: int = 42,
) -> Dict[str, Any]:
    all_rows: List[Dict[str, Any]] = []
    candidates_1fps: List[Dict[str, Any]] = []
    ride_densities: List[float] = []
    ride_summaries: List[Dict[str, Any]] = []
    ride_routes: Dict[str, str] = {}

    for csv_path in sorted(csv_files):
        parsed = load_ride_csv(csv_path)
        rows = parsed["rows"]
        if not rows:
            continue
        rid = parsed["ride_id"]
        meta = parsed["meta"]
        all_rows.extend(rows)

        avg_det = round(sum(r["detections_count"] for r in rows) / len(rows), 2)
        ride_densities.append(avg_det)
        route_id = meta.get("route_id") or rows[0]["route_id"]
        ride_routes[rid] = route_id

        sampled = sample_regular_1fps(rows, sample_fps=sample_fps)
        classified = [classify_candidate(r) for r in sampled]
        candidates_1fps.extend(classified)

        ride_summaries.append({
            "ride_id": rid,
            "csv_file": os.path.basename(csv_path),
            "route_id": route_id,
            "road_type": meta.get("road_type") or rows[0]["road_type"],
            "time_slot": meta.get("time_slot") or rows[0]["time_slot"],
            "weather": meta.get("weather") or rows[0]["weather"],
            "illumination": meta.get("illumination") or rows[0]["illumination"],
            "raw_records": len(rows),
            "sampled_1fps": len(sampled),
            "traffic_density": avg_det,
            "hard_candidates": sum(1 for c in classified if c["category"] == "hard"),
            "rare_candidates": sum(1 for c in classified if c["category"] == "rare"),
        })

    sorted_dens = sorted(ride_densities)
    p33 = round(_percentile(sorted_dens, 33.0), 2)
    p66 = round(_percentile(sorted_dens, 66.0), 2)

    for rs in ride_summaries:
        d = rs["traffic_density"]
        rs["traffic_level_fixed"] = "Low" if d < 5.0 else ("Medium" if d <= 15.0 else "High")
        rs["traffic_level_empirical"] = "Low" if d < p33 else ("Medium" if d <= p66 else "High")

    ride_splits: Dict[str, str] = {}
    if do_split and ride_summaries:
        ride_splits = split_rides_by_session(
            [rs["ride_id"] for rs in ride_summaries],
            ride_routes,
            holdout_route=holdout_route,
            seed=seed,
        )
        for rs in ride_summaries:
            rs["split_group"] = ride_splits.get(rs["ride_id"], "train")

    # 若啟用 split，僅從 train 集合中抽取微調困難樣本，避免驗證與測試集資料外洩
    mining_pool = (
        [c for c in candidates_1fps if ride_splits.get(c["ride_id"], "train") == "train"]
        if do_split and ride_splits
        else candidates_1fps
    )
    selected_samples = select_mining_quota(mining_pool, target_count=target_count, seed=seed)

    manifest = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "config": {
            "sample_fps": sample_fps,
            "target_count": target_count,
            "split_by_ride": do_split,
            "holdout_route": holdout_route,
            "quota_formula": "30% random + 50% hard + 20% rare",
        },
        "overview": {
            "total_rides": len(ride_summaries),
            "total_raw_rows": len(all_rows),
            "candidate_1fps_count": len(candidates_1fps),
            "selected_count": len(selected_samples),
            "selected_breakdown": {
                "random": sum(1 for s in selected_samples if s["category"] == "random"),
                "hard": sum(1 for s in selected_samples if s["category"] == "hard"),
                "rare": sum(1 for s in selected_samples if s["category"] == "rare"),
            },
        },
        "traffic_density_percentiles": {
            "p33": p33,
            "p66": p66,
            "rule": "Low < P33, Medium = P33-P66, High > P66",
        },
        "lean_angle_analysis": compute_lean_angle_buckets(all_rows),
        "rides": ride_summaries,
        "selected_samples": selected_samples,
    }

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as out_f:
        json.dump(manifest, out_f, ensure_ascii=False, indent=2)

    return manifest


def main():
    parser = argparse.ArgumentParser(description="V.I.S.O.R. Hard Example Mining & 5D Riding Study Pipeline")
    parser.add_argument("--trips-dir", default="trips", help="Directory containing trip_*.csv files")
    parser.add_argument("--input", default=None, help="Optional single CSV file path")
    parser.add_argument("--output", default="mining_manifest.json", help="Output JSON manifest path")
    parser.add_argument("--fps", type=float, default=1.0, help="Stage A regular sampling FPS (default: 1.0)")
    parser.add_argument("--target-count", type=int, default=500, help="Target fine-tuning sample quota")
    parser.add_argument("--split-rides", action="store_true", help="Enable strict Ride-level 60/20/20 Train/Val/Test split")
    parser.add_argument("--holdout-route", default=None, help="Optional Route ID (e.g. R2) forced entirely into test split")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility")
    args = parser.parse_args()

    csv_files: List[str] = []
    if args.input:
        if not os.path.exists(args.input):
            print(f"[ERROR] 找不到輸入檔案: {args.input}")
            sys.exit(1)
        csv_files = [args.input]
    else:
        if not os.path.isdir(args.trips_dir):
            print(f"[ERROR] 找不到路測目錄: {args.trips_dir}")
            sys.exit(1)
        for fn in os.listdir(args.trips_dir):
            if fn.endswith(".csv"):
                csv_files.append(os.path.join(args.trips_dir, fn))

    if not csv_files:
        print(f"[WARN] 未找到任何 CSV 路測檔。")
        sys.exit(0)

    manifest = run_pipeline(
        csv_files=csv_files,
        output_path=args.output,
        sample_fps=args.fps,
        target_count=args.target_count,
        do_split=args.split_rides,
        holdout_route=args.holdout_route,
        seed=args.seed,
    )
    ov = manifest["overview"]
    print("============================================================")
    print("  V.I.S.O.R. Naturalistic Riding Hard Example Mining Complete")
    print("============================================================")
    print(f"  Rides Processed : {ov['total_rides']} ({ov['total_raw_rows']} raw rows)")
    print(f"  1 FPS Candidates: {ov['candidate_1fps_count']}")
    print(f"  Selected Quota  : {ov['selected_count']} -> {ov['selected_breakdown']}")
    print(f"  Traffic P33/P66 : {manifest['traffic_density_percentiles']['p33']} / {manifest['traffic_density_percentiles']['p66']}")
    print(f"  Output Manifest : {os.path.abspath(args.output)}")


if __name__ == "__main__":
    main()
