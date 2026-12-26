# www/js

## Overview
First-party client application scripts for the V.I.S.O.R. MK-XXV Cordova mobile/web dashboard. `app.jsx` is the primary React UI source compiled into `app.bundle.js` by `../build.mjs`; `app.js` is a standalone minimal JSX dashboard variant; `index.js` is the Apache Cordova `deviceready` bootstrap. Generated bundle `app.bundle.js` and test files (`AuthService.test.js`, `GeoUtils.test.js`) are excluded from this contract.

## Interface
- `app.jsx`:
  - Supabase client bindings: `supabaseUrl`, `supabaseKey`, `_supabase` (`window.supabase.createClient`).
  - Audio helpers: `window._visorAudioCtx`, `initAudioContext()`, `playWarningSound(type = 'warning', repeat = 1)` (`danger`, `pass`, `overspeed`, `sos`, default `warning`; spacing special-case for `radar`).
  - AI helper: `callAI(prompt, systemInstruction = "")` (OpenRouter `deepseek/deepseek-r1-0528:free` or Gemini `gemini-2.5-flash`).
  - Data & helpers: `BUILT_IN_CAMERAS` (4 fallback records), `toPascalCase(str)`, `safeMarkdown(text)`, `QUICK_REPLIES`, `thirtyDays()`, `thirtyD`.
  - React components: `Icon`, `EdgeLightingOverlay`, `SpeedCameraAlert` (`React.memo`), `SOSButton` (`React.memo`), `NavButton` (`React.memo`), `ToastNotification`, `LeafletMap` (`React.memo`), `AIReportCard`, `AIChatModal`, `HUDPreview`, `EventCalendar` (`React.memo`), `TerminalConsole` (`React.memo`), `App`.
  - Hardware command payloads sent by `App` over WebSocket/Bluetooth: `{ action: "set_hud_config", config }`, `{ action: "set_sentry", enabled }`, `{ action: "set_exhibition", enabled }`, `{ action: "system_power", target }`.
- `app.js`:
  - Minimal standalone dashboard exporting top-level globals `Recharts`, `window._visorAudioCtx`, `initAudioContext()`, `playWarningSound(type = 'warning', repeat = 1)`, `callAI(prompt, systemInstruction = "")`, `Icon`, `EdgeLightingOverlay`, `App`, `root`.
- `index.js`:
  - `onDeviceReady()` registered on `document`'s `deviceready` event.

## Invariants
- `[app.jsx:playWarningSound]`, `[app.js:playWarningSound]`: Returns immediately if `window._visorIsMuted` is truthy.
- `[app.jsx:App]`: Swipe tab navigation across `['stats', 'hud', 'home', 'events', 'settings']` requires `|deltaX| >= 50`, `|deltaX| > |deltaY| * 1.3`, and `deltaTime < 450` ms; ignores gestures starting inside `.leaflet-container`, `input[type="range"]`, `.no-swipe`, `.modal-content`, or `.overflow-x-auto`.
- `[app.jsx:ToastNotification]`, `[app.jsx:addNotification]`: Deduplicates identical `(title, message)` alerts, keeps at most 3 items (`.slice(-3)`), sets `isClosing: true` at 4600 ms, and removes at 5000 ms.
- `[app.jsx:handleToggleDetection]`: Only finalizes and records a ride if elapsed time exceeds `3000` ms.
- `[app.jsx:analyzeOverspeed]`: Flags `point.speed > point.limit`; penalty is `2^(floor(duration / 5) + 1)`.
- `[app.jsx:analyzeTilt]`: Flags signed `point.tilt >= 40` (does not apply `Math.abs`); penalty is `5^(floor(duration / 5) + 1)`.
- `[app.jsx:analyzeBraking]`: Flags `(prevPoint.speed - currentPoint.speed) / timeDiff >= 10` for `timeDiff > 0`; penalty is `count * 3`.
- `[app.jsx:finalizeRide]`: `finalScore = Math.max(0, 100 - totalPenalty)`; aborts if no points or missing first/last `.time`; prunes `localStorage['ride_history']` items carrying `.timestamp` older than 7 days.
- `[app.jsx:RealDataDashboard]`: Excludes records with timestamp `< 946684800000` ms (2000-01-01 UTC) and records with `class === 'normal' && maxspeed === 0`.
- `[app.jsx:handleOrientation]`: Clamps displayed `gamma` to `[-50, 50]`; auto-triggers `triggerSOS(true)` if `|gamma| > 45` continuously for `> 15000` ms; resets crash timer when `|gamma| < 30`.
- `[app.jsx:App]`: Speed camera polling uses warning ranges `800` m (`>60` km/h), `500` m (`>30` km/h), else `300` m with heading tolerance `60` degrees; stats `sessionStorage` cache TTL is `30000` ms.
- `[app.jsx:handleLogin]`, `[app.jsx:handleRegister]`: Transforms username to `${username}@visor.com`; signup requires `password.length >= 6` and matching confirmation password.
- `[app.jsx:AIReportCard]`: Invokes `window.marked.parse(report)` directly without the `safeMarkdown` fallback used in `AIChatModal`.
- `[app.jsx:App]` observed code mismatches: `useEffect(..., [cameraAlert])` appears before `const [cameraAlert, setCameraAlert] = useState(null)` (TDZ risk); `stats`/`EventCalendar` use `total_breaking` and `event.breaking` whereas `finalizeRide`/`RealDataDashboard` use `braking`; `checkCameras` sets `isSilent` but `SpeedCameraAlert` never reads `alert.isSilent`; `startSimulation` auto-finalize block is commented out; `renderSettings` references `requestGyroPermission`, which is not defined in `app.jsx`.
- `[app.jsx:App]`, `[app.js:App]`: Define colliding top-level globals (`initAudioContext`, `playWarningSound`, `callAI`, `Icon`, `EdgeLightingOverlay`, `App`); `app.js` mounts onto `#root` unconditionally without null-checking.
- `[app.js:App]`: Retains at most 100 `pi5Logs` entries (`.slice(-99)`); boot reveal timer is `3000` ms.
- `[index.js:onDeviceReady]`: Assumes `#deviceready` element and `cordova.platformId`/`cordova.version` globals exist when `deviceready` fires.

## Side Effects
- `[app.jsx:_supabase]`: Reads/writes Supabase tables `ai_report` (`select`, `insert`), `day_ride` (`select`), `month_ride` (`select`), and `ride_history` (`select`, `insert`); invokes Supabase Auth (`signInWithPassword`, `signUp`, `signOut`, `onAuthStateChange`).
- `[app.jsx:callAI]`, `[app.js:callAI]`: Sends HTTPS POST requests to OpenRouter (`https://openrouter.ai/api/v1/chat/completions`) or Google Gemini (`https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent`).
- `[app.jsx:fetchRoadWeatherAdhesion]`: Sends HTTPS GET to `https://api.open-meteo.com/v1/forecast`.
- `[app.jsx:handleApiUpdate]`: Sends HTTPS GET to MOI NPA OpenData CSV URL, falling back to `https://corsproxy.io/?`.
- `[app.jsx:LeafletMap]`, `[app.jsx:renderHome]`: Fetches CartoDB dark map tiles and MJPEG streams from `http://<host>:8000/stream.mjpg` and `:8001/stream.mjpg`.
- `[app.jsx:App]`, `[app.js:App]`: Opens WebSocket `ws://<host>:8765` (default `192.168.4.1`). `app.jsx` also lists/connects via `window.bluetoothSerial` to paired devices matching `pi5` or `visor`, subscribes on `\n`, and disconnects on unmount.
- `[app.jsx:triggerSOS]`: Checks/requests `cordova.plugins.permissions.SEND_SMS` and calls `window.sms.send` to hardcoded `"0912345678"` (falls back to `alert` simulation).
- `[app.jsx:App]`: Uses `navigator.geolocation.watchPosition`, `deviceorientation`, `visorLog` window events, fullscreen API, `setTimeout`/`setInterval`, `FileReader`, and reads/writes `localStorage` (`visor_ai_settings`, `visor_gemini_api_key`, `ride_history`) and `sessionStorage` (`visor_cache_*`).
- `[app.jsx:App]`: Depends on external globals `React`, `ReactDOM`, `window.Recharts`, `window.AuthService`, `window.CryptoUtils`, `window.GeoUtils`, `window.lucide`, `window.marked`, `L`, and `logToScreen` (including `logToScreen.warn`).
- `[app.jsx:initAudioContext]`, `[app.js:initAudioContext]`: Creates/resumes `AudioContext` and synthesizes Web Audio oscillator alerts.
- `[app.jsx:App]`, `[app.js:App]`: Mutates `#boot-progress-bar`, `#boot-status`, `#visor-boot-screen`, `#root`, and writes console logs.
- `[index.js:onDeviceReady]`: Registers `deviceready` listener, logs Cordova version, and adds `'ready'` class to `#deviceready`.

## Verification
- Run: `npm run build` (from repository root; bundles `www/js/app.jsx` into `www/js/app.bundle.js`)
