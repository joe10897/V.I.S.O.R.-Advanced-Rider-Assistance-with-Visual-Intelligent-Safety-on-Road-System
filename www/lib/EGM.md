# www/lib

## Overview
Library and static-asset container for the Cordova web client, grouping first-party and vendored JavaScript files under `js/` alongside static assets under `css/` and speed camera data under `data/`.

## Subdirectories & Boundaries
- `js`: [./js/EGM.md](./js/EGM.md) - First-party JS utilities (`AuthService.js`, `CloudflareClient.js`, `CryptoUtils.js`, `GeoUtils.js`) and `speed_cameras_data.js` (vendored libraries excluded).
- `css`: Static stylesheet assets (unlinked; no `EGM.md` contract generated).
- `data`: Static speed camera data assets (unlinked; no `EGM.md` contract generated).
