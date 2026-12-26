# HUD

## Overview
Implements the standalone Pi Zero 2W helmet HUD client (`hud_client.py`) targeting 128x64 I2C OLED displays (`SH1106` or `SSD1306`). Receives JSON telemetry and system commands over UDP (`port=5005`), renders speed, lean angle, blind-spot arrows, speed camera alerts, and threat banners with optical mirror/flip transforms at the configured frame rate, plays an autonomous demo animation after prolonged signal loss, and reports periodic heartbeats with packet-loss stats back to Pi 5 on UDP port `5006`.

## Interface
- Constants: `SCREEN_W = 128`, `SCREEN_H = 64`, `ARROW` (`"front"`, `"rear"`, `"left"`, `"right"`) `[hud_client.py:SCREEN_W]`, `[hud_client.py:SCREEN_H]`, `[hud_client.py:ARROW]`
- `HudCanvas(client)` — Context manager returning a PIL `ImageDraw.Draw` over a 1-bit `128x64` canvas and pushing it to `client.device.display()` on clean exit after optional horizontal mirror and vertical flip `[hud_client.py:HudCanvas]`, `[hud_client.py:HudCanvas.__enter__]`, `[hud_client.py:HudCanvas.__exit__]`
- `HudClient(port=5005, target_fps=20, mirror=None, flip_v=None, rotate=None, model=None)` — Main HUD runtime managing OLED hardware detection, UDP receive loop, heartbeat sender, and OLED render loop `[hud_client.py:HudClient]`
  - `.init_oled(preferred_model=None)` — Probes I2C port `1` (`0x3C`, `0x3D`) for `SH1106`/`SSD1306` controllers and sets contrast to `200` `[hud_client.py:init_oled]`
  - `.start()` — Shows boot screen, launches receiver and heartbeat daemon threads, and runs the render loop on the calling thread until exit/`KeyboardInterrupt` `[hud_client.py:start]`
- CLI flags (`__main__`): `--port` (int, default `5005`), `--model` (`SSD1306` | `SH1106`), `--mirror` / `--no-mirror`, `--flip` / `--no-flip`, `--rotate` (`0` | `1` | `2` | `3`) `[hud_client.py:__main__]`
- Environment variables: `HUD_MIRROR`, `HUD_FLIP_V` / `HUD_FLIP`, `HUD_ROTATE`, `OLED_MODEL` `[hud_client.py:__init__]`

## Invariants
- Canvas dimensions are fixed at `128x64` 1-bit monochrome (`"1"`) `[hud_client.py:SCREEN_W]`, `[hud_client.py:SCREEN_H]`, `[hud_client.py:HudCanvas]`.
- Non-empty `HUD_MIRROR` and `HUD_FLIP_V`/`HUD_FLIP` environment variables take precedence over constructor `mirror`/`flip_v` arguments (defaults: `mirror=True`, `flip_v=False`); conversely, constructor `rotate` and `model` override `HUD_ROTATE` and `OLED_MODEL` `[hud_client.py:__init__]`.
- In `_render_telemetry()`, missing or `None` `hud_config.mirror` resets `self.mirror = True`, and missing or `None` `hud_config.flip_v`/`hud_config.flip` resets `self.flip_v = False` `[hud_client.py:_render_telemetry]`.
- OLED controller probing tries the preferred model (`SH1106` by default) at `0x3C`, `0x3D` before falling back to the alternate controller on I2C port `1`; `self.device` is set to `None` if probing fails and retried lazily by `_ensure_device()` `[hud_client.py:init_oled]`, `[hud_client.py:_ensure_device]`.
- Signal timeout is `5.0`s (`SIGNAL LOST` screen); after `> 10.0`s without packets (`last_rx == 0` or stale), `_render_loop()` switches to the 24-second `_render_offline_demo()` animation; heartbeat loop clears `self.pi5_ip` after `> 6.0`s without packets when `last_rx > 0` `[hud_client.py:__init__]`, `[hud_client.py:_render_loop]`, `[hud_client.py:_render_offline_demo]`, `[hud_client.py:_heartbeat_loop]`.
- Sequence tracking increments `dropped_packets` only when integer `seq > last_seq + 1` (smaller `seq` values are treated as restart/wrap) `[hud_client.py:_network_receiver_loop]`.
- Alert flash toggles every `0.35`s; hardware display inversion activates when `warning.level == "danger"` and `flash_state` is `True` (via `device.invert(...)` or fallback command `0xA7`/`0xA6`) `[hud_client.py:__init__]`, `[hud_client.py:_render_telemetry]`.
- Dynamic model switching triggers `init_oled()` when `hud_config.oled_model` is `"SSD1306"` or `"SH1106"` and differs from `self.device_model` `[hud_client.py:_render_telemetry]`.
- Render loop enforces a minimum sleep of `0.005`s per iteration `[hud_client.py:_render_loop]`.
- UDP receive buffer reads up to `4096` bytes per packet (`SO_RCVBUF=65536`, `timeout=0.5`) `[hud_client.py:__init__]`, `[hud_client.py:_network_receiver_loop]`.

## Side Effects
- Accesses hardware I2C bus `port=1` (`0x3C`, `0x3D`) and writes frames, contrast, inversion, and clear commands to the OLED display `[hud_client.py:init_oled]`, `[hud_client.py:HudCanvas.__exit__]`, `[hud_client.py:_render_lost_signal]`, `[hud_client.py:_render_telemetry]`, `[hud_client.py:start]`.
- Binds UDP receive socket on `0.0.0.0:<port>` (default `5005`) and opens a UDP broadcast socket sending JSON heartbeats every `2.0`s to port `5006` (including `socket.gethostbyname('pi5.local')` lookup when `pi5_ip` is unknown) `[hud_client.py:__init__]`, `[hud_client.py:_network_receiver_loop]`, `[hud_client.py:_heartbeat_loop]`.
- Executes OS poweroff shell commands (`os.system("sync")` followed by `sudo /bin/systemctl poweroff` / fallback poweroff commands) upon receiving `{"system_command": "shutdown"}` `[hud_client.py:_network_receiver_loop]`.
- Reads environment variables (`HUD_MIRROR`, `HUD_FLIP_V`, `HUD_FLIP`, `HUD_ROTATE`, `OLED_MODEL`) and system TrueType font files under `/usr/share/fonts/truetype/` `[hud_client.py:__init__]`, `[hud_client.py:_load_fonts]`.
- Spawns daemon threads (`_network_receiver_loop`, `_heartbeat_loop`) and prints status/error messages to stdout `[hud_client.py:start]`, `[hud_client.py:_load_fonts]`, `[hud_client.py:init_oled]`, `[hud_client.py:_network_receiver_loop]`, `[hud_client.py:_render_telemetry]`.

## Verification
- Run: `pytest tests/`
