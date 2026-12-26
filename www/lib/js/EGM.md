# www/lib/js

## Overview
First-party client utility libraries (`AuthService.js`, `CloudflareClient.js`, `CryptoUtils.js`, `GeoUtils.js`) and Taiwan fixed speed camera dataset (`speed_cameras_data.js`). Vendored third-party libraries in this directory (`*.min.js`, `leaflet.js`, `tailwindcss.js`, `babel.min.js`, `crypto-js.min.js`, `lucide.min.js`, `marked.min.js`, `prop-types.min.js`, `react*.js`, `recharts.min.js`, `supabase.min.js`) are excluded.

## Interface
- `AuthService.js` (`module.exports` or `window.AuthService`): `init()`, `register(username, password)`, `login(username, password)`, `logout()`, `getCurrentUser()`, `isAuthenticated()`.
- `CloudflareClient.js` (`global.CloudflareClient`): `createClient(workerUrl, options)` returning `{ workerUrl, auth, from, functions, channel, removeChannel }`:
  - `auth`: `getSession()`, `getUser()`, `onAuthStateChange(callback)`, `signInWithPassword(credentials)`, `signUp(credentials)`, `signOut()`.
  - `from(table)`: `select(columns, opts)`, `insert(rows)`, `upsert(rows, opts)`, `update(values)`, `delete()`, `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `filter`, `order`, `limit`, `maybeSingle`, `single`, `then`, `catch`.
  - `functions`: `invoke(fnName, opts)`.
  - `channel(name)`: `on(type, filterCfg, callback)`, `subscribe()`, `unsubscribe()`; plus `removeChannel(ch)`.
- `CryptoUtils.js` (`module.exports` or `window.CryptoUtils`): `_SECRET`, `_BUILTIN_KEYS`, `getBuiltinKey(provider)`, `encrypt(text)`, `decrypt(ciphertext)`, `saveKey(storageName, rawKey)`, `loadKey(storageName)`.
- `GeoUtils.js` (`module.exports` or `window.GeoUtils`): `toRad(value)`, `calculateDistance(lat1, lon1, lat2, lon2)`, `calculateBearing(lat1, lon1, lat2, lon2)`, `normalizeAngleDiff(angle1, angle2)`, `isDirectionMatch(riderHeading, camHeading, tolerance = 75)`, `isAhead(riderLat, riderLng, riderHeading, camLat, camLng, maxAngle = 80)`, `isBehind(riderLat, riderLng, riderHeading, camLat, camLng, minAngle = 90)`, `isBridgeMismatch(speedKmh, camAddress, camLimit, riderHeading, camHeading)`.
- `speed_cameras_data.js`: Populates global `window.BUILT_IN_TAIWAN_CAMERAS` array of `{ address, lat, lng, limit, type, direct, heading }` entries (header comment states MOI NPA OpenData Dataset 7320, `1898` total entries; lines 1-100 and 17050-17086 inspected).

## Invariants
- `[AuthService.js:init]`: Seeds `admin`/`admin` only if `localStorage['visor_users']` is absent; passwords are encoded via `btoa(password)` (explicitly noted as insecure MVP encoding).
- `[AuthService.js:register]`: Returns `null` if `username` already exists; assigns ID `'user_' + Date.now()`.
- `[AuthService.js:getCurrentUser]`: Returns `null` when `visor_auth_token` is unset.
- `[CloudflareClient.js:createClient]`: Strips trailing `/` from `workerUrl`; attaches `Authorization: Bearer <token>` when a stored session exists and no `Authorization` header is passed; clears stored session on HTTP `401` from `/api/auth/session` and before best-effort `/api/auth/logout`.
- `[CloudflareClient.js:requestJson]`: Normalizes non-JSON responses to `{ error: { message: 'HTTP <status> non-JSON response' } }`.
- `[CloudflareClient.js:createQueryBuilder]`: `select()` updates `state.columns` only when `state.op === 'select'`; `single()` is identical to `maybeSingle()` (both set `state.maybeSingle = true`).
- `[CloudflareClient.js:channel]`: Polls every `2000` ms (`order('id', { ascending: false }).limit(50)`, adding `eq('user_id', stored.user.id)` when logged in); first poll initializes snapshot without emitting `INSERT`; `UPDATE` fires only when `status`, `contact_name`, `line_user_id`, or `verification_code` changes.
- `[CryptoUtils.js:_SECRET]`, `[CryptoUtils.js:_BUILTIN_KEYS]`: Uses hardcoded secret `'VISOR_MK_XXV_PROTOCOL_9527'` and reversed-string obfuscated keys for `gemini`/`deepseek`; `getBuiltinKey` returns `''` for unknown providers; `encrypt`/`decrypt` return `''` on empty input or error.
- `[GeoUtils.js:calculateDistance]`: Uses Earth radius `R = 6371e3` meters.
- `[GeoUtils.js:calculateBearing]`: Contains formula defect `x = Math.cos(φ1) * Math.sin(φ2) - Math.cos(φ1) * Math.sin(φ2) * Math.cos(Δλ)` (uses `cos(φ1)*sin(φ2)` instead of `sin(φ1)*cos(φ2)` in the second term).
- `[GeoUtils.js:isDirectionMatch]`, `[GeoUtils.js:isAhead]`, `[GeoUtils.js:isBehind]`: Uncalibrated `riderHeading` (`null`, `NaN`, `0`) passes `isDirectionMatch`/`isAhead` (`true`) and fails `isBehind` (`false`); `isDirectionMatch` also returns `true` for `camHeading` of `'ALL'`, `null`, or `undefined`.
- `[GeoUtils.js:isBridgeMismatch]`: Returns `true` only when `camAddress` matches elevated-road regex AND `speedKmh < 45` AND `camLimit >= 70`; `riderHeading` and `camHeading` parameters are unused.

## Side Effects
- `[AuthService.js:AuthService]`: Reads/writes `localStorage` keys `visor_users`, `visor_auth_token`, `visor_current_user`; calls `console.log` on `init()`.
- `[CloudflareClient.js:requestJson]`: Performs HTTP `fetch` calls to `/api/auth/session`, `/api/auth/login`, `/api/auth/signup`, `/api/auth/logout`, `/api/db/:table/query`, and `/api/functions/:fnName`.
- `[CloudflareClient.js:createClient]`: Reads/writes `localStorage` keys `visor_cf_token` and `visor_cf_user`; schedules `setTimeout` (`INITIAL_SESSION`) and `setInterval`/`clearInterval` (`2000` ms polling); logs listener errors via `console.error`.
- `[CryptoUtils.js:saveKey]`, `[CryptoUtils.js:loadKey]`: Writes/reads `localStorage[storageName]`; calls global `CryptoJS.AES`/`CryptoJS.enc.Utf8` and logs errors via `console.error`.
- `[GeoUtils.js:GeoUtils]`: None (pure calculations besides module/global export).
- `[speed_cameras_data.js:BUILT_IN_TAIWAN_CAMERAS]`: Mutates global `window.BUILT_IN_TAIWAN_CAMERAS` on load.

## Verification
- Run: `npm run build` (in root) / `pytest tests/` (configured Jest config exists at `www/jest.config.js`; root `package.json` defines no `test` script)
