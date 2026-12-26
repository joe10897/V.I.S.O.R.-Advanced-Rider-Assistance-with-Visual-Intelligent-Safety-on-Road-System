"""Encoding, backward-compatible decoding, and HUD payload slimming (stdlib only)."""

from __future__ import annotations

import json
import time
from typing import Any, Optional, Union

from .constants import (
    BT_PRIORITY_TYPES,
    HUD_CONFIG_KEYS,
    MAX_HUD_PAYLOAD_BYTES,
    PACKET_TYPE_CMD_ACK,
    PACKET_TYPE_COMMAND,
    PACKET_TYPE_HEARTBEAT,
    PROTO_VERSION,
)
from .schema import (
    CommandAckPacket,
    HudHeartbeatPacket,
    ProtocolPacket,
    SystemCommandPacket,
    TelemetryPacket,
)


def _json_bytes(obj: dict[str, Any]) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def encode_packet(packet: Union[ProtocolPacket, dict[str, Any]]) -> bytes:
    """Serialize a v2 dataclass packet or plain dict into compact UTF-8 JSON bytes."""
    if hasattr(packet, "to_dict"):
        obj = packet.to_dict()
    elif isinstance(packet, dict):
        obj = dict(packet)
        obj.setdefault("proto_ver", PROTO_VERSION)
    else:
        raise TypeError(f"Unsupported packet type: {type(packet).__name__}")
    return _json_bytes(obj)


def decode_packet(raw: Union[bytes, bytearray, str, dict[str, Any]]) -> ProtocolPacket:
    """Decode v1 or v2 JSON bytes/str/dict into a typed protocol dataclass."""
    if isinstance(raw, dict):
        data = raw
    elif isinstance(raw, (bytes, bytearray)):
        data = json.loads(raw.decode("utf-8"))
    elif isinstance(raw, str):
        data = json.loads(raw)
    else:
        raise TypeError(f"Unsupported raw input type: {type(raw).__name__}")

    if not isinstance(data, dict):
        raise ValueError("Protocol packet JSON root must be an object")

    pkt_type = data.get("type")
    if pkt_type == PACKET_TYPE_CMD_ACK:
        return CommandAckPacket.from_dict(data)
    if pkt_type == PACKET_TYPE_COMMAND or "system_command" in data:
        return SystemCommandPacket.from_dict(data)
    if pkt_type == PACKET_TYPE_HEARTBEAT or (
        ("rx_packets" in data or "loss_rate" in data or "dropped_packets" in data)
        and "speed" not in data
    ):
        return HudHeartbeatPacket.from_dict(data)
    return TelemetryPacket.from_dict(data)


def is_priority_bt_packet(payload: dict[str, Any]) -> bool:
    """Return True if a Bluetooth payload must use the high-priority queue."""
    if not isinstance(payload, dict):
        return False
    return payload.get("type") in BT_PRIORITY_TYPES or payload.get("alert") == 1


def _slim_warning(warning: Optional[dict[str, Any]], include_message: bool = True) -> Optional[dict[str, Any]]:
    if not isinstance(warning, dict):
        return None
    out: dict[str, Any] = {}
    if warning.get("direction") is not None:
        out["direction"] = str(warning["direction"])[:10]
    if warning.get("level") is not None:
        out["level"] = str(warning["level"])[:10]
    if warning.get("dist") is not None:
        try:
            out["dist"] = round(float(warning["dist"]), 1)
        except (TypeError, ValueError):
            pass
    if warning.get("class_name") is not None:
        out["class_name"] = str(warning["class_name"])[:16]
    if include_message and warning.get("message"):
        out["message"] = str(warning["message"])[:48]
    return out or None


def _slim_hud_config(hud_config: Optional[dict[str, Any]], essential_only: bool = False) -> dict[str, Any]:
    if not isinstance(hud_config, dict):
        return {}
    keys = ("brightness", "mirror", "flip_v", "oled_model") if essential_only else HUD_CONFIG_KEYS
    out: dict[str, Any] = {}
    for key in keys:
        if key in hud_config:
            val = hud_config[key]
            if isinstance(val, str):
                out[key] = val[:16]
            elif isinstance(val, (bool, int, float)) or val is None:
                out[key] = val
    return out


def build_hud_payload(
    timestamp: Optional[float] = None,
    speed: float = 0.0,
    tilt: float = 0.0,
    speed_source: str = "real",
    warning: Optional[dict[str, Any]] = None,
    alert: Optional[int] = None,
    hud_config: Optional[dict[str, Any]] = None,
    camera_alert: Optional[dict[str, Any]] = None,
    pi5_status: str = "online",
    hud_status: str = "offline",
    cpu: float = 0.0,
    temp: float = 0.0,
    max_bytes: int = MAX_HUD_PAYLOAD_BYTES,
) -> dict[str, Any]:
    """Build a slim v2 UDP HUD telemetry dict guaranteed strictly < max_bytes (512B)."""
    ts = round(float(time.time() if timestamp is None else timestamp), 2)
    spd = round(float(speed or 0.0), 1)
    tlt = round(float(tilt or 0.0), 1)
    if alert is None:
        alert_val = 1 if (isinstance(warning, dict) and warning.get("level") == "danger") else 0
    else:
        alert_val = int(alert)

    app_data: dict[str, Any] = {"speed": spd, "tilt": tlt}
    if isinstance(camera_alert, dict):
        slim_cam: dict[str, Any] = {}
        if "limit" in camera_alert:
            slim_cam["limit"] = camera_alert["limit"]
        if "distance" in camera_alert:
            slim_cam["distance"] = camera_alert["distance"]
        if slim_cam:
            app_data["cameraAlert"] = slim_cam

    payload: dict[str, Any] = {
        "proto_ver": PROTO_VERSION,
        "timestamp": ts,
        "speed": spd,
        "tilt": tlt,
        "speed_source": str(speed_source)[:12],
        "warning": _slim_warning(warning, include_message=True),
        "alert": alert_val,
        "app_data": app_data,
        "hud_config": _slim_hud_config(hud_config, essential_only=False),
        "system": {
            "pi5_status": str(pi5_status)[:12],
            "hud_status": str(hud_status)[:12],
            "cpu": round(float(cpu or 0.0), 1),
            "temp": round(float(temp or 0.0), 1),
        },
    }

    if len(_json_bytes(payload)) < max_bytes:
        return payload

    # Stage 1: drop verbose warning message text (not rendered on 128x64 OLED)
    if isinstance(payload.get("warning"), dict):
        payload["warning"].pop("message", None)
    if len(_json_bytes(payload)) < max_bytes:
        return payload

    # Stage 2: remove duplicated speed/tilt inside app_data
    app_data_trimmed = payload.get("app_data", {})
    app_data_trimmed.pop("speed", None)
    app_data_trimmed.pop("tilt", None)
    if not app_data_trimmed:
        payload.pop("app_data", None)
    if len(_json_bytes(payload)) < max_bytes:
        return payload

    # Stage 3: trim hud_config to display essentials only
    payload["hud_config"] = _slim_hud_config(hud_config, essential_only=True)
    if len(_json_bytes(payload)) < max_bytes:
        return payload

    # Stage 4: drop optional system metrics and warning class_name
    payload["system"] = {
        "pi5_status": str(pi5_status)[:12],
        "hud_status": str(hud_status)[:12],
    }
    if isinstance(payload.get("warning"), dict):
        payload["warning"].pop("class_name", None)
    if len(_json_bytes(payload)) < max_bytes:
        return payload

    # Stage 5: drop hud_config and app_data if still tight
    payload.pop("hud_config", None)
    payload.pop("app_data", None)
    if len(_json_bytes(payload)) < max_bytes:
        return payload

    # Final floor: minimal telemetry guaranteed well under budget
    return {
        "proto_ver": PROTO_VERSION,
        "timestamp": ts,
        "speed": spd,
        "tilt": tlt,
        "alert": alert_val,
        "system": {
            "pi5_status": str(pi5_status)[:8],
            "hud_status": str(hud_status)[:8],
        },
    }
