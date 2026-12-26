# scripts

## Overview
Raspberry Pi 5 and Pi Zero 2W deployment scripts, systemd service definitions, network/Bluetooth helpers, headless/visual launchers, and camera/YOLO diagnostic utilities. (Test scripts `test_all.py`, `test_hud_demo.py`, and `test_oled_hardware.py` are explicitly excluded from this contract.)

## Interface
- Deployment & service installation:
  - `[deploy_pi5.sh]` — Installs apt dependencies, creates `~/motorcycle_assist/venv`, runs `pip install -r requirements.txt`, creates `events` and `sample_videos`, writes/enables `/etc/systemd/system/visor-core.service`, marks `./scripts/setup_ap.sh` executable.
  - `[install_service.sh]` — Stops/disables `visor-core.service`, copies `<repo_root>/visor.service` to `/etc/systemd/system/visor.service`, enables and restarts `visor.service`.
  - `[deploy_pizero.sh]` — Detects `CURRENT_USER` (`logname || whoami`), enables I2C at 400kHz, creates `${HOME_DIR}/motorcycle_assist/venv`, installs `luma.oled>=3.13.0` and `Pillow>=10.0.0`, writes/enables/restarts `/etc/systemd/system/visor-hud.service`.
  - `[setup_pizero_fresh.sh]` — Root-run Pi Zero 2W initializer creating `${HOME_DIR}/visor_hud` (`hud/`, `logs/`, `venv/`), installing apt/Python deps, enabling I2C, copying `hud_client.py` (or generating a UDP `:5005` SH1106 placeholder), writing/enabling `/etc/systemd/system/visor-hud.service`, and scanning I2C bus 1 for `0x3C`.
  - `[visor-core.service]` — Systemd unit (`User=pi5`, `WorkingDirectory=/home/pi5/motorcycle_assist`, `ExecStart=/bin/bash /home/pi5/motorcycle_assist/scripts/launch_visor_headless.sh`, `Restart=always`, `RestartSec=10`, `PYTHONUNBUFFERED=1`).
  - `[visor-hud.service]` — Systemd unit (`User=pi`, `WorkingDirectory=/home/pi/motorcycle_assist/hud`, `ExecStart=/home/pi/hud_env/bin/python3 /home/pi/motorcycle_assist/hud/hud_client.py`, `HUD_MIRROR=1`, `HUD_FLIP_V=0`, `Restart=always`).
- Launchers & connectivity:
  - `[launch_visor_headless.sh]` — Kills `main_controller.py` and `rpicam-vid`, sleeps 2s, activates `/home/pi5/motorcycle_assist/venv`, runs `python3 main_controller.py`.
  - `[launch_visor_visual.sh]` — Kills `rpicam-vid`, sleeps 0.5s, activates `/home/pi5/motorcycle_assist/venv`, runs `python3 main_controller.py --visual`, waits for Enter.
  - `[setup_ap.sh]` — CLI accepting `ap` or `client`; toggles NetworkManager hotspot `VISOR_AP` on `wlan0` (`192.168.4.1/24`, channel `6`, band `bg`).
  - `[setup_bt.sh]` — Powers on Bluetooth, enables discoverable/pairable, registers SPP (`sdptool add SP`), sets `chmod 666 /var/run/sdp`.
- Diagnostics:
  - `[diag_camera.py:test_camera]`, `[diag_camera.py:run_detection]` — Captures a frame via `rpicam-vid` UDP (`127.0.0.1:8000+cam_idx`) with `cv2.CAP_V4L2` fallback, applies CLAHE, runs `YOLO("yolov8n.pt")`, saves `/home/pi5/diag_{front|rear}.jpg`. Accepts optional camera index CLI arg (defaults `[0, 1]`).
  - `[diag_dual_csi.py:cleanup]`, `[diag_dual_csi.py:run_cmd]` — Kills `rpicam`/`libcamera`, lists cameras (`rpicam-hello`/`libcamera-hello`/`v4l2-ctl`), captures `/tmp/cam0_test.jpg` and `/tmp/cam1_test.jpg` via `rpicam-still`.
  - `[diag_dual_usb.py:get_lsusb_output]`, `[diag_dual_usb.py:check_is_capture_device]`, `[diag_dual_usb.py:detect_usb_cameras]`, `[diag_dual_usb.py:test_camera]`, `[diag_dual_usb.py:update_config_sources]`, `[diag_dual_usb.py:main]` — Temporarily stops `visor.service` if active, filters USB V4L2 nodes via `VIDIOC_QUERYCAP` (`0x80685600`) excluding `V4L2_CAP_META_CAPTURE` (`0x00800000`), benchmarks 640x480 MJPG frames, writes `/tmp/usb_front_test.jpg` and `/tmp/usb_rear_test.jpg`, updates `config.json` `vision.source_front`/`source_rear`/`source`, restarts `visor.service` in `finally`.

## Invariants
- Verified bugs and inconsistencies observed directly in code:
  - `[deploy_pi5.sh:apt-get install]` — Missing trailing `\` line continuations on the multi-line `sudo apt-get install -y` package list cause subsequent package lines (`python3-pip`, `python3-venv`, `libgl1-mesa-glx`, etc.) to execute as separate commands. Both `[deploy_pi5.sh]` and `[setup_bt.sh]` use CRLF line endings.
  - `[deploy_pi5.sh:venv/service]` — Creates venv in `~/motorcycle_assist` but hardcodes `User=pi5` and `/home/pi5/motorcycle_assist` in the generated `visor-core.service`; logs `"Running setup_ap.sh..."` but only executes `chmod +x ./scripts/setup_ap.sh`.
  - `[deploy_pi5.sh]` vs `[visor-core.service]` vs `[install_service.sh]` vs `[diag_dual_usb.py]` — `deploy_pi5.sh` writes `visor-core.service` launching `main_controller.py` directly; `scripts/visor-core.service` launches `launch_visor_headless.sh` with `RestartSec=10`; `install_service.sh` stops/disables `visor-core.service` and installs `visor.service`; `diag_dual_usb.py:main` checks/stops/restarts `visor.service` (not `visor-core.service`).
  - `[visor-hud.service]` vs `[deploy_pizero.sh]` vs `[setup_pizero_fresh.sh]` — Three incompatible `visor-hud.service` definitions: `visor-hud.service` uses `User=pi`, `/home/pi/hud_env/bin/python3`, `/home/pi/motorcycle_assist/hud`, and sets `HUD_MIRROR=1`/`HUD_FLIP_V=0`; `deploy_pizero.sh` uses `CURRENT_USER` via `eval echo "~${CURRENT_USER}"`, `${HOME_DIR}/motorcycle_assist/venv`, `RestartSec=3`, and omits `HUD_MIRROR`/`HUD_FLIP_V`; `setup_pizero_fresh.sh` hardcodes `HOME_DIR="/home/${CURRENT_USER}"`, installs to `${HOME_DIR}/visor_hud/venv`, adds `ExecStartPre=/bin/sleep 8`, `RestartSec=5`, appends logs to `${INSTALL_DIR}/logs/hud*.log`, and omits `HUD_MIRROR`/`HUD_FLIP_V`.
  - `[setup_pizero_fresh.sh:I2C config]` — Appends `dtparam=i2c_arm_baudrate=400000` only in the `/boot/firmware/config.txt` branch, omitting it in the `/boot/config.txt` fallback (unlike `[deploy_pizero.sh]`).
  - `[diag_camera.py:test_camera]` & `[diag_camera.py:__main__]` — Passes `--tuning-file /usr/share/libcamera/ipa/rpi/pisp/imx219.json` for all camera indices (despite `[diag_dual_csi.py]` labeling Camera 1 as OV5647), hardcodes output `/home/pi5/diag_{cam_label}.jpg`, and `os.chdir()`s into `scripts/` before loading relative `"yolov8n.pt"`.
  - `[diag_dual_usb.py:main]` — Runs `sudo fuser -k -9 /dev/video0 /dev/video1 /dev/video2 /dev/video3`, hardcoding only `video0`-`video3` despite claiming support for remapped nodes like `video4`/`video6`. `[diag_dual_usb.py:test_camera]` sets `CAP_PROP_FPS=30` and `--set-parm=30` while comments/output reference `60 FPS MJPG` / `60/30fps`.
  - `[launch_visor_headless.sh]` vs `[launch_visor_visual.sh]` — Both hardcode `/home/pi5/motorcycle_assist`; headless kills `main_controller.py` and `rpicam-vid`, whereas visual kills only `rpicam-vid`.
  - `[setup_ap.sh]` — Hardcodes credentials `SSID="VISOR_System"`, `PASS="12345678"`, and does not check if `VISOR_AP` already exists before `nmcli con add`.

## Side Effects
- Installs OS/Python packages, modifies `/boot/firmware/config.txt` (or `/boot/config.txt`) and `/etc/modules`, loads `i2c-dev` (`deploy_pizero.sh`, `setup_pizero_fresh.sh`).
- Writes, enables, stops, disables, and restarts systemd units under `/etc/systemd/system/` (`deploy_pi5.sh`, `deploy_pizero.sh`, `install_service.sh`, `setup_pizero_fresh.sh`, `diag_dual_usb.py`).
- Kills processes (`main_controller.py`, `rpicam-vid`, `rpicam`, `libcamera`, V4L2 holders on `/dev/video0-3`) and writes diagnostic JPEGs (`/home/pi5/diag_*.jpg`, `/tmp/cam*_test.jpg`, `/tmp/usb_*_test.jpg`).
- Mutates `config.json` (`diag_dual_usb.py:update_config_sources`), NetworkManager connection `VISOR_AP` (`setup_ap.sh`), Bluetooth controller/SDP permissions `/var/run/sdp` (`setup_bt.sh`), and writes placeholder `hud_client.py` if missing (`setup_pizero_fresh.sh`).

## Verification
- Run: `pytest tests/`
