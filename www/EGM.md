# www

## Overview
Apache Cordova web root for the V.I.S.O.R. MK-XXV client. Hosts the esbuild bundling script (`build.mjs`), Jest configuration (`jest.config.js`), ad-hoc diagnostic scripts (`check_error.py`, `check_js.py`, `fix_analysis.ps1`), main HTML shell (`index.html`, lines 1-200 of 8892 inspected), and child directories `./js` and `./lib`. Skipped files: `*.bak`, `temp_*.txt`, `index_dash.html`, `index_legacy.html`.

## Interface
- `build.mjs`: Runs `esbuild.build` to bundle `www/js/app.jsx` into `www/js/app.bundle.js` (`jsx: 'transform'`, `jsxFactory: 'React.createElement'`, `jsxFragment: 'React.Fragment'`, `format: 'iife'`, `target: ['es2015']`, `minify: false`, `sourcemap: false`).
- `check_error.py`: Defines and immediately invokes `run()` using Playwright `sync_playwright` to capture Chromium `console` and `pageerror` messages from `www/index.html`.
- `check_js.py`: Ad-hoc Python script attempting to extract `<script type=" text/babel\>` from `www/index.html` into `test_jsx.js`.
- `fix_analysis.ps1`: Diagnostic PowerShell script searching `www/index.html` for start/end marker strings via `IndexOf`.
- `jest.config.js`: CommonJS Jest configuration (`testEnvironment: 'jsdom'`, `testPathIgnorePatterns: ['/node_modules/', '/platforms/', '/plugins/']`, CSS/SASS/LESS mapped to `identity-obj-proxy`).
- `index.html` (lines 1-200 of 8892 inspected): `zh-TW` HTML5 shell titled `V.I.S.O.R. MK-XXV` configuring CSP, Tailwind (`darkMode: 'class'`), local vendored/first-party `lib/js/*` scripts, `lib/css/leaflet.css`, `cordova.js`, and inline keyframe/layout CSS.
- [js](./js/EGM.md) - Primary React app source (`app.jsx`), legacy minimal dashboard (`app.js`), and Cordova entrypoint (`index.js`).
- [lib](./lib/EGM.md) - First-party JS utilities, `speed_cameras_data.js`, and static `css/`/`data/` assets.

## Invariants
- `[build.mjs:esbuild.build]`: Assumes `React` and `ReactDOM` globals exist at runtime (IIFE JSX transform); exits with code `1` on build failure.
- `[check_error.py:run]`, `[check_js.py]`, `[fix_analysis.ps1]`: Hardcode Windows path `C:/Users/USER/Desktop/motorcycle_assist/www/index.html`.
- `[check_js.py]`: Contains malformed indentation and broken quote string in `start_str`, preventing clean execution; imports unused `subprocess`.
- `[fix_analysis.ps1]`: Does not modify files despite filename; `Write-Host` arguments are unquoted.
- `[jest.config.js:module.exports]`: Excludes `/node_modules/`, `/platforms/`, and `/plugins/` from test discovery.
- `[index.html]`: CSP permits `'unsafe-inline'`, `'unsafe-eval'`, `https://cdn.jsdelivr.net`, and `connect-src * https://*.workers.dev https://*.pages.dev`.

## Side Effects
- `[build.mjs:esbuild.build]`: Writes `www/js/app.bundle.js` and calls `process.exit(1)` on error.
- `[check_error.py:run]`: Executes at import time, launches Chromium via Playwright, loads local `file://` URL, waits `3000` ms, and prints console/page errors.
- `[check_js.py]`: Reads `www/index.html` and attempts to write `test_jsx.js`.
- `[fix_analysis.ps1]`: Reads `www/index.html` and writes status text via `Write-Host`.
- `[index.html]`: Loads local scripts/stylesheets and `cordova.js`; lines 201-8892 were not inspected.

## Verification
- Run: `npm run build`
