"""V.I.S.O.R. 2.0 shared wire protocol package (zero external dependencies)."""

from .codec import (
    build_hud_payload,
    decode_packet,
    encode_packet,
    is_priority_bt_packet,
)
from .constants import (
    BT_PRIORITY_TYPES,
    DEFAULT_BT_CHANNEL,
    DEFAULT_UDP_HEARTBEAT_PORT,
    DEFAULT_UDP_TELEMETRY_PORT,
    DEFAULT_WS_PORT,
    HUD_CONFIG_KEYS,
    MAX_HUD_PAYLOAD_BYTES,
    PACKET_TYPE_CMD_ACK,
    PACKET_TYPE_COMMAND,
    PACKET_TYPE_HEARTBEAT,
    PACKET_TYPE_TELEMETRY,
    PROTO_VERSION,
)
from .schema import (
    CommandAckPacket,
    HudHeartbeatPacket,
    SystemCommandPacket,
    TelemetryPacket,
)

__all__ = [
    "BT_PRIORITY_TYPES",
    "CommandAckPacket",
    "DEFAULT_BT_CHANNEL",
    "DEFAULT_UDP_HEARTBEAT_PORT",
    "DEFAULT_UDP_TELEMETRY_PORT",
    "DEFAULT_WS_PORT",
    "HUD_CONFIG_KEYS",
    "HudHeartbeatPacket",
    "MAX_HUD_PAYLOAD_BYTES",
    "PACKET_TYPE_CMD_ACK",
    "PACKET_TYPE_COMMAND",
    "PACKET_TYPE_HEARTBEAT",
    "PACKET_TYPE_TELEMETRY",
    "PROTO_VERSION",
    "SystemCommandPacket",
    "TelemetryPacket",
    "build_hud_payload",
    "decode_packet",
    "encode_packet",
    "is_priority_bt_packet",
]
