# showcase/js

## Overview
Standalone browser JavaScript engines powering the V.I.S.O.R. interactive showcase: 3D floating card parallax (`card_tilt.js`) and the autonomous HUD/radar/YOLO-canvas/8D-audio simulation engine (`sim_engine.js`).

## Interface
- `card_tilt.js`:
  - Class `CardTiltEngine(options = {})` (`maxTilt = 14`, `perspective = 1200`, `scale = 1.025`, `speed = 300`, `easing = 'cubic-bezier(.03,.98,.52,.99)'`): `init()`, `attachEvents(card)`.
  - Auto-initialized global: `window.cardTiltEngine` (on `DOMContentLoaded`).
- `sim_engine.js`:
  - Class `VisorSimEngine`: `init()`, `bindKeyboardShortcuts()`, `updateAutoSequence(dt)`, `updateFlightLog(dt)`, `applyScenario(name)`, `toggleAutoLoop()`, `toggleKioskMode()`, `toggleArVisor()`, `toggleFlightLog()`, `initAudio()`, `toggleAudio()`, `audioGainSilence()`, `playSpatialAlert(side = 'center', type = 'blindspot')`, `playBeep(freq = 1100, duration = 0.08, type = 'sine')`, `updateEnginePitch()`, `pauseAutoForManual()`, `throttleUp()`, `brakeDown()`, `leanLeft()`, `leanRight()`, `resetLean()`, `toggleCameraMode()`, `toggleHudFlipV()`, `toggleHudMirrorH()`, `updateHudScreenClass()`, `bindControls()`, `initCanvases()`, `loop(currentTime)`, `renderTelemetryUI()`, `updateTripClock()`, `renderCameraStreams()`, `drawYoloBox(ctx, x, y, w, h, text, color)`, `renderRadars()`.
  - Auto-initialized global: `window.visorSim` (on `DOMContentLoaded`).
  - Keyboard shortcuts: `k` (kiosk), `v` (AR visor), `l` (flight log), `a` (audio), `c` (camera mode).
  - DOM control hooks: `[data-action]` (`toggle-auto`, `toggle-kiosk`, `toggle-ar`, `toggle-log`, `accel`, `brake`, `lean-left`, `lean-right`, `lean-center`, `hud-flip-v`, `hud-mirror-h`, `toggle-cam`, `toggle-sound`), `[data-scenario]`, `.camera-canvas`, `.radar-canvas`.

## Invariants
- `[card_tilt.js:attachEvents]`: Clamps touch normalization `xNorm`/`yNorm` to `[-0.5, 0.5]` and scales tilt angle by `0.7`; registers all mouse/touch listeners with `{ passive: true }`.
- `[sim_engine.js:bindKeyboardShortcuts]`: Ignores hotkeys when event target is `INPUT` or `TEXTAREA`.
- `[sim_engine.js:loop]`: Clamps frame `dt` to `<= 0.1` s; interpolates `speed` toward `targetSpeed` (clamped `[0, 160]`) and `tilt` toward `targetTilt` (clamped `[-42, 42]`).
- `[sim_engine.js:updateAutoSequence]`: Cycles over `32.0` s across 5 phases (`cruise` `[0, 7.5)`, `twist` `[7.5, 15.5)`, `blindspot` `[15.5, 23.0)`, `emergency` `[23.0, 29.0)`, standstill recovery `[29.0, 32.0)`); suspended when `flightLogActive` is `true` or `autoLoopEnabled` is `false`.
- `[sim_engine.js:updateFlightLog]`: Steps through 10 hardcoded Bei-Yi Mountain Pass entries every `2.0` s wrapping modulo length.
- `[sim_engine.js:pauseAutoForManual]`: Disables `autoLoopEnabled` and `flightLogActive`, then schedules auto-loop resumption after `12000` ms.
- `[sim_engine.js:renderTelemetryUI]`: Clamps `gripPct` to `>= 42`.
- `[sim_engine.js:playSpatialAlert]`: Stereo pan values are `-0.88` (left), `0.88` (right), `0.0` (center) when `createStereoPanner` is supported; all audio calls no-op unless `audioEnabled && audioCtx`.
- `[sim_engine.js:renderRadars]`: Scales radar rings and target blips against a `35` m max range (`distRatio` capped at `1`).

## Side Effects
- `[card_tilt.js:CardTiltEngine]`: Queries `.floating-card, [data-tilt]`, attaches mouse/touch listeners, updates CSS variables `--mouse-x`/`--mouse-y` and inline `transform`/`transition`, schedules `requestAnimationFrame`, and sets `window.cardTiltEngine`.
- `[sim_engine.js:VisorSimEngine]`: Starts `requestAnimationFrame` loop, `1000` ms `setInterval` trip clock, and `12000` ms `setTimeout` override recovery; mutates DOM text/classes/styles (including `document.body.classList` `'kiosk-mode'`); draws to `.camera-canvas` and `.radar-canvas` 2D contexts; creates Web Audio API `AudioContext`, oscillators, biquad lowpass filter, and stereo panner; registers `keydown` and click listeners; sets `window.visorSim`; logs Web Audio failures via `console.warn`.

## Verification
- Run: `npm run build` (in root) / `pytest tests/` (no automated test target exists specifically for `showcase/js`)
