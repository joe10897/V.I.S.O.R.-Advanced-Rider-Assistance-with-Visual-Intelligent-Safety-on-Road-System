# dashboard/worker/src

## Overview
Unified Cloudflare Worker backend (`visor-api`) replacing Supabase Auth, PostgreSQL, and Edge Functions on top of Cloudflare D1, optional R2 object storage, and the LINE Messaging API.

## Interface
- `[index.ts:default.fetch]` — Worker HTTP entrypoint `(request: Request, env: WorkerEnv) => Promise<Response>` dispatching:
  - `OPTIONS *` — CORS preflight (`204`).
  - `GET /health` — Runs `SELECT 1` against `VISOR_DB`; returns `{ status, service: "visor-api", database, d1_ok, server_time, r2_enabled, line_configured }`.
  - `GET /api/auth/session`, `POST /api/auth/logout`, `POST /api/auth/signup`, `POST /api/auth/login` (`[index.ts:handleAuth]`) — Stateless HS256 JWT auth backed by D1 `users`.
  - `POST /api/db/<table>/query` (`[index.ts:handleDbQuery]`) — Generic JSON query gateway supporting `op` values `select`, `insert`, `upsert`, `update`, `delete` across `TABLE_SCHEMA` tables.
  - `POST /api/functions/send-sos` (`[index.ts:handleSendSos]`) — Pushes SOS text (and optional GPS `location`) to verified LINE contacts for `body.user_id`.
  - `POST /api/line/webhook` (`[index.ts:handleLineWebhook]`) — Verifies pending 6-digit codes sent via LINE text message and updates `line_contact_person`.
  - `PUT /api/media/<key>`, `GET /api/media/<key>` — Streams objects to/from optional R2 binding `VISOR_MEDIA`.
- `[index.ts:WorkerEnv]` — Bindings/env interface: `VISOR_DB: D1Database`, optional `VISOR_MEDIA?: R2Bucket`, `AUTH_SECRET?`, `UPLOAD_SECRET?`, `LINE_CHANNEL_ACCESS_TOKEN?`, `LINE_CHANNEL_SECRET?`, `ALLOWED_ORIGIN?`.
- `[index.ts:D1Database]`, `[index.ts:D1PreparedStatement]`, `[index.ts:FilterSpec]` — Local TypeScript interfaces for D1 access and query filter specs (`col`, `op`, `val`).
- `[index.ts:TABLE_SCHEMA]` — Allowlisted tables (`pk`, `columns`, optional `jsonCols`): `ride_history`, `day_ride`, `month_ride`, `ai_report`, `line_contact_person`, `nr_rides`, `nr_hard_examples` (`jsonCols: ["reason_tags"]`), `nr_model_evals`, `nr_collection_todos`. (`users` is excluded from `TABLE_SCHEMA`.)
- `[index.ts:OPERATORS]` — Filter operator map: `eq` (`=`), `neq` (`!=`), `gt` (`>`), `gte` (`>=`), `lt` (`<`), `lte` (`<=`).
- `[index.ts:ALLOWED_MEDIA_KEY]` — Regex `/^[a-zA-Z0-9_\-./]+$/`.

## Invariants
- `[index.ts:TABLE_SCHEMA]` — `/api/db/<table>/query` rejects any table not in `TABLE_SCHEMA` (including `users`) with HTTP `403`.
- `[index.ts:buildWhereClause]`, `[index.ts:OPERATORS]` — Only allowlisted columns and operators are interpolated into SQL `WHERE` clauses; filter values are bound as `?` parameters.
- `[index.ts:handleDbQuery]` — `update` and `delete` require a non-empty filter list (`400` otherwise); `update` strips `schema.pk` from `SET` columns; `select` caps `limit` at `1000` (`Math.min(1000, Math.floor(body.limit))`).
- `[index.ts:handleDbQuery]` — When a valid Bearer JWT is present (`sessionUser`), operations on `ride_history`, `day_ride`, `month_ride`, `ai_report`, and `line_contact_person` enforce `user_id === sessionUser.id` (`403` on mismatch), inject a `user_id` filter on `update`/`delete`, and fill missing `user_id` on `insert`/`upsert`. Note (verified limitation): when no JWT is provided (`sessionUser === null`), `handleDbQuery` does not reject unauthenticated requests.
- `[index.ts:handleDbQuery]` — `upsert` uses single-column `ON CONFLICT("${conflictCol}")` (defaults to `schema.pk`), which does not match composite unique constraints on `day_ride (user_id, date_label)` or `month_ride (user_id, month_label)`. `recomputeUserAggregates` runs only on `ride_history` `insert`/`upsert` (not `update`/`delete`); `insert`/`upsert` echoes `rawRows` rather than persisted rows with generated IDs.
- `[index.ts:serializeValue]`, `[index.ts:hydrateRows]` — JSON columns (`nr_hard_examples.reason_tags`) are `JSON.stringify`-encoded on write (default `[]`) and `JSON.parse`-decoded on read (fallback `[]`).
- `[index.ts:handleAuth]` — Returns `500` if `AUTH_SECRET` is unset; signup requires non-empty `email` and `password.length >= 6`, rejects duplicate lowercased `email`/`username` with `409`; hashes passwords with PBKDF2-SHA-256 (100,000 iterations, 256-bit, 16-byte random salt); issues 30-day HS256 JWTs verified via `crypto.subtle.timingSafeEqual`.
- `[index.ts:recomputeUserAggregates]` — Executes only when `timeIso.slice(0, 10)` matches `/^\d{4}-\d{2}-\d{2}$/`; writes column `total_breaking` (matching `d1_schema.sql`) while summing `ride_history.class = 'braking'`.
- `[index.ts:handleSendSos]` — Queries only `line_contact_person` rows with `status = 'verified'`; appends a LINE `location` message only when numeric non-`NaN` `lat`/`lng` are provided; returns `400` if `LINE_CHANNEL_ACCESS_TOKEN` is unset. Note: does not verify caller JWT (`body.user_id` is trusted directly).
- `[index.ts:handleLineWebhook]` — Verifies `x-line-signature` (HMAC-SHA256 + SHA-256 `timingSafeEqual`) only when `LINE_CHANNEL_SECRET` is set (skips verification if unset); matches trimmed 6-digit text messages (`/^\d{6}$/`) against `status = 'pending'` rows.
- `[index.ts:default.fetch]`, `[index.ts:ALLOWED_MEDIA_KEY]`, `[index.ts:verifyBearerSecret]` — `/api/media/*` returns `501` when `VISOR_MEDIA` is unbound; keys containing `..` or failing `ALLOWED_MEDIA_KEY` return `400`; `PUT` requires `Authorization: Bearer` matching `UPLOAD_SECRET` via SHA-256 + `timingSafeEqual` (`401`) and non-null body (`400`).

## Side Effects
- Reads and writes Cloudflare D1 (`env.VISOR_DB`), including `batch()` writes and `day_ride`/`month_ride` aggregate upserts on `ride_history` `insert`/`upsert`.
- Reads and puts objects in Cloudflare R2 (`env.VISOR_MEDIA`) when bound, setting `Cache-Control: public, max-age=86400` on `GET`.
- Sends outbound HTTPS requests to LINE Messaging API: `POST https://api.line.me/v2/bot/message/push` (`handleSendSos`), `GET https://api.line.me/v2/bot/profile/{userId}` and `POST https://api.line.me/v2/bot/message/reply` (`handleLineWebhook`).
- Emits structured JSON to `console.error` on unhandled errors in `default.fetch`.
- Uses WebCrypto CSPRNG (`crypto.getRandomValues`, `crypto.randomUUID`) and PBKDF2/HMAC-SHA256/SHA-256 digests.

## Verification
- Run: `pytest tests/`
- Note: Per `[index.ts:header comment]`, regenerate Wrangler binding types with `npx wrangler types` in `dashboard/worker/`. No Worker unit-test suite is configured in this directory.
