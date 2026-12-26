"""Typed packet schemas for V.I.S.O.R. 2.0 (stdlib only)."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
import uuid
from typing import Any, Optional

from .constants import (
    PACKET_TYPE_CMD_ACK,
    PACKET_TYPE_COMMAND,
    PACKET_TYPE_HEARTBEAT,
    PROTO_VERSION,
)


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass
class TelemetryPacket:
    """HUD / client telemetry packet (supports v1 and v2 decoding)."""

    timestamp: float = field(default_factory=time.time)
    speed: float = 0.0
    tilt: float = 0.0
    speed_source: str = "real"
    warning: Optional[dict[str, Any]] = None
    alert: int = 0
    app_data: dict[str, Any] = field(default_factory=dict)
    hud_config: dict[str, Any] = field(default_factory=dict)
    system: dict[str, Any] = field(default_factory=dict)
    seq: Optional[int] = None
    proto_ver: int = PROTO_VERSION

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "proto_ver": self.proto_ver,
            "timestamp": self.timestamp,
            "speed": self.speed,
            "tilt": self.tilt,
            "speed_source": self.speed_source,
            "warning": self.warning,
            "alert": self.alert,
            "app_data": self.app_data,
            "hud_config": self.hud_config,
            "system": self.system,
        }
        if self.seq is not None:
            payload["seq"] = self.seq
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TelemetryPacket":
        raw_seq = data.get("seq")
        seq = _safe_int(raw_seq) if raw_seq is not None else None
        raw_warning = data.get("warning")
        warning = raw_warning if isinstance(raw_warning, dict) else None
        raw_app_data = data.get("app_data")
        raw_hud_cfg = data.get("hud_config")
        raw_system = data.get("system")
        return cls(
            timestamp=_safe_float(data.get("timestamp"), time.time()),
            speed=_safe_float(data.get("speed"), 0.0),
            tilt=_safe_float(data.get("tilt"), 0.0),
            speed_source=str(data.get("speed_source", "real")),
            warning=warning,
            alert=_safe_int(data.get("alert"), 0),
            app_data=dict(raw_app_data) if isinstance(raw_app_data, dict) else {},
            hud_config=dict(raw_hud_cfg) if isinstance(raw_hud_cfg, dict) else {},
            system=dict(raw_system) if isinstance(raw_system, dict) else {},
            seq=seq,
            proto_ver=_safe_int(data.get("proto_ver"), 1),
        )


@dataclass
class HudHeartbeatPacket:
    """Periodic heartbeat sent by the Pi Zero HUD to Pi 5."""

    status: str = "online"
    rx_packets: int = 0
    dropped_packets: int = 0
    loss_rate: float = 0.0
    oled_model: str = "SH1106"
    timestamp: float = field(default_factory=time.time)
    proto_ver: int = PROTO_VERSION
    type: str = PACKET_TYPE_HEARTBEAT

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "proto_ver": self.proto_ver,
            "status": self.status,
            "rx_packets": self.rx_packets,
            "dropped_packets": self.dropped_packets,
            "loss_rate": self.loss_rate,
            "oled_model": self.oled_model,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HudHeartbeatPacket":
        return cls(
            status=str(data.get("status", "online")),
            rx_packets=_safe_int(data.get("rx_packets"), 0),
            dropped_packets=_safe_int(data.get("dropped_packets"), 0),
            loss_rate=_safe_float(data.get("loss_rate"), 0.0),
            oled_model=str(data.get("oled_model", "SH1106")),
            timestamp=_safe_float(data.get("timestamp"), time.time()),
            proto_ver=_safe_int(data.get("proto_ver"), 1),
            type=str(data.get("type", PACKET_TYPE_HEARTBEAT)),
        )


@dataclass
class SystemCommandPacket:
    """Control command carrying a correlation cmd_id for ACK tracking."""

    system_command: str = ""
    cmd_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)
    proto_ver: int = PROTO_VERSION
    type: str = PACKET_TYPE_COMMAND

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "type": self.type,
            "proto_ver": self.proto_ver,
            "system_command": self.system_command,
            "cmd_id": self.cmd_id,
            "timestamp": self.timestamp,
        }
        if self.payload:
            out["payload"] = self.payload
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SystemCommandPacket":
        raw_payload = data.get("payload")
        cmd_id = data.get("cmd_id")
        return cls(
            system_command=str(data.get("system_command", "")),
            cmd_id=str(cmd_id) if cmd_id else "",
            payload=dict(raw_payload) if isinstance(raw_payload, dict) else {},
            timestamp=_safe_float(data.get("timestamp"), time.time()),
            proto_ver=_safe_int(data.get("proto_ver"), 1),
            type=str(data.get("type", PACKET_TYPE_COMMAND)),
        )


@dataclass
class CommandAckPacket:
    """Acknowledgment emitted by HUD when receiving a packet with cmd_id."""

    cmd_id: str = ""
    ok: bool = True
    error: Optional[str] = None
    timestamp: float = field(default_factory=time.time)
    proto_ver: int = PROTO_VERSION
    type: str = PACKET_TYPE_CMD_ACK

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "type": self.type,
            "cmd_id": self.cmd_id,
            "ok": bool(self.ok),
            "proto_ver": self.proto_ver,
            "timestamp": self.timestamp,
        }
        if self.error is not None:
            out["error"] = self.error
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CommandAckPacket":
        raw_error = data.get("error")
        return cls(
            cmd_id=str(data.get("cmd_id", "")),
            ok=bool(data.get("ok", True)),
            error=str(raw_error) if raw_error is not None else None,
            timestamp=_safe_float(data.get("timestamp"), time.time()),
            proto_ver=_safe_int(data.get("proto_ver"), 1),
            type=PACKET_TYPE_CMD_ACK,
        )


ProtocolPacket = TelemetryPacket | HudHeartbeatPacket | SystemCommandPacket | CommandAckPacket
