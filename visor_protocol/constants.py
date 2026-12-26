"""Protocol constants for V.I.S.O.R. 2.0 (stdlib only)."""

PROTO_VERSION = 2
MAX_HUD_PAYLOAD_BYTES = 512

DEFAULT_UDP_TELEMETRY_PORT = 5005
DEFAULT_UDP_HEARTBEAT_PORT = 5006
DEFAULT_WS_PORT = 8765
DEFAULT_BT_CHANNEL = 1

PACKET_TYPE_TELEMETRY = "telemetry"
PACKET_TYPE_HEARTBEAT = "hud_heartbeat"
PACKET_TYPE_COMMAND = "system_command"
PACKET_TYPE_CMD_ACK = "cmd_ack"

BT_PRIORITY_TYPES = frozenset(
    {
        "snapshot_list",
        "snapshot_image",
        "calibration_frame",
        "trip_summary",
        "trip_status",
        "trip_logs_list",
        "notification",
        "exhibition_status",
        "pong",
    }
)

HUD_CONFIG_KEYS = (
    "speed",
    "camera",
    "nav",
    "time",
    "brightness",
    "mirror",
    "flip_v",
    "oled_model",
)
