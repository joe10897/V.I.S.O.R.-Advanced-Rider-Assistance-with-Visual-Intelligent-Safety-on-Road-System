# dashboard/worker

## Overview
Cloudflare Workers deployment package for `visor-api`, containing Wrangler runtime configuration (`wrangler.toml`) and the TypeScript Worker entrypoint under `src/`.

## Subdirectories & Boundaries
- `src`: [./src/EGM.md](./src/EGM.md) - Unified Cloudflare Worker runtime (`visor-api`) implementing D1 query gateway, PBKDF2/HS256 JWT auth, LINE SOS push/webhook, and optional R2 media proxy.

## Configuration Summary (`wrangler.toml`)
- `[wrangler.toml:name]` = `"visor-api"`, `[wrangler.toml:main]` = `"src/index.ts"`, `[wrangler.toml:compatibility_date]` = `"2026-12-08"`, `[wrangler.toml:compatibility_flags]` = `["nodejs_compat"]`.
- `[wrangler.toml:observability]` — `enabled = true`, `head_sampling_rate = 1`; `[wrangler.toml:observability.traces]` — `enabled = true`, `head_sampling_rate = 0.05`.
- `[wrangler.toml:d1_databases]` — Binding `VISOR_DB`, `database_name = "visor-db"`, `database_id = "55a43d52-5418-43b9-aa91-f9c522bd3427"`.
- `[wrangler.toml:vars]` — `ALLOWED_ORIGIN = "*"`.
- Commented-out (inactive) binding/secret templates: `[[r2_buckets]]` (`VISOR_MEDIA` / `visor-riding-media`); secrets `AUTH_SECRET`, `UPLOAD_SECRET`, `LINE_CHANNEL_ACCESS_TOKEN`, `LINE_CHANNEL_SECRET` (set via `npx wrangler secret put`). No `routes` or `triggers` are declared.
