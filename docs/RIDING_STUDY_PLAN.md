# V.I.S.O.R. 實際道路自然騎乘驗證與路測執行計畫書 (Real-World Naturalistic Riding Validation Plan)

> 依據：**V.I.S.O.R. Real-World Naturalistic Riding Validation Study**  
> 適用版本：`V.I.S.O.R. v2.0+`（Raspberry Pi 5 + YOLOv26n Titan + 雙 IMX662 + Pi Zero 2W SH1106 HUD）  
> 核心原則：**不追求無意義累積總里程，而追求「五維情境覆蓋率（Scenario Coverage）」與「零洩漏（No Temporal Leakage）」實證嚴謹度。**

---

## 一、 研究目的（V2.0 實證階段）

1. **環境穩健性驗證**：驗證 V.I.S.O.R. 在不同道路型態、交通密度、光照與天候條件下之物件偵測穩定性、FPS 與推論延遲。
2. **建立台灣機車自然騎乘多模態資料集（TM-NRD）**：結合影像（前 120° / 後 173°）、GPS、IMU（Roll / Pitch / Yaw / 加速度）與邊緣遙測（CPU 溫度、記憶體、預警狀態）。
3. **Domain Condition 影響分析**：量化不同情境（特別是傾角 $|Roll|$ 分箱、夜間背光、高低車流）對 Precision、Recall、F1、mAP、FNR 與 Inference Latency 之影響。
4. **Before–After 域適應實證（$M_0 \rightarrow M_1$）**：透過 **Stage A (1 FPS) + Stage B (Hard Example Mining: 30% Random + 50% Hard + 20% Rare)** 微調模型並於獨立 Hold-out Test 路線驗證顯著改善。

---

## 二、 五維實驗矩陣設計（5D Experimental Matrix）

每次騎乘皆須於出發前設定或標記五維情境代碼（嚴禁騎乘中操作）：

$$\text{Scenario} = \text{RoadType} \times \text{Traffic} \times \text{Time} \times \text{Weather} \times \text{Illumination}$$

### 2.1 五類道路路線（R1–R5 Route Profiles）

> ⚠️ 法規限制：針對 125/150cc 一般重型機車，**所有路線（R1–R5）均嚴格設計於一般道路與省道，全面排除高速公路及快速公路。**

| 路線代號 | 道路型態 | 北部示範路段（建議規劃） | 單趟里程 | 核心驗證目標 |
| :---: | :--- | :--- | :---: | :--- |
| **R1** | 都會高密度混合交通 (`Urban Mixed`) | 板橋－新埔－江子翠－新板特區（文化路、民生路、縣民大道、中山路、四川路迴圈） | 10–15 km | 機車群聚、汽機車混流、公車靠站、計程車切入、待轉區遮蔽、FCW/BSD |
| **R2** | 住宅／巷弄低速路線 (`Local Road`) | 板橋住宅區 $\rightarrow$ 土城住宅區 $\rightarrow$ 學校周邊 $\rightarrow$ 傳統市場周邊 | 8–12 km | Cluttered Background 下的 **False Positive Rate (FPR)**（招牌、騎樓、違停、行人） |
| **R3** | 郊區中速道路 (`Suburban Arterial`) | 土城－三峽方向一般省道／台 3 線沿線路段 | 20–30 km | 較高巡航車速、大車增加、遠距離 **Small Object Detection** 與尺度快速變化 |
| **R4** | 山區／曲線道路 (`Curved & Mountain`) | 深坑－石碇－平溪一般道路 或 三峽周邊山區一般道路 | 20–30 km | 讓 IMU 傾角成為實驗變項：分析 `Recall = f(|Roll|)`（`0–5°`, `5–10°`, `10–15°`, `>15°`） |
| **R5** | 夜間／低照度重複路線 (`Night & Low-Light`) | **固定重複 R1 或 R3 同一路段**（分別於 14:00 / 18:00 / 21:00 各騎一次） | 10–15 km | 控制 RoadType 不變，比較 `Daylight -> Dusk -> Night` 炫光、LED 看板與車牌反光影響 |

### 2.2 六種時段區間（T1–T6 Time Slots）

將「時段」與「車流密度」分離分析（例如 T5 夜間車多、T6 深夜低車流）：

| 代號 | 時段 | 研究意義與光照特徵 |
| :---: | :--- | :--- |
| **T1** | `06:00–08:00` | Dawn / 清晨低角度日光與晨間轉換期 |
| **T2** | `08:00–10:00` | Morning peak / 上班尖峰高密度機車流 |
| **T3** | `12:00–14:00` | Strong daylight / 正午強直射陽光與路面強反光 |
| **T4** | `16:30–18:30` | Backlight + evening peak / 西曬大逆光 + 黃昏下班尖峰 |
| **T5** | `19:00–21:00` | Night traffic / 夜間高車流、車燈炫光（Glare）與霓虹看板 |
| **T6** | `22:00–24:00` | Low traffic / 深夜低車流與純低照度路燈環境 |

### 2.3 五級天候與機會主義採樣（W0–W4 Risk-aware Hybrid Acquisition）

採用 **Opportunistic Natural Weather Sampling**：

| 代號 | 天候分類 | 路測執行準則 |
| :---: | :--- | :--- |
| **W0** | `Sunny`（晴天） | 正常執行 R1–R5 |
| **W1** | `Cloudy`（陰天） | 正常執行 R1–R5 |
| **W2** | `Light Rain`（毛毛雨 / 小雨） | 正常小心執行（驗證微水霧與雨衣騎士） |
| **W3** | `Moderate Rain`（中雨） | 僅於能見度與路況安全允許下執行，低於門檻即中止 |
| **W4** | `Post-rain / Wet Road`（雨後濕地） | 優先捕捉夜間/黃昏積水地面鏡面反光（測試防誤報） |
| 🚫 禁止 | 豪雨、颱風、濃霧、強陣風 | **嚴禁實車路測**，極端惡劣天候統一由合成增強（Synthetic Data）補足 |

### 2.4 車流密度操作性定義（Traffic Density Operational Definition）

不使用主觀感受，直接由 `TripLogger` 統計每秒平均有效偵測物件數 $\text{TrafficDensity} = \frac{1}{N}\sum_{t=1}^{N} N_{\text{vehicle}, t}$：
- **初始門檻**：`Low (< 5)`、`Medium (5–15)`、`High (> 15)`
- **實驗後分佈法**：使用 `tools/mine_hard_examples.py` 依全體樣本經驗分佈計算 $P_{33}$ 與 $P_{66}$ 分位數（`Low < P33`、`Medium = P33–P66`、`High > P66`）。

---

## 三、 30 趟有效騎乘排程與資料分割規劃（30-Ride Target）

- **總目標規模**：`5 Routes × 6 Time Slots = 30 趟有效騎乘`（每趟 30–45 分鐘、15–20 km，總計 **20–25 小時 / 450–600 km**）。
- **嚴格資料集分割（Split by Ride，嚴禁同影片跨集切分以防 Temporal Leakage）**：
  - **Training Set（18 趟 / 60%）**：用於 Stage A + B 抽幀與困難樣本微調。
  - **Validation Set（6 趟 / 20%）**：用於微調收斂與超參數挑選。
  - **Hold-out Test Set（6 趟 / 20%）**：**完全不參與任何訓練與調整**（含至少一條 Hold-out 路線）。

### Phase 0–6 執行里程碑檢核表

- [ ] **Phase 0（Pilot Test / 3–5 趟）**：驗證雙鏡頭錄影、GPS 校時、IMU `roll` 寫入、Pi 5 散熱（`< 80°C`）、電源續航與藍牙/UDP 穩定性。
- [ ] **Phase 1（Baseline Validation / 完成 30 趟）**：全程使用基準模型 $M_0$ 收集完整 `trips/*.csv` + `*_meta.json` 與錄影。
- [ ] **Phase 2（Error Analysis & Mining）**：執行 `python tools/mine_hard_examples.py --split-rides` 產出 FP / FN / Low-Conf / High-Roll / Rare 清單。
- [ ] **Phase 3（Dataset Expansion）**：針對挖掘出的困難樣本（`30% random + 50% hard + 20% rare`）進行人工複核標註並上傳至 Cloudflare R2。
- [ ] **Phase 4（Domain Fine-tuning）**：訓練產出域適應模型 $M_1$（對比 $M_0$）。
- [ ] **Phase 5 & 6（Hold-out Test & 統計分析）**：在 Dashboard 查看 Scenario-wise Performance Matrix（Weather × Illumination × Traffic × RoadType × Lean Angle）。

---

## 四、 道路實驗安全標準作業程序（Safety SOP）

每次發車前，騎士與測試團隊必須逐項確認以下條目：

1. **禁止行進中操作（Hands-Free Enforcement）**：騎士在車輛發動行駛期間**絕對禁止觸控手機 App 或 Pi 5 / HUD 硬體**。所有錄影啟動、Metadata 設定與狀態監控均於靜止起步前完成並由後台自動記錄。
2. **硬體固定與電源檢查**：出發前確認前後鏡頭支架鎖緊不晃動、散熱風扇轉動正常、UPS/行動電源電量充足、SD 卡剩餘空間 `>= 10 GB`。
3. **天候與能見度停損機制**：遇到能見度驟降、積水打滑風險、強陣風或豪雨時，**立即停靠安全處並中止本次實驗**。
4. **自然發生原則（Natural Occurrence Only）**：嚴禁刻意製造急煞、惡意剪線（Cut-in）、逼車或高風險超車來「誘發警報」。所有危險案例皆採自然騎乘事件。
5. **雙備援數據記錄確認**：確認 App 藍牙已連線且 `trip_logger` 啟動後再起步，騎乘結束停妥車輛後再停止路測。

---

## 五、 Before–After ($M_0$ vs $M_1$) 核心評估對比模板

| 評估指標 (Metric) | $M_0$ (微調前實車基準) | $M_1$ (Hard Example 微調後) | 改善幅度 (Improvement) |
| :--- | :---: | :---: | :---: |
| Precision | — | — | — |
| Recall | — | — | — |
| F1-Score | — | — | — |
| mAP@50 | — | — | — |
| mAP@50:95 | — | — | — |
| False Negative Rate (FNR) | — | — | — |
| False Positive Rate (FPR) | — | — | — |
| Edge FPS (Pi 5) | — | — | — |
| Inference Latency (ms) | — | — | — |

> **場景矩陣重點切分**：`Weather (Sunny / Rain)` × `Illumination (Day / Night)` × `Traffic (Low / Medium / High)` × `Road (Urban / Suburban / Mountain)` × `|Roll| (0-5° / 5-10° / 10-15° / >15°)`。
