# V.I.S.O.R. 2.0 跨系統開發規劃書（Raspberry Pi 5 × Raspberry Pi Zero 2W × Windows 開發端）

> **規劃基準**：本文件依據本次 `egm-bootstrap` 掃描產出之 18 份 v1.0 `EGM.md` 架構合約（見根目錄 [EGM.md](../EGM.md)）與實測原始碼稽核結果撰寫。  
> **核定開發工作流**：以 **Windows 本機為主開發端**（含 PC 虛擬模擬器與單元/合約測試），搭配 **單一統一指令同步部署至 Pi 5 與 Pi Zero 2W**。  
> **版本保護基準**：目前分支 `feat/v2-upgrade`，穩定回滾快照為 Git tag `v1.0-stable`。

---

## 一、v1.0 架構掃描發現與跨系統痛點清單（已驗證實證）

以下所有項目皆為直接從現有原始碼核對確認之事實，並非推測：

### 1.1 Systemd 服務、使用者帳號與部署路徑分裂
| 問題面向 | 衝突檔案與實證位置 | 影響 |
| :--- | :--- | :--- |
| Pi 5 服務名稱與入口分裂 | 根目錄 `visor.service`（`User=pi5`, `run.sh`, `KillMode=mixed`）vs `scripts/visor-core.service`（`launch_visor_headless.sh`, `RestartSec=10`）vs `scripts/deploy_pi5.sh`（直接啟動 `main_controller.py`）vs `scripts/install_service.sh`（停用 `visor-core.service` 並改裝 `visor.service`）vs `scripts/diag_dual_usb.py`（僅管控 `visor.service`） | 不同腳本操作不同服務名稱，重開機或診斷腳本可能造成雙重啟動或無法正確重啟主控。 |
| `scripts/deploy_pi5.sh` 語法缺陷 | `scripts/deploy_pi5.sh:14-22` 的多行 `sudo apt-get install -y` 缺少行尾 `\` 續行符號；另 `deploy_pi5.sh` 與 `setup_bt.sh` 為 CRLF 換行 | 在全新 Pi 5 上執行安裝會直接將套件名當成獨立指令執行而失敗。 |
| Pi Zero 2W 三套不相容服務定義 | `scripts/visor-hud.service`（`User=pi`, `/home/pi/hud_env`, `/home/pi/motorcycle_assist/hud`, 設 `HUD_MIRROR=1`/`HUD_FLIP_V=0`）vs `scripts/deploy_pizero.sh`（動態 `CURRENT_USER`, `${HOME_DIR}/motorcycle_assist/venv`, 未設 `HUD_MIRROR`/`HUD_FLIP_V`）vs `scripts/setup_pizero_fresh.sh`（`${HOME_DIR}/visor_hud/venv`, `ExecStartPre=/bin/sleep 8`, 未設 `HUD_MIRROR`/`HUD_FLIP_V`） | 導致 `deploy_to_pizero.py:118` 被迫把 `hud_client.py` 同時複製到 `/home/visor_hud/motorcycle_assist/hud/` 與 `/home/visor_hud/visor_hud/hud/` 兩處。 |
| I2C 400kHz 設定不一致 | `scripts/setup_pizero_fresh.sh` 僅在 `/boot/firmware/config.txt` 分支追加 `dtparam=i2c_arm_baudrate=400000`，遺漏 `/boot/config.txt` 備援分支（`deploy_pizero.sh` 兩邊皆有） | 舊版映像檔無法啟用 400kHz I2C 高速模式，影響 SH1106 20 FPS 更新流暢度。 |
| `run.sh` trap 失效與硬編碼 | `run.sh:68` 使用 `exec python3 -u main_controller.py "$@"` 覆蓋 shell 程序，導致第 66 行 `trap` 永不觸發；第 39–41 行硬編碼 `/dev/video0`、`/dev/video2`；`visor_bt_agent.py` 於 venv 啟動（可能缺少系統 `python3-dbus`/`gi`） | 停止服務時必須完全依賴 `visor.service` 的 `KillMode=mixed`，且相機節點重排時初始化會對錯裝置。 |

### 1.2 部署工具分裂、漏檔與非互動中繼風險
| 腳本 | 同步範圍與已知問題 |
| :--- | :--- |
| `deploy.ps1` | 僅推播 **14 檔**，漏掉 `trip_logger.py`、`config_loader.py`、`visor_bt_agent.py`、`communication/{udp_broadcaster,udp_listener,websocket_server}.py`、`vision/{recorder,sensor_sim}.py`、`YOLOv26_DEMO/{engine_lstr,engine_ufld}.py` 與所有權重；亦未對 `visor_bt_agent.py` 執行 `chmod +x`。 |
| `deploy_to_pi5.py` | 同步 30 項檔案，但以 **30 次獨立 `scp`** 逐一上傳（慢、無 SHA-256 校驗、無刪除同步）；第 125 行 `mkdir -p` **遺漏 `scripts` 與 `models/lstr_180x320`**，新機首次部署會失敗；未將 `visor.service` 複製至 `/etc/systemd/system/`，且未對 `scripts/diag_dual_usb.py`、`scripts/install_service.sh` 設可執行權限。 |
| `deploy_to_pizero.py` | 僅能上傳單一 `hud_client.py`，無法同步未來共用協定模組（如 `visor_protocol/`）；第 126 行使用 `ssh -t` 重啟服務，在 `deploy_to_pi5.py` / `deploy.ps1` 的非互動 subprocess / SSH 中繼呼叫下容易失敗。 |

### 1.3 相依套件未隔離與未鎖版
- 根目錄 `requirements.txt` 僅列出 5 個未鎖版本套件（`opencv-python`、`numpy`、`ultralytics`、`scipy`、`websockets`）。
- 遺漏 Pi 5 執行期必要套件：`psutil`（`main_controller.py:9`）、`onnxruntime`、`dbus`/`gi`（`visor_bt_agent.py:2-5`，屬系統套件）。
- 未拆分 Pi 5 與 **Pi Zero 2W（512MB RAM）** 的依賴清單；Pi Zero 2W 僅需 `luma.oled` + `Pillow` 與標準函式庫，絕不應安裝 `opencv-python`/`ultralytics`/`numpy`。

### 1.4 硬體強耦合阻礙 Windows 本機完整模擬
- `hud/hud_client.py` 頂層直接 `from luma.core.interface.serial import i2c` 與 `from luma.oled.device import sh1106, ssd1306`，在 Windows 開發端無法直接匯入或測試渲染邏輯。
- `tools/hud_simulator.py` 僅每秒發送假心跳至 `127.0.0.1:5006`，缺乏 128×64 虛擬 OLED 視覺化視窗與雙向 UDP 封包/序號掉包/指令驗證能力。
- `main_controller.py:328-347` 的 `system_power target='pi5'` 缺少 `os.name != 'nt'` 保護（相較之下 `pkill` 與 `sudo date -s` 已有保護）；`main_controller.py:1175-1179` 在 async `main_loop` 內直接執行阻塞式 `cv2.imshow`/`waitKey`。

### 1.5 跨節點通訊協定未版本化與設定漂移
- UDP `:5005`（遙測/控制）、UDP `:5006`（HUD 心跳）、WebSocket `:8765`、BT RFCOMM Ch.1 各自手刻 JSON dict，缺乏共用 Schema 與 `proto_ver` 欄位。
- `main_controller.py:1090` 設定 `payload['alert']=1` 僅限 `front`/`rear` danger，而 `main_controller.py:1131` 設定 `hud_payload['alert']=1` 包含左右盲區；初始開機封包（行 181）、無影格時（行 991）與 `test_hud_pulse`（行 571）繞過精簡 `hud_payload`。
- `config.json:48` 設 `hud_config.flip_v=false`，但 `main_controller.py:169` 備援預設為 `True`；`config_loader.py` 的 `DEFAULT_CONFIG` 仍停留在 `yolov8n.pt` / `focal_length=800` 且缺少 `hud_config`、`source_front/rear`、`imgsz`、`rect`、`lane_model`；`config.json` 的 `conf_threshold` 與 `thresholds` 並未傳入 `VisorCore`。
- **順帶記錄（供 2.0 另一條工作線修正）**：`dashboard/worker/src/index.ts` 的 `handleDbQuery` 在無 JWT 時未拒絕匿名請求、`handleSendSos` 未驗證呼叫端 JWT、`upsert` 單欄 `ON CONFLICT` 不相容 `day_ride`/`month_ride` 複合唯一鍵；`www/js/app.jsx` 有 `cameraAlert` TDZ 風險與 `total_breaking`/`braking` 欄位混用；`www/lib/js/GeoUtils.js:calculateBearing` 第二項誤寫 `cos(lat1)*sin(lat2)`（應為 `sin(lat1)*cos(lat2)`）；`YOLOv26_DEMO/engine_lstr.py` 與 `engine_ufld.py` 存在 BGR 未轉 RGB 與例外邊界問題；`train_5060.py` 僅輸出 `.pt` 未匯出 `config.json` 所需的 `.onnx`；`engine_roboflow.py`/`main_demo.py`/`prepare_data.py` 含硬編碼 API Key。

---

## 二、v2.0 跨硬體節點架構矩陣

```mermaid
flowchart TB
    subgraph DevPC["Windows 開發端 (Python 3.12 + Node.js)"]
        Code["單一 Monorepo (motorcycle_assist)"]
        SimCore["main_controller.py --demo --hud-host 127.0.0.1"]
        SimHUD["python -m hud.hud_client --virtual-oled"]
        Tests["pytest tests/ (協定/單元/模擬合約測試)"]
        Deploy["tools/visor_deploy.py (tar.gz over SSH + SHA-256)"]
        SimCore -->|"UDP Loopback :5005"| SimHUD
        SimHUD -->|"UDP Loopback :5006"| SimCore
    end

    subgraph Shared["零依賴共用協定層 (visor_protocol/)"]
        Proto["schema.py / codec.py / constants.py (proto_ver=2)"]
    end

    subgraph Pi5["Raspberry Pi 5 Core (192.168.4.1 AP)"]
        Svc5["visor-core.service (唯一真源)"]
        V5["venv (requirements/pi5.txt + system dbus/gi)"]
        Svc5 --> V5
    end

    subgraph PiZero["Raspberry Pi Zero 2W HUD (192.168.4.x STA)"]
        Svc0["visor-hud.service (唯一真源, 512MB RAM 嚴格瘦身)"]
        V0["venv (requirements/pizero.txt: luma.oled + Pillow)"]
        OLED["1.3 吋 SH1106 (預設) / 0.96 吋 SSD1306 (I2C 400kHz)"]
        Svc0 --> V0 --> OLED
    end

    subgraph AppCloud["行動端 & 雲端"]
        App["Cordova App (www/)"]
        CF["Cloudflare visor-api + D1 visor-db"]
        App <-->|"HTTPS"| CF
    end

    Code --> Shared
    Deploy -->|"SSH tar.gz (直連)"| Pi5
    Deploy -->|"SSH 直連 或 經 Pi 5 Relay"| PiZero
    Pi5 -->|"UDP :5005 Unicast 20Hz / Bcast 1Hz"| PiZero
    PiZero -->|"UDP :5006 Heartbeat 2.0s + CMD ACK"| Pi5
    Pi5 <-->|"WS :8765 / BT RFCOMM Ch.1"| App
```

| 節點 | 硬體 / OS 邊界 | Python 環境與依賴層 | 負責模組 | 網路角色 / 服務名稱 |
| :--- | :--- | :--- | :--- | :--- |
| **Windows 開發端** | x64 / Windows 11 / PowerShell 5.1 | Python 3.12 + `requirements/dev-win.txt`；Node.js (`npm run build`) | 開發、模擬器、合約測試、單一部署器 `tools/visor_deploy.py` | Loopback `127.0.0.1:5005/5006/8765` |
| **Raspberry Pi 5 Core** | ARM64 Cortex-A76 / 8GB RAM / Raspberry Pi OS Bookworm | `venv` (`--system-site-packages` 存取 `python3-dbus`/`gi`) + `requirements/pi5.txt` | `main_controller.py`, `vision/`, `YOLOv26_DEMO/`, `communication/`, `visor_protocol/`, `trip_logger.py`, `visor_bt_agent.py` | Wi-Fi AP `VISOR_System` (`192.168.4.1/24`), 服務 `visor-core.service`（統一單一名稱，或保留 `visor.service` 並淘汰另一個 — 建議固定單一 `visor.service`） |
| **Raspberry Pi Zero 2W HUD** | ARM64/32 Cortex-A53 / **512MB RAM** / Raspberry Pi OS Lite | 輕量 `venv` + `requirements/pizero.txt`（零 OpenCV/NumPy/Torch） | `hud/`, `visor_protocol/` | AP Client (`192.168.4.60` 靜態/DHCP 保留), 服務 `visor-hud.service`, I2C `0x3C` 400kHz |
| **Mobile App** | Android (Cordova 14) | `esbuild` -> `www/js/app.bundle.js` | `www/` | WS `:8765` / BT RFCOMM Ch.1 / HTTPS Cloudflare |
| **Cloud Backend** | Cloudflare Workers + D1 (+ R2) | TypeScript (`dashboard/worker/`) | `dashboard/` | `visor-api` + `visor-db`（`nr_collection_todos`、`device_case`） |

---

## 三、跨系統共用協定層（`visor_protocol/`）與依賴分層

### 3.1 純標準函式庫套件 `visor_protocol/`（零第三方依賴）
目標：Pi 5、Pi Zero 2W 與 Windows 開發端共同匯入同一份協定定義，杜絕欄位名稱漂移與版次錯配。

```text
visor_protocol/
├── __init__.py       # 匯出 PROTO_VERSION = 2 與核心 dataclass / codec
├── constants.py      # 埠號 (5005/5006/8765)、逾時 (5.0s/8.0s/10.0s)、OLED 型號列舉、警告等級
├── schema.py         # TelemetryPacket, HudHeartbeatPacket, SystemCommandPacket, CommandAckPacket
└── codec.py          # encode_packet() / decode_packet()（支援 v1 舊封包向下相容）
```

**關鍵設計規範**：
1. **協定版本檢查 (`proto_ver: 2`)**：所有 UDP 封包強制帶 `proto_ver` 與 `seq`；`HudClient` 收到未知或較低版次時於 `HudHeartbeatPacket` 回報 `proto_ver`，供 Pi 5 與部署健康檢查自動偵測雙機版次不一致。
2. **控制指令可靠確認 (`cmd_id` + ACK)**：針對 `shutdown`、`set_hud_config`、`test_hud_pulse` 等高優先指令，取代目前「盲射 5 次 UDP」模式，改為攜帶 `cmd_id`；Pi Zero 2W 收到後立即透過 `:5006` 回傳 `CommandAckPacket(cmd_id, ok, reason)`，Pi 5 在未收到 ACK 前最多重試 3 次（間隔 150ms）。
3. **單一警戒映射真源**：統一 `alert` 與 `warning.level` 定義（`safe`/`caution`/`warning`/`danger`），消除 `main_controller.py:1090` 與 `:1131` 的雙重語意分歧。
4. **體積預算**：`TelemetryPacket` 序列化後嚴格限制 `< 512 bytes`（不含除錯欄位），避免 IP 分片並維持 2.4GHz 射頻共存效率。

### 3.2 依賴清單分層（`requirements/`）
| 檔案 | 安裝目標 | 內容原則 |
| :--- | :--- | :--- |
| `requirements/base.txt` | 所有節點 | 保留未來共用的極簡套件（目前協定層零依賴，可空置或僅含共用工具）。 |
| `requirements/pi5.txt` | Pi 5 Core | `opencv-python-headless`（無桌面時）或 `opencv-python`、`numpy`、`onnxruntime`、`scipy`、`websockets`、`psutil`（`ultralytics` 選配至 `ml-train.txt`）。全部鎖定相容版本範圍。 |
| `requirements/pizero.txt` | Pi Zero 2W | **嚴格僅含** `luma.oled>=3.13.0`、`Pillow>=10.0.0`（保護 512MB RAM 與 SD 卡空間）。 |
| `requirements/dev-win.txt` | Windows PC | 包含 `-r pi5.txt`、`Pillow`、`pytest`、`pytest-timeout`（與選配 `ultralytics` / `matplotlib` 供訓練與標定圖生成）。 |

---

## 四、Windows 本機模擬與雙機迴圈測試工作流（HAL 解耦）

### 4.1 OLED 顯示後端抽象層 (`hud/display_backend.py`)
將硬體依賴從 `hud/hud_client.py` 頂層移出（lazy import `luma.oled`），提供統一介面：
- **`DisplayBackend` (Protocol / ABC)**：`display(image_1bit)`, `set_contrast(val)`, `set_invert(enabled)`, `clear()`, `close()`。
- **`LumaOledBackend`**（Pi Zero 2W 實體模式）：延遲匯入 `luma.core` 與 `luma.oled`，支援 `SH1106`（預設）/ `SSD1306`、`0x3C`/`0x3D` 自動探測與動態切換。
- **`VirtualOledBackend`**（Windows / 無頭測試模式）：
  - **GUI 模式 (`--virtual-oled`)**：使用 Python 內建 `tkinter` 將 `128×64` 1-bit `PIL.Image` 放大 4×（`512×256`）即時顯示，支援熱鍵切換 `mirror`、`flip_v`、`SH1106/SSD1306` 視覺邊框與 `invert` 反白，零額外第三方 GUI 依賴。
  - **Headless 模式 (`--headless` / pytest)**：僅在記憶體保存 `last_frame`、`invert_state`、`contrast`、`frame_count`，支援自動化斷言與快照輸出。
- **跨平台安全防護**：所有 OS 關機指令（`main_controller.py` `system_power` 與 `hud_client.py` `shutdown`）與 `sudo date -s` 統一封裝進 OS guard helper；在 Windows 或 `--virtual-oled` 模式下僅記錄模擬 log，**絕不執行系統關機**。

### 4.2 Windows 一鍵本機雙節點聯調流程
```powershell
# 終端 1：啟動 Pi 5 Core 模擬（使用範例影片 + 導向 loopback，不干擾區域網路）
python main_controller.py --demo --hud-host 127.0.0.1

# 終端 2：啟動 Pi Zero 2W HUD 虛擬視窗（128x64 放大 4x，即時驗證鏡像/警示/斷訊動畫）
python -m hud.hud_client --virtual-oled --port 5005

# 自動化回歸與協定合約測試（CI / 部署前強制把關）
pytest tests/ -v
```

---

## 五、統一單一部署工具鏈與單一真源 Systemd

### 5.1 統一部署器 `tools/visor_deploy.py`（取代 3 份舊腳本）
以單一 JSON/TOML manifest（`deploy/manifest.json`）定義各目標節點需同步之檔案、目錄、權限、服務名與模型清單，徹底消除 `deploy.ps1` / `deploy_to_pi5.py` / `deploy_to_pizero.py` 分裂與漏檔：

- **傳輸最佳化**：在記憶體中將目標檔案打包為 `tar.gz` 並計算各檔 SHA-256，透過 **單一 SSH stdin pipe** 串流解壓至遠端（相較 30 次獨立 `scp`，部署耗時可從數十秒降至 2–3 秒，且不會漏建 `scripts/` 或 `models/lstr_180x320/` 等子目錄）。
- **標準化 CLI**：
  ```powershell
  python tools/visor_deploy.py --target all --code-only    # 平日開發最常用：秒級同步 Pi 5 + Pi Zero 2W
  python tools/visor_deploy.py --target pi5 --with-models  # 含 ONNX/LSTR 模型權重同步
  python tools/visor_deploy.py --target pizero             # 僅更新 Pi Zero 2W (含 visor_protocol/)
  python tools/visor_deploy.py --target all --dry-run      # 僅列印檔案差異與 SHA-256，不寫入遠端
  ```
- **自動中繼 (SSH ProxyJump / Relay)**：當 Windows 開發機無法直連 `192.168.4.60`（Pi Zero 2W）時，自動透過 Pi 5（`192.168.4.1`）以 `ssh -J pi5@192.168.4.1` 或無 `-t` 互動旗標的批次中繼模式同步與重啟 `visor-hud.service`，根治先前 `ssh -t` 在 subprocess 下失敗之問題。
- **部署後自動化健康檢查 (Post-Deploy Gate)**：
  1. 確認遠端 `systemctl is-active <service>` 為 `active`。
  2. 讀取 `journalctl -u <service> -n 15 --no-pager` 若啟動崩潰立即回報非零退出碼。
  3. 雙機同時部署 (`--target all`) 時，驗證 Pi 5 已收到 Pi Zero 2W `:5006` 心跳且雙方回報相同的 `proto_ver`。

### 5.2 單一真源 Systemd 範本（`deploy/systemd/`）
消除目前散落在根目錄與 `scripts/` 之間的多重衝突單位檔，固定單一命名與路徑契約：
- **Pi 5 統一規範**：固定使用者 `pi5`、路徑 `/home/pi5/motorcycle_assist`、服務名 `visor.service`（停用並移除舊 `visor-core.service` 產生邏輯）；將 `run.sh` 改為 `#!/usr/bin/env bash` 強制 LF 換行，並移除 `exec` 前無法觸發的死 `trap`（交由 `systemd` `KillMode=mixed` 管理生命週期）。
- **Pi Zero 2W 統一規範**：固定單一目錄 `/home/visor_hud/motorcycle_assist`（透過 `deploy/manifest.json` 參數化 `hud_user`，不再複製雙份檔案到 `visor_hud/hud/`）；統一顯式設定 `Environment="OLED_MODEL=SH1106"`、`Environment="HUD_MIRROR=1"`、`Environment="HUD_FLIP_V=0"`，並於 `deploy/pizero_bootstrap.sh` 確保 `/boot/firmware/config.txt` 與 `/boot/config.txt` 兩分支皆啟用 400kHz I2C。
- **部署時同步安裝 Systemd Unit**：每次 `visor_deploy.py --install-service` 明確將 `deploy/systemd/*.service` 寫入 `/etc/systemd/system/` 再執行 `systemctl daemon-reload`。

---

## 六、v2.0 分階段實施路線圖（Phase 1 – Phase 4）

| 階段 | 核心工作項目 | 驗收條件（指令 / 檢查） | 風險與回滾保護 |
| :--- | :--- | :--- | :--- |
| **Phase 1：地基收斂與跨平台安全（優先）** | 1. 補齊 `requirements/{base,pi5,pizero,dev-win}.txt` 並修正 `scripts/deploy_pi5.sh` 續行與 LF 換行。<br>2. 統一 `deploy/systemd/visor.service` 與 `visor-hud.service`（消除 3 套 Pi Zero 服務定義）。<br>3. `config_loader.py` 對齊 `config.json` 真實預設值（`SH1106`, `flip_v=false`, `yolo26n_tw_titan.onnx`）並將 `conf_threshold`/`thresholds` 傳入 `VisorCore`。<br>4. 為 `main_controller.py` `system_power` 補上 `os.name != 'nt'` 保護。 | `pytest tests/` 全綠；`bash -n scripts/*.sh` 無語法錯誤；Windows 下執行 `system_power` 不呼叫 Linux 指令。 | 獨立 commit 於 `feat/v2-upgrade`，可隨時對照 `v1.0-stable` 回滾。 |
| **Phase 2：HAL 與 Windows 虛擬 OLED 模擬** | 1. 拆分 `hud/display_backend.py`（`LumaOledBackend` / `VirtualOledBackend`）。<br>2. `hud/hud_client.py` 支援 `--virtual-oled` 與 `--headless`，`luma` 改為 lazy import。<br>3. `main_controller.py` 新增 `--hud-host` 參數供本機 loopback 聯調。 | Windows 終端雙開 `--demo --hud-host 127.0.0.1` + `--virtual-oled` 正常顯示 128×64 畫面且無 `luma` ImportError；新增無頭渲染單元測試通過。 | 預設無參數啟動仍走 `LumaOledBackend` + `SH1106`，與 Pi Zero 2W 行為完全相容。 |
| **Phase 3：共用協定層 `visor_protocol/`** | 1. 建立零依賴 `visor_protocol/`（`proto_ver=2`、`TelemetryPacket`、`HudHeartbeatPacket`、`SystemCommandPacket` + `CommandAckPacket`）。<br>2. `communication/udp_broadcaster.py`、`udp_listener.py`、`hud/hud_client.py` 改走共用 codec（保留解碼 v1 舊封包相容期）。<br>3. 統一 `alert` 與 `warning.level` 映射規則，並修正 `hud_payload` 漏套用路徑。 | 新增 `tests/test_protocol_contract.py` 驗證編解碼、掉包偵測、ACK 重試、`proto_ver` 檢查與 `<512B` 封包上限。 | Codec 支援 v1 讀取 fallback，單邊升級時不中斷顯示。 |
| **Phase 4：統一部署器 `tools/visor_deploy.py` 與安全修復** | 1. 建立 `deploy/manifest.json` 與 `tools/visor_deploy.py`（`tar.gz` over SSH、SHA-256、無 `-t` Relay、健康檢查）。<br>2. 棄用/導流舊 `deploy.ps1`、`deploy_to_pi5.py`、`deploy_to_pizero.py`。<br>3. 另行排程修復本報告 §1.5 記錄之 Worker 安全/複合鍵 `upsert`、`GeoUtils.calculateBearing`、`app.jsx` TDZ/typo 與 `train_5060.py` ONNX 匯出。 | `python tools/visor_deploy.py --target all --dry-run` 通過；實機連上 `VISOR_System` 後一鍵部署 `--target all --code-only` 並通過心跳/版本檢查。 | 舊腳本先標記 `[DEPRECATED]` 保留至實機驗證完成後再移除。 |

---

## 七、相關合約索引
- 根目錄總覽：[EGM.md](../EGM.md)
- 通訊與硬體核心：[communication/EGM.md](../communication/EGM.md)、[vision/EGM.md](../vision/EGM.md)、[hud/EGM.md](../hud/EGM.md)、[YOLOv26_DEMO/EGM.md](../YOLOv26_DEMO/EGM.md)
- 維運與工具：[scripts/EGM.md](../scripts/EGM.md)、[tools/EGM.md](../tools/EGM.md)
- 行動端與雲端：[www/EGM.md](../www/EGM.md)、[www/js/EGM.md](../www/js/EGM.md)、[www/lib/js/EGM.md](../www/lib/js/EGM.md)、[dashboard/EGM.md](../dashboard/EGM.md)、[dashboard/worker/src/EGM.md](../dashboard/worker/src/EGM.md)
- 展示與標定：[live_demo/EGM.md](../live_demo/EGM.md)、[live_demo/calibration/EGM.md](../live_demo/calibration/EGM.md)、[showcase/EGM.md](../showcase/EGM.md)
