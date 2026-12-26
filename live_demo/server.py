# -*- coding: utf-8 -*-
"""
V.I.S.O.R. Live Tactical Command Center - Server
High-Performance Dual-Camera Live Streaming & Real-Time AI Telemetry Engine.
Completely isolated in live_demo/ directory to ensure zero impact on main system.
Features:
- Live dynamic model switching: YOLO26n Ensemble / COCO / TW Titan / YOLO11n Baseline
- Dynamic sensitivity & confidence threshold selection (0.12 / 0.16 / 0.22 / 0.30)
- High-recall tabletop model-car detection + Stage 1 Pedestrian Offload (visualized safely without false alarms)
- Hardware MJPG DirectShow capture with decoupled grabber & inference threads
Strictly NO emojis.
"""

import os
import sys
import time
import json
import math
import threading
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
import cv2
import numpy as np

try:
    import onnxruntime as ort
except ImportError:
    ort = None

# Base directories (read-only references to models and sample videos)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(BASE_DIR, "models")
SAMPLE_VIDEOS_DIR = os.path.join(BASE_DIR, "sample_videos")
HTML_PATH = os.path.join(BASE_DIR, "live_demo", "index.html")
CALIBRATION_DIR = os.path.join(BASE_DIR, "live_demo", "calibration")

LOGO_PATH = os.path.join(BASE_DIR, "www", "img", "logo.png")
if not os.path.exists(LOGO_PATH):
    LOGO_PATH = os.path.join(BASE_DIR, "presentation", "logo.png")

TW_MODEL_PATH = os.path.join(MODELS_DIR, "yolo26n_tw_titan.onnx")
if not os.path.exists(TW_MODEL_PATH):
    alt = os.path.join(BASE_DIR, "YOLOv26_DEMO", "models", "yolo26n_tw_titan.onnx")
    if os.path.exists(alt):
        TW_MODEL_PATH = alt

COCO_MODEL_PATH = os.path.join(MODELS_DIR, "yolo26n_coco.onnx")
YOLO11_MODEL_PATH = os.path.join(MODELS_DIR, "yolo11n.onnx")

DEFAULT_FRONT_VIDEO = os.path.join(SAMPLE_VIDEOS_DIR, "f0ace550-ad5d-424a-8c45-6999318bcd10.mp4")
DEFAULT_REAR_VIDEO = os.path.join(SAMPLE_VIDEOS_DIR, "crush_2.mp4")


# =============================================================
# Multi-Model AI Engine Manager
# =============================================================
class YOLOInferenceEngine:
    TW_CLASS_NAMES = {
        0: "pedestrian",
        1: "scooter",
        2: "car",
        3: "bicycle",
        4: "truck"
    }

    COCO_TO_VISOR = {
        0: "pedestrian",  # person
        1: "bicycle",     # bicycle
        2: "car",         # car / scale model car / sports car
        3: "scooter",     # motorcycle
        5: "truck",       # bus
        7: "truck"        # truck
    }

    def __init__(self, imgsz=(288, 384), is_rear=False):
        self.input_h, self.input_w = imgsz
        self.is_rear = is_rear
        self.model_choice = "yolo26n_tw_titan"
        self.conf_thresh = 0.16

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        opts.inter_op_num_threads = 1
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        opts.add_session_config_entry("session.inter_op.allow_spinning", "0")
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        # 1. Taiwan Road Fine-Tuned Model (YOLO26n TW)
        self.tw_sess = None
        self.tw_inp = None
        if os.path.exists(TW_MODEL_PATH):
            try:
                self.tw_sess = ort.InferenceSession(TW_MODEL_PATH, sess_options=opts, providers=['CPUExecutionProvider'])
                self.tw_inp = self.tw_sess.get_inputs()[0].name
            except Exception as e:
                print(f"[Engine] TW model load error: {e}")

        # 2. General COCO Pretrained Model (YOLO26n COCO - excellent for indoor model cars)
        self.coco_sess = None
        self.coco_inp = None
        if os.path.exists(COCO_MODEL_PATH):
            try:
                self.coco_sess = ort.InferenceSession(COCO_MODEL_PATH, sess_options=opts, providers=['CPUExecutionProvider'])
                self.coco_inp = self.coco_sess.get_inputs()[0].name
            except Exception as e:
                print(f"[Engine] COCO model load error: {e}")

        # 3. Baseline Model (YOLO11n Baseline)
        self.yolo11_sess = None
        self.yolo11_inp = None
        if os.path.exists(YOLO11_MODEL_PATH):
            try:
                self.yolo11_sess = ort.InferenceSession(YOLO11_MODEL_PATH, sess_options=opts, providers=['CPUExecutionProvider'])
                self.yolo11_inp = self.yolo11_sess.get_inputs()[0].name
            except Exception as e:
                print(f"[Engine] YOLO11 model load error: {e}")

        tag = "Rear-160" if is_rear else "Front-120"
        print(f"[YOLOEngine-{tag}] Ready (TW={self.tw_sess is not None}, COCO={self.coco_sess is not None}, YOLO11={self.yolo11_sess is not None})")

    def set_model(self, model_choice):
        valid = ["yolo26n_tw_titan", "tw", "ensemble", "yolo26n_coco", "coco", "yolo11n", "yolo11"]
        if model_choice in valid:
            if model_choice in ("tw", "yolo26n_tw_titan"):
                self.model_choice = "yolo26n_tw_titan"
            elif model_choice in ("coco", "yolo26n_coco"):
                self.model_choice = "yolo26n_coco"
            elif model_choice in ("yolo11", "yolo11n"):
                self.model_choice = "yolo11n"
            else:
                self.model_choice = "ensemble"

    def set_conf_thresh(self, conf_val):
        try:
            val = float(conf_val)
            self.conf_thresh = max(0.08, min(0.60, val))
        except (ValueError, TypeError):
            pass

    def _prepare_blob(self, img_bgr):
        resized = cv2.resize(img_bgr, (self.input_w, self.input_h), interpolation=cv2.INTER_LINEAR)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        blob = rgb.transpose(2, 0, 1).astype(np.float32) / 255.0
        return np.expand_dims(blob, axis=0)

    def _infer_tw(self, blob, scale_x, scale_y, conf_thresh):
        """Inference for YOLO26n TW model [1, 9, 2268]."""
        if self.tw_sess is None:
            return [], [], []
        preds = self.tw_sess.run(None, {self.tw_inp: blob})[0][0].T
        boxes = preds[:, :4]
        scores = preds[:, 4:]
        cids = np.argmax(scores, axis=1)
        confs = np.max(scores, axis=1)

        mask = confs >= conf_thresh
        if not np.any(mask):
            return [], [], []

        b_m = boxes[mask]
        c_m = confs[mask]
        id_m = cids[mask]

        cx, cy, bw, bh = b_m[:, 0], b_m[:, 1], b_m[:, 2], b_m[:, 3]
        x1 = (cx - bw * 0.5) * scale_x
        y1 = (cy - bh * 0.5) * scale_y
        w_s = bw * scale_x
        h_s = bh * scale_y

        res_boxes = []
        res_confs = []
        res_classes = []
        for i in range(len(c_m)):
            res_boxes.append([float(x1[i]), float(y1[i]), float(w_s[i]), float(h_s[i])])
            res_confs.append(float(c_m[i]))
            res_classes.append(self.TW_CLASS_NAMES.get(int(id_m[i]), "car"))
        return res_boxes, res_confs, res_classes

    def _infer_coco(self, blob, scale_x, scale_y, conf_thresh):
        """Inference for YOLO26n COCO end-to-end NMS model [1, 300, 6]."""
        if self.coco_sess is None:
            return [], [], []
        coco_preds = self.coco_sess.run(None, {self.coco_inp: blob})[0][0]
        res_boxes = []
        res_confs = []
        res_classes = []
        for det in coco_preds:
            conf = float(det[4])
            if conf < conf_thresh:
                continue
            cid = int(det[5])
            if cid not in self.COCO_TO_VISOR:
                continue
            x1 = float(det[0]) * scale_x
            y1 = float(det[1]) * scale_y
            x2 = float(det[2]) * scale_x
            y2 = float(det[3]) * scale_y
            bw = max(1.0, x2 - x1)
            bh = max(1.0, y2 - y1)
            res_boxes.append([x1, y1, bw, bh])
            res_confs.append(conf)
            res_classes.append(self.COCO_TO_VISOR[cid])
        return res_boxes, res_confs, res_classes

    def _infer_yolo11(self, blob, scale_x, scale_y, conf_thresh):
        """Inference for YOLO11n Baseline model [1, 84, 2268]."""
        if self.yolo11_sess is None:
            return [], [], []
        preds = self.yolo11_sess.run(None, {self.yolo11_inp: blob})[0][0].T
        boxes = preds[:, :4]
        scores = preds[:, 4:]
        cids = np.argmax(scores, axis=1)
        confs = np.max(scores, axis=1)

        mask = confs >= conf_thresh
        if not np.any(mask):
            return [], [], []

        b_m = boxes[mask]
        c_m = confs[mask]
        id_m = cids[mask]

        cx, cy, bw, bh = b_m[:, 0], b_m[:, 1], b_m[:, 2], b_m[:, 3]
        x1 = (cx - bw * 0.5) * scale_x
        y1 = (cy - bh * 0.5) * scale_y
        w_s = bw * scale_x
        h_s = bh * scale_y

        res_boxes = []
        res_confs = []
        res_classes = []
        for i in range(len(c_m)):
            cid = int(id_m[i])
            if cid not in self.COCO_TO_VISOR:
                continue
            res_boxes.append([float(x1[i]), float(y1[i]), float(w_s[i]), float(h_s[i])])
            res_confs.append(float(c_m[i]))
            res_classes.append(self.COCO_TO_VISOR[cid])
        return res_boxes, res_confs, res_classes

    def infer(self, frame, is_sim=False):
        h, w = frame.shape[:2]
        blob = self._prepare_blob(frame)
        scale_x = w / float(self.input_w)
        scale_y = h / float(self.input_h)

        eff_conf = self.conf_thresh
        choice = self.model_choice

        all_boxes = []
        all_confs = []
        all_classes = []

        if choice in ("tw", "yolo26n_tw_titan"):
            b, c, cl = self._infer_tw(blob, scale_x, scale_y, eff_conf)
            all_boxes.extend(b)
            all_confs.extend(c)
            all_classes.extend(cl)

        elif choice in ("coco", "yolo26n_coco"):
            b, c, cl = self._infer_coco(blob, scale_x, scale_y, eff_conf)
            all_boxes.extend(b)
            all_confs.extend(c)
            all_classes.extend(cl)

        elif choice in ("yolo11", "yolo11n"):
            b, c, cl = self._infer_yolo11(blob, scale_x, scale_y, eff_conf)
            all_boxes.extend(b)
            all_confs.extend(c)
            all_classes.extend(cl)

        else: # ensemble
            b_tw, c_tw, cls_tw = self._infer_tw(blob, scale_x, scale_y, eff_conf)
            b_co, c_co, cls_co = self._infer_coco(blob, scale_x, scale_y, eff_conf)
            all_boxes.extend(b_tw)
            all_confs.extend(c_tw)
            all_classes.extend(cls_tw)
            all_boxes.extend(b_co)
            all_confs.extend(c_co)
            all_classes.extend(cls_co)

        if not all_boxes:
            return []

        # Unified NMS suppresses duplicate overlaps between models
        indices = cv2.dnn.NMSBoxes(all_boxes, all_confs, eff_conf, 0.45)
        results = []
        if len(indices) > 0:
            for idx in indices.flatten():
                bx, by, bw, bh = all_boxes[idx]
                # Filter out microscopic noise (<12px) or full-screen backgrounds (>88% of screen)
                if bw < 12 or bh < 10:
                    continue
                if bw > w * 0.88 and bh > h * 0.88:
                    continue

                bx1 = float(max(0, bx))
                by1 = float(max(0, by))
                bx2 = float(min(w, bx + bw))
                by2 = float(min(h, by + bh))
                results.append({
                    "bbox": [round(bx1, 1), round(by1, 1), round(bx2, 1), round(by2, 1)],
                    "class": all_classes[idx],
                    "conf": round(float(all_confs[idx]), 2)
                })
        return results


# =============================================================
# Four-Stage Sentinel Threat & High-Sensitivity Tracking Engine
# =============================================================
class SentinelEngine:
    WIDTH_PRIORS = {
        "car": 1.8,
        "truck": 2.4,
        "scooter": 0.85,
        "bicycle": 0.75,
        "pedestrian": 0.55
    }

    def __init__(self, is_rear=False):
        self.is_rear = is_rear
        self.tracks = {}
        self.next_id = 1
        # Focal length mapped for both outdoor street and tabletop scale models
        self.focal_length = 240.0 if is_rear else 320.0

    def _compute_sensitive_angle(self, norm_x):
        raw_offset = (norm_x - 0.5) * 2.0
        boosted = math.copysign((abs(raw_offset) ** 0.72) * 1.42, raw_offset)
        boosted = max(-1.0, min(1.0, boosted))

        if not self.is_rear:
            return round(boosted * 82.0, 1)
        else:
            return round(180.0 - boosted * 82.0, 1)

    def update(self, detections, frame_w, frame_h):
        cur_time = time.perf_counter()
        ped_offloaded_count = 0
        matched_track_ids = set()

        for det in detections:
            cls = det["class"]
            if cls == "pedestrian":
                ped_offloaded_count += 1

            bx1, by1, bx2, by2 = det["bbox"]
            bw = max(1.0, bx2 - bx1)
            bh = max(1.0, by2 - by1)
            cx = (bx1 + bx2) * 0.5
            cy = (by1 + by2) * 0.5
            norm_x = cx / float(frame_w)

            w_real = self.WIDTH_PRIORS.get(cls, 1.8)
            raw_dist = max(0.6, min(16.0, (w_real * self.focal_length) / bw))

            # Match with existing active tracks
            best_id = None
            best_dist = 120.0
            for tid, tdata in self.tracks.items():
                if tid in matched_track_ids:
                    continue
                tcx, tcy = tdata["center"]
                dist_px = math.hypot(cx - tcx, cy - tcy)
                if dist_px < best_dist:
                    best_dist = dist_px
                    best_id = tid

            if best_id is None:
                best_id = self.next_id
                self.next_id += 1
                self.tracks[best_id] = {
                    "bbox": [bx1, by1, bx2, by2],
                    "distance": raw_dist,
                    "ema_dist": raw_dist,
                    "ema_norm_x": norm_x,
                    "norm_vx": 0.0,
                    "last_time": cur_time,
                    "last_seen": cur_time,
                    "v_rel": 0.0,
                    "level": "SAFE",
                    "hits": 1,
                    "hold": 0,
                    "center": (cx, cy),
                    "cls": cls,
                    "conf": det["conf"]
                }
            else:
                t = self.tracks[best_id]
                dt = max(0.012, cur_time - t["last_time"])
                t["last_time"] = cur_time
                t["last_seen"] = cur_time
                t["hits"] += 1
                t["center"] = (cx, cy)
                t["conf"] = round(0.6 * det["conf"] + 0.4 * t["conf"], 2)
                t["cls"] = cls

                pb = t["bbox"]
                t["bbox"] = [
                    0.60 * bx1 + 0.40 * pb[0],
                    0.60 * by1 + 0.40 * pb[1],
                    0.60 * bx2 + 0.40 * pb[2],
                    0.60 * by2 + 0.40 * pb[3]
                ]

                prev_nx = t["ema_norm_x"]
                t["ema_norm_x"] = 0.55 * norm_x + 0.45 * prev_nx
                t["norm_vx"] = 0.4 * ((t["ema_norm_x"] - prev_nx) / dt) + 0.6 * t["norm_vx"]

                prev_ema = t["ema_dist"]
                t["ema_dist"] = 0.40 * raw_dist + 0.60 * prev_ema

                raw_vrel = (prev_ema - t["ema_dist"]) / dt
                if raw_vrel > 0.45:
                    t["v_rel"] = 0.45 * raw_vrel + 0.55 * t["v_rel"]
                else:
                    t["v_rel"] = max(0.0, t["v_rel"] * 0.80)

            matched_track_ids.add(best_id)

        updated_targets = []
        dead_ids = []

        for tid, t in self.tracks.items():
            unseen_dt = cur_time - t["last_seen"]
            # Fast response: allow new tracks to persist across short frame dropouts
            if (t["hits"] < 2 and unseen_dt > 0.35) or unseen_dt > 0.55:
                if unseen_dt > 0.65:
                    dead_ids.append(tid)
                continue

            if tid not in matched_track_ids:
                dt_coast = max(0.016, cur_time - t["last_time"])
                t["last_time"] = cur_time
                t["ema_norm_x"] = max(0.05, min(0.95, t["ema_norm_x"] + t["norm_vx"] * dt_coast * 0.4))
                t["norm_vx"] *= 0.75
                t["v_rel"] *= 0.80

            dist_val = t["ema_dist"]
            closing_v = max(t["v_rel"], 0.05)
            ttc = dist_val / closing_v if t["v_rel"] > 0.45 else 9.9
            ttc = min(ttc, 9.9)

            nx = t["ema_norm_x"]
            zone = "CENTER"
            if nx < 0.42:
                zone = "LEFT"
            elif nx > 0.58:
                zone = "RIGHT"

            # Stage 1 Pedestrian Offload: Pedestrians are displayed safely as SAFE corridor tags
            target_level = "SAFE"
            if t["cls"] == "pedestrian":
                target_level = "SAFE"
            else:
                # Vehicles escalate according to distance & closing speed (responsive on 2nd hit)
                is_established = (t["hits"] >= 2)
                if self.is_rear:
                    if is_established and (dist_val < 2.5 or (dist_val < 3.8 and t["v_rel"] > 0.8)):
                        target_level = "CRITICAL"
                    elif is_established and dist_val < 5.2 and (zone in ["LEFT", "RIGHT"] or t["v_rel"] > 0.4):
                        target_level = "WARNING"
                    elif dist_val < 10.0:
                        target_level = "CAUTION"
                else:
                    if zone != "CENTER":
                        if is_established and dist_val < 3.0:
                            target_level = "WARNING"
                        elif dist_val < 7.0:
                            target_level = "CAUTION"
                    else:
                        if is_established and (ttc < 1.4 or dist_val < 2.5):
                            target_level = "CRITICAL"
                        elif is_established and (ttc < 2.4 or dist_val < 5.2):
                            target_level = "WARNING"
                        elif ttc < 4.0 or dist_val < 9.5:
                            target_level = "CAUTION"

            # Stage 4: Schmitt Hysteresis State Machine
            curr_level = t["level"]
            final_level = curr_level

            if self._level_rank(target_level) > self._level_rank(curr_level):
                t["hold"] += 1
                if t["hold"] >= 2 or target_level == "CRITICAL":
                    final_level = target_level
                    t["hold"] = 6
            elif self._level_rank(target_level) < self._level_rank(curr_level):
                if t["hold"] > 0:
                    t["hold"] -= 1
                    final_level = curr_level
                else:
                    final_level = target_level

            t["level"] = final_level
            angle_deg = self._compute_sensitive_angle(nx)
            sb = t["bbox"]

            updated_targets.append({
                "id": tid,
                "class": t["cls"],
                "bbox": [int(sb[0]), int(sb[1]), int(sb[2]), int(sb[3])],
                "distance": round(dist_val, 2),
                "v_rel": round(t["v_rel"], 2),
                "ttc": round(ttc, 1),
                "level": final_level,
                "zone": zone,
                "norm_x": round(nx, 3),
                "angle": angle_deg,
                "conf": t["conf"],
                "hits": t["hits"]
            })

        for tid in dead_ids:
            del self.tracks[tid]

        return updated_targets, ped_offloaded_count

    def _level_rank(self, lvl):
        ranks = {"SAFE": 0, "CAUTION": 1, "WARNING": 2, "CRITICAL": 3}
        return ranks.get(lvl, 0)


# =============================================================
# Camera Worker Pipeline (Decoupled Capture + Inference Threads)
# =============================================================
class CameraWorker:
    _open_lock = threading.Lock()

    def __init__(self, name, default_source, is_rear=False):
        self.name = name
        self.source = default_source
        self.is_rear = is_rear
        self.yolo_engine = YOLOInferenceEngine(is_rear=is_rear)
        self.sentinel = SentinelEngine(is_rear=is_rear)

        self.cap = None
        self.running = False
        self.lock = threading.Lock()
        self._need_reopen = False
        self._need_release_only = False
        self._released_event = threading.Event()

        self.raw_frame = None
        self.raw_frame_seq = 0
        self.capture_fps = 0.0

        self.current_jpeg = None
        self.fps = 0.0
        self.latency_ms = 0.0
        self.yolo_ms = 0.0
        self.mean_conf = 0.0
        self.targets = []
        self.ped_offloaded = 0
        self.threat_level = "SAFE"
        self.is_simulation = False

    def start(self):
        self.running = True
        self.cap_thread = threading.Thread(target=self._capture_loop, daemon=True)
        self.proc_thread = threading.Thread(target=self._process_loop, daemon=True)
        self.cap_thread.start()
        self.proc_thread.start()

    def set_source(self, new_source):
        with self.lock:
            self.source = new_source
            self._need_release_only = False
            self._need_reopen = True

    def request_release_and_wait(self, timeout=1.2):
        with self.lock:
            self._need_release_only = True
            self._need_reopen = False
            self._released_event.clear()
        self._released_event.wait(timeout)

    def stop(self):
        self.running = False
        try:
            if hasattr(self, "cap_thread") and self.cap_thread.is_alive():
                self.cap_thread.join(timeout=1.5)
        except Exception:
            pass

    def set_model(self, model_choice):
        self.yolo_engine.set_model(model_choice)

    def set_conf_thresh(self, conf_val):
        self.yolo_engine.set_conf_thresh(conf_val)

    def _open_capture(self):
        source = self.source
        with CameraWorker._open_lock:
            try:
                cam_idx = int(source)
                cap = None
                for attempt in range(2):
                    try:
                        if os.name == "nt":
                            cap = cv2.VideoCapture(cam_idx, cv2.CAP_DSHOW)
                        else:
                            cap = cv2.VideoCapture(cam_idx)
                    except Exception:
                        cap = None
                    if cap is not None and cap.isOpened():
                        break
                    time.sleep(0.15)

                if cap is not None and cap.isOpened():
                    mjpg_fourcc = cv2.VideoWriter_fourcc(*'MJPG')
                    for prop, val in [(cv2.CAP_PROP_FOURCC, mjpg_fourcc),
                                      (cv2.CAP_PROP_FRAME_WIDTH, 640),
                                      (cv2.CAP_PROP_FRAME_HEIGHT, 480),
                                      (cv2.CAP_PROP_FOURCC, mjpg_fourcc),
                                      (cv2.CAP_PROP_AUTO_EXPOSURE, 0.75)]:
                        try:
                            cap.set(prop, val)
                        except Exception:
                            pass

                    for _ in range(2):
                        cap.read()

                    self.is_simulation = False
                    print(f"[{self.name}] Opened USB Camera Index {cam_idx} (640x480 MJPG)")
                    time.sleep(0.20)
                    return cap
                else:
                    if cap is not None:
                        cap.release()
            except (ValueError, TypeError):
                pass
            except Exception as e:
                print(f"[{self.name}] Camera index notice: {e}")

            v_path = str(source)
            if not os.path.exists(v_path):
                v_path = DEFAULT_REAR_VIDEO if self.is_rear else DEFAULT_FRONT_VIDEO

            cap = cv2.VideoCapture(v_path)
            self.is_simulation = True
            print(f"[{self.name}] Opened Video Simulation: {os.path.basename(v_path)}")
            return cap

    def _capture_loop(self):
        prev_ts = time.perf_counter()
        cap_fps_ema = 15.0

        while self.running:
            try:
                need_open = False
                need_rel = False
                with self.lock:
                    if self._need_release_only:
                        need_rel = True
                        self._need_release_only = False
                    if self._need_reopen:
                        need_open = True
                        self._need_reopen = False

                if need_rel:
                    if self.cap is not None:
                        try:
                            self.cap.release()
                        except Exception:
                            pass
                        self.cap = None
                    self._released_event.set()
                    if not need_open:
                        time.sleep(0.03)
                        continue

                if need_open or self.cap is None or not self.cap.isOpened():
                    if self.cap is not None:
                        try:
                            self.cap.release()
                        except Exception:
                            pass
                        self.cap = None
                    self.cap = self._open_capture()
                    prev_ts = time.perf_counter()
                    time.sleep(0.1)
                    continue

                t0 = time.perf_counter()
                ret, frame = self.cap.read()
                if not ret or frame is None:
                    if self.is_simulation:
                        self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        time.sleep(0.015)
                        continue
                    else:
                        time.sleep(0.02)
                        continue

                fh, fw = frame.shape[:2]
                if fw != 640 or fh != 480:
                    frame = cv2.resize(frame, (640, 480), interpolation=cv2.INTER_LINEAR)

                now_ts = time.perf_counter()
                dt = max(0.005, now_ts - prev_ts)
                prev_ts = now_ts
                cap_fps_ema = 0.25 * min(60.0, 1.0 / dt) + 0.75 * cap_fps_ema

                with self.lock:
                    self.raw_frame = frame
                    self.raw_frame_seq += 1
                    self.capture_fps = round(cap_fps_ema, 1)

                if self.is_simulation:
                    elapsed = time.perf_counter() - t0
                    time.sleep(max(0.005, 0.033 - elapsed))
            except Exception:
                time.sleep(0.1)

        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None

    def _process_loop(self):
        last_seq = -1
        prev_proc_ts = time.perf_counter()
        proc_fps_ema = 24.0

        while self.running:
            try:
                with self.lock:
                    frame = self.raw_frame
                    seq = self.raw_frame_seq

                if frame is None or seq == last_seq:
                    time.sleep(0.008)
                    continue

                last_seq = seq
                t0 = time.perf_counter()

                # Native unwarped optical feed (NO distortion correction)
                ty0 = time.perf_counter()
                detections = self.yolo_engine.infer(frame, is_sim=self.is_simulation)
                raw_yolo_ms = (time.perf_counter() - ty0) * 1000.0

                targets, ped_off = self.sentinel.update(detections, 640, 480)
                annotated = self._draw_hud(frame, targets)

                ret, buffer = cv2.imencode('.jpg', annotated, [int(cv2.IMWRITE_JPEG_QUALITY), 84])
                t1 = time.perf_counter()
                raw_lat_ms = (t1 - t0) * 1000.0

                now_ts = time.perf_counter()
                dt = max(0.008, now_ts - prev_proc_ts)
                prev_proc_ts = now_ts
                inst_fps = min(60.0, 1.0 / dt)
                proc_fps_ema = 0.30 * inst_fps + 0.70 * proc_fps_ema

                avg_cf = 0.0
                if targets:
                    avg_cf = sum(t["conf"] for t in targets) / len(targets)

                highest_level = "SAFE"
                ranks = {"SAFE": 0, "CAUTION": 1, "WARNING": 2, "CRITICAL": 3}
                for t in targets:
                    if ranks.get(t["level"], 0) > ranks.get(highest_level, 0):
                        highest_level = t["level"]

                if ret:
                    with self.lock:
                        self.current_jpeg = buffer.tobytes()
                        self.fps = round(proc_fps_ema, 1)
                        self.yolo_ms = round(raw_yolo_ms, 1)
                        self.latency_ms = round(raw_lat_ms, 1)
                        self.mean_conf = round(avg_cf * 100.0, 1)
                        self.targets = targets
                        self.ped_offloaded = ped_off
                        self.threat_level = highest_level

            except Exception:
                time.sleep(0.05)

    def _draw_corner_reticle(self, img, x1, y1, x2, y2, color, thickness=2, corner_len=14):
        sub = img[max(0, y1):min(img.shape[0], y2), max(0, x1):min(img.shape[1], x2)]
        if sub.size > 0:
            rect_layer = np.full(sub.shape, color, dtype=np.uint8)
            cv2.addWeighted(rect_layer, 0.09, sub, 0.91, 0, sub)

        cv2.rectangle(img, (x1, y1), (x2, y2), color, 1, cv2.LINE_AA)

        cl = min(corner_len, abs(x2 - x1) // 3, abs(y2 - y1) // 3)
        if cl < 4:
            return
        cv2.line(img, (x1, y1), (x1 + cl, y1), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x1, y1), (x1, y1 + cl), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x2, y1), (x2 - cl, y1), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x2, y1), (x2, y1 + cl), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x1, y2), (x1 + cl, y2), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x1, y2), (x1, y2 - cl), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x2, y2), (x2 - cl, y2), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x2, y2), (x2, y2 - cl), color, thickness, cv2.LINE_AA)

    def _draw_hud(self, frame, targets):
        out = frame.copy()
        if not self.is_rear:
            poly_pts = np.array([
                [125, 480], [272, 285], [368, 285], [515, 480]
            ], np.int32)
            overlay = out.copy()
            cv2.fillPoly(overlay, [poly_pts], (210, 165, 30))
            cv2.addWeighted(overlay, 0.15, out, 0.85, 0, out)
            cv2.polylines(out, [poly_pts[:2]], False, (245, 220, 90), 2, cv2.LINE_AA)
            cv2.polylines(out, [poly_pts[2:]], False, (245, 220, 90), 2, cv2.LINE_AA)
        else:
            cv2.line(out, (255, 210), (110, 480), (160, 175, 190), 1, cv2.LINE_AA)
            cv2.line(out, (385, 210), (530, 480), (160, 175, 190), 1, cv2.LINE_AA)

        color_map = {
            "SAFE": (180, 235, 60),
            "CAUTION": (60, 215, 250),
            "WARNING": (35, 140, 255),
            "CRITICAL": (80, 50, 255)
        }

        for t in targets:
            bx1, by1, bx2, by2 = t["bbox"]
            lvl = t["level"]
            col = color_map.get(lvl, (180, 235, 60))
            cls = t["class"].upper()
            d = t["distance"]
            ang = t["angle"]

            self._draw_corner_reticle(out, bx1, by1, bx2, by2, col, thickness=2 if lvl == "SAFE" else 3)

            lbl = f"{cls} {d:.1f}m {int(ang)}deg"
            (lw, lh), _ = cv2.getTextSize(lbl, cv2.FONT_HERSHEY_SIMPLEX, 0.38, 1)
            top_y = max(18, by1)
            cv2.rectangle(out, (bx1, top_y - 17), (bx1 + lw + 10, top_y - 1), (12, 18, 28), -1)
            cv2.rectangle(out, (bx1, top_y - 17), (bx1 + lw + 10, top_y - 1), col, 1)
            cv2.putText(out, lbl, (bx1 + 5, top_y - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (245, 248, 255), 1, cv2.LINE_AA)

        return out


# =============================================================
# Global State & Telemetry Hub
# =============================================================
global_state = {
    "model_choice": "yolo26n_tw_titan",
    "conf_thresh": 0.16,
    "sim_speed": 52,
    "sim_tilt": 0,
    "sos_triggered": False,
    "sos_countdown": 15.0,
    "sos_start_time": None,
    "sound_seq": 0,
    "sound_event": "none",
    "last_sound_time": 0.0
}


# =============================================================
# Multi-Threaded HTTP & MJPEG Server
# =============================================================
class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        exc_type, exc_val, _ = sys.exc_info()
        if exc_type in (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        if issubclass(exc_type, OSError) and getattr(exc_val, 'winerror', None) in (10053, 10054):
            return
        super().handle_error(request, client_address)


class TacticalServerHandler(BaseHTTPRequestHandler):
    front_worker = None
    rear_worker = None

    def log_message(self, format, *args):
        return

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            with open(HTML_PATH, "rb") as f:
                self.wfile.write(f.read())

        elif path == "/logo.png":
            if os.path.exists(LOGO_PATH):
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                with open(LOGO_PATH, "rb") as f:
                    self.wfile.write(f.read())
            else:
                self.send_error(404)

        elif path == "/calibration" or path == "/calibration/":
            calib_index = os.path.join(CALIBRATION_DIR, "index.html")
            if os.path.exists(calib_index):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                with open(calib_index, "rb") as f:
                    self.wfile.write(f.read())
            else:
                self.send_error(404, "Calibration index not found")

        elif path.startswith("/calibration/"):
            rel_name = os.path.basename(path)
            file_path = os.path.join(CALIBRATION_DIR, rel_name)
            if os.path.exists(file_path) and os.path.isfile(file_path):
                self.send_response(200)
                if file_path.endswith(".pdf"):
                    self.send_header("Content-Type", "application/pdf")
                    self.send_header("Content-Disposition", f'inline; filename="{rel_name}"')
                elif file_path.endswith(".png"):
                    self.send_header("Content-Type", "image/png")
                elif file_path.endswith(".jpg"):
                    self.send_header("Content-Type", "image/jpeg")
                elif file_path.endswith(".html"):
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                else:
                    self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Cache-Control", "public, max-age=3600")
                self.end_headers()
                with open(file_path, "rb") as f:
                    self.wfile.write(f.read())
            else:
                self.send_error(404, "File not found")

        elif path == "/stream/front":
            self._serve_mjpeg(self.front_worker)

        elif path == "/stream/rear":
            self._serve_mjpeg(self.rear_worker)

        elif path == "/api/telemetry":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            fw = self.front_worker
            rw = self.rear_worker

            now = time.time()
            if global_state["sos_triggered"] and global_state["sos_start_time"]:
                elapsed = now - global_state["sos_start_time"]
                global_state["sos_countdown"] = max(0.0, round(15.0 - elapsed, 1))

            edge_left = None
            edge_right = None
            edge_rear = None

            sectors = {
                "fl": 0.0, "fc": 0.0, "fr": 0.0,
                "rl": 0.0, "rc": 0.0, "rr": 0.0
            }
            level_weight = {"SAFE": 0.28, "CAUTION": 0.58, "WARNING": 0.85, "CRITICAL": 1.0}

            with rw.lock:
                r_targets = list(rw.targets)
                r_fps = rw.fps
                r_lat = rw.latency_ms
                r_yolo = rw.yolo_ms
                r_conf = rw.mean_conf
                r_threat = rw.threat_level
                r_ped = rw.ped_offloaded
                r_sim = rw.is_simulation
                r_src = str(rw.source)

            with fw.lock:
                f_targets = list(fw.targets)
                f_fps = fw.fps
                f_lat = fw.latency_ms
                f_yolo = fw.yolo_ms
                f_conf = fw.mean_conf
                f_threat = fw.threat_level
                f_ped = fw.ped_offloaded
                f_sim = fw.is_simulation
                f_src = str(fw.source)

            for t in r_targets:
                if t["class"] == "pedestrian":
                    continue
                dist_factor = max(0.2, min(1.0, (12.0 - t["distance"]) / 10.0))
                w = max(level_weight.get(t["level"], 0.28), dist_factor)
                if t["zone"] == "LEFT":
                    sectors["rl"] = round(max(sectors["rl"], w), 3)
                    if t["level"] in ["WARNING", "CRITICAL"]:
                        edge_left = "red" if t["level"] == "CRITICAL" else "amber"
                elif t["zone"] == "RIGHT":
                    sectors["rr"] = round(max(sectors["rr"], w), 3)
                    if t["level"] in ["WARNING", "CRITICAL"]:
                        edge_right = "red" if t["level"] == "CRITICAL" else "amber"
                else:
                    sectors["rc"] = round(max(sectors["rc"], w), 3)
                    if t["level"] in ["WARNING", "CRITICAL"]:
                        edge_rear = "red" if t["level"] == "CRITICAL" else "amber"

            for t in f_targets:
                if t["class"] == "pedestrian":
                    continue
                dist_factor = max(0.2, min(1.0, (12.0 - t["distance"]) / 10.0))
                w = max(level_weight.get(t["level"], 0.28), dist_factor)
                if t["zone"] == "LEFT":
                    sectors["fl"] = round(max(sectors["fl"], w), 3)
                    if t["level"] in ["WARNING", "CRITICAL"] and not edge_left:
                        edge_left = "red" if t["level"] == "CRITICAL" else "amber"
                elif t["zone"] == "RIGHT":
                    sectors["fr"] = round(max(sectors["fr"], w), 3)
                    if t["level"] in ["WARNING", "CRITICAL"] and not edge_right:
                        edge_right = "red" if t["level"] == "CRITICAL" else "amber"
                else:
                    sectors["fc"] = round(max(sectors["fc"], w), 3)
                    if t["level"] == "CRITICAL":
                        edge_left = edge_right = "red"

            sound_type = "none"
            if global_state["sos_triggered"]:
                sound_type = "sos"
            elif f_threat == "CRITICAL" or r_threat == "CRITICAL":
                sound_type = "critical"
            elif f_threat == "WARNING" or r_threat == "WARNING":
                sound_type = "warning"

            if sound_type != global_state["sound_event"]:
                if sound_type == "none" or (now - global_state["last_sound_time"] >= 2.5):
                    global_state["sound_event"] = sound_type
                    if sound_type != "none":
                        global_state["sound_seq"] += 1
                        global_state["last_sound_time"] = now

            radar_points = []
            max_vrel = 0.0
            min_ttc = 9.9

            for t in f_targets:
                if t["class"] != "pedestrian":
                    max_vrel = max(max_vrel, t["v_rel"])
                    min_ttc = min(min_ttc, t["ttc"])
                radar_points.append({
                    "id": f"F{t['id']}",
                    "angle": t["angle"],
                    "dist": t["distance"],
                    "v_rel": t["v_rel"],
                    "ttc": t["ttc"],
                    "conf": t["conf"],
                    "level": t["level"],
                    "cls": t["class"],
                    "zone": t["zone"],
                    "cam": "front"
                })
            for t in r_targets:
                if t["class"] != "pedestrian":
                    max_vrel = max(max_vrel, t["v_rel"])
                    min_ttc = min(min_ttc, t["ttc"])
                radar_points.append({
                    "id": f"R{t['id']}",
                    "angle": t["angle"],
                    "dist": t["distance"],
                    "v_rel": t["v_rel"],
                    "ttc": t["ttc"],
                    "conf": t["conf"],
                    "level": t["level"],
                    "cls": t["class"],
                    "zone": t["zone"],
                    "cam": "rear"
                })

            payload = {
                "active_model": global_state["model_choice"],
                "conf_thresh": global_state["conf_thresh"],
                "front": {
                    "source": f_src,
                    "fps": f_fps,
                    "latency": f_lat,
                    "yolo_ms": f_yolo,
                    "mean_conf": f_conf,
                    "threat": f_threat,
                    "targets_count": len(f_targets),
                    "ped_offloaded": f_ped,
                    "is_sim": f_sim
                },
                "rear": {
                    "source": r_src,
                    "fps": r_fps,
                    "latency": r_lat,
                    "yolo_ms": r_yolo,
                    "mean_conf": r_conf,
                    "threat": r_threat,
                    "targets_count": len(r_targets),
                    "ped_offloaded": r_ped,
                    "is_sim": r_sim
                },
                "kinematics": {
                    "max_vrel": round(max_vrel, 2),
                    "min_ttc": round(min_ttc, 1)
                },
                "sectors": sectors,
                "edge_lighting": {
                    "left": edge_left,
                    "right": edge_right,
                    "rear": edge_rear
                },
                "radar_points": radar_points,
                "sim": {
                    "speed": global_state["sim_speed"],
                    "tilt": global_state["sim_tilt"],
                    "sos_triggered": global_state["sos_triggered"],
                    "sos_countdown": global_state["sos_countdown"]
                },
                "sound": {
                    "type": sound_type,
                    "seq": global_state["sound_seq"]
                }
            }
            self.wfile.write(json.dumps(payload).encode("utf-8"))

        else:
            self.send_error(404, "Not Found")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/control":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode("utf-8")
            data = json.loads(body)
            action = data.get("action")

            if action == "set_model":
                choice = data.get("model", "ensemble")
                global_state["model_choice"] = choice
                if self.front_worker:
                    self.front_worker.set_model(choice)
                if self.rear_worker:
                    self.rear_worker.set_model(choice)
                print(f"[Control] Switched AI Model to: {choice.upper()}")

            elif action == "set_conf":
                conf_val = float(data.get("conf", 0.16))
                global_state["conf_thresh"] = conf_val
                if self.front_worker:
                    self.front_worker.set_conf_thresh(conf_val)
                if self.rear_worker:
                    self.rear_worker.set_conf_thresh(conf_val)
                print(f"[Control] Adjusted Confidence Threshold to: {conf_val:.2f}")

            elif action == "set_source":
                cam = data.get("cam")
                src = str(data.get("source", ""))
                fw = self.front_worker
                rw = self.rear_worker
                if cam == "front" and fw:
                    old_front_src = str(fw.source)
                    # Mutual-exclusion: if rear currently holds the same USB camera index, swap them automatically
                    if rw and src.isdigit() and str(rw.source) == src and old_front_src != src:
                        print(f"[Control] Camera {src} is active on Rear; auto-swapping Front <-> Rear ({src} <-> {old_front_src})")
                        fw.request_release_and_wait()
                        rw.request_release_and_wait()
                        time.sleep(0.15)
                        fw.set_source(int(src))
                        rw.set_source(int(old_front_src) if old_front_src.isdigit() else old_front_src)
                    else:
                        fw.set_source(int(src) if src.isdigit() else src)
                elif cam == "rear" and rw:
                    old_rear_src = str(rw.source)
                    # Mutual-exclusion: if front currently holds the same USB camera index, swap them automatically
                    if fw and src.isdigit() and str(fw.source) == src and old_rear_src != src:
                        print(f"[Control] Camera {src} is active on Front; auto-swapping Rear <-> Front ({src} <-> {old_rear_src})")
                        fw.request_release_and_wait()
                        rw.request_release_and_wait()
                        time.sleep(0.15)
                        rw.set_source(int(src))
                        fw.set_source(int(old_rear_src) if old_rear_src.isdigit() else old_rear_src)
                    else:
                        rw.set_source(int(src) if src.isdigit() else src)

            elif action == "swap_cameras":
                fw = self.front_worker
                rw = self.rear_worker
                if fw and rw:
                    f_src = fw.source
                    r_src = rw.source
                    print(f"[Control] Swapping Front and Rear camera sources ({f_src} <-> {r_src})")
                    fw.request_release_and_wait()
                    rw.request_release_and_wait()
                    time.sleep(0.15)
                    fw.set_source(r_src)
                    rw.set_source(f_src)

            elif action == "trigger_sos":
                global_state["sos_triggered"] = True
                global_state["sos_start_time"] = time.time()
                global_state["sos_countdown"] = 15.0
                global_state["sim_tilt"] = 48

            elif action == "cancel_sos":
                global_state["sos_triggered"] = False
                global_state["sos_start_time"] = None
                global_state["sos_countdown"] = 15.0
                global_state["sim_tilt"] = 0

            elif action == "set_tilt":
                global_state["sim_tilt"] = int(data.get("value", 0))
                if abs(global_state["sim_tilt"]) > 45 and not global_state["sos_triggered"]:
                    global_state["sos_triggered"] = True
                    global_state["sos_start_time"] = time.time()
                    global_state["sos_countdown"] = 15.0
                elif abs(global_state["sim_tilt"]) < 30 and global_state["sos_triggered"]:
                    global_state["sos_triggered"] = False
                    global_state["sos_start_time"] = None
                    global_state["sos_countdown"] = 15.0

            elif action == "set_speed":
                global_state["sim_speed"] = int(data.get("value", 52))

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(b'{"status": "ok"}')
        else:
            self.send_error(404)

    def _serve_mjpeg(self, worker):
        try:
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            last_seq = -1
            while worker and worker.running:
                jpeg = None
                with worker.lock:
                    if worker.raw_frame_seq != last_seq:
                        jpeg = worker.current_jpeg
                        last_seq = worker.raw_frame_seq

                if jpeg is not None:
                    try:
                        self.wfile.write(b"--frame\r\n")
                        self.wfile.write(b"Content-Type: image/jpeg\r\n\r\n")
                        self.wfile.write(jpeg)
                        self.wfile.write(b"\r\n")
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                        break
                time.sleep(0.015)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass


def discover_active_cameras():
    """
    Auto-detects active visible-light cameras and skips pitch-black IR sensors
    (e.g. Windows Hello IR camera which outputs mean brightness 0.0).
    On typical laptops with two USB cameras connected:
    - Index 0: Windows Hello IR (mean = 0.0, skipped)
    - Index 1: 160° Wide-angle USB Camera
    - Index 2: 120° USB Camera (pointed at tabletop car)
    Returns: (front_idx, rear_idx)
    """
    active_indices = []
    for idx in range(4):
        try:
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(idx)
            if cap is not None and cap.isOpened():
                mjpg = cv2.VideoWriter_fourcc(*'MJPG')
                cap.set(cv2.CAP_PROP_FOURCC, mjpg)
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                ret, f = cap.read()
                if ret and f is not None:
                    mean_val = float(f.mean())
                    # Skip pitch-black infrared cameras (mean < 3.0)
                    if mean_val >= 3.0:
                        active_indices.append(idx)
                cap.release()
                time.sleep(0.05)
        except Exception:
            pass

    print(f"[Camera Auto-Discovery] Found active visible cameras: {active_indices}")
    if len(active_indices) >= 2:
        # On laptops with built-in webcam/IR + dual external USB cameras (0, 1, 2),
        # the two external USB cameras are active_indices[-1] (Index 2) and active_indices[-2] (Index 1).
        front_cand = active_indices[-1]
        rear_cand = active_indices[-2]
        print(f"                        Auto-assigned Front={front_cand}, Rear={rear_cand}")
        return front_cand, rear_cand
    elif len(active_indices) == 1:
        print(f"                        Auto-assigned Front={active_indices[0]}, Rear=Simulation")
        return active_indices[0], DEFAULT_REAR_VIDEO
    else:
        print("                        No physical camera found; using Dual Video Simulation.")
        return DEFAULT_FRONT_VIDEO, DEFAULT_REAR_VIDEO


def run_server(port=8080):
    print("=" * 64)
    print("  V.I.S.O.R. SpaceX/Tesla Grade Tactical Telemetry Server")
    print("  Dual-Camera (120 Front + 160 Rear) Real-Time Edge AI System")
    print(f"  Brand Logo: {LOGO_PATH}")
    print("=" * 64)

    default_front, default_rear = discover_active_cameras()
    front_worker = CameraWorker("Front-Cam-120", default_source=default_front, is_rear=False)
    rear_worker = CameraWorker("Rear-Cam-160", default_source=default_rear, is_rear=True)

    front_worker.start()
    time.sleep(0.8)
    rear_worker.start()

    TacticalServerHandler.front_worker = front_worker
    TacticalServerHandler.rear_worker = rear_worker

    server_address = ("0.0.0.0", port)
    httpd = ThreadedHTTPServer(server_address, TacticalServerHandler)

    print(f"\n[HTTP SERVER] Running at: http://localhost:{port}")
    print("[INFO] Press Ctrl+C to terminate.")
    print("=" * 64)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server...")
        front_worker.stop()
        rear_worker.stop()
        httpd.server_close()


if __name__ == "__main__":
    port = 8080
    for arg in sys.argv[1:]:
        if arg.isdigit():
            port = int(arg)
    run_server(port)
