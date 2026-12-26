# dashboard

## Overview
Web management dashboard (`index.html`), database DDL schemas for Cloudflare D1 (`d1_schema.sql`) and legacy/alternative Supabase PostgreSQL (`supabase_schema.sql`), and the Cloudflare Workers API backend under `worker/`.

## Interface
- `[d1_schema.sql]` — SQLite/D1 DDL defining 10 tables and indexes:
  - `users` (`id` PK, `username` UNIQUE, `email` UNIQUE, `display_name`, `password_hash`, `password_salt`, `created_at`; `idx_users_username`).
  - `ride_history` (`id` PK AUTOINCREMENT, `user_id`, `ride_id`, `class`, `count`, `time`, `endtime`, `duration`, `location`, `"limit"`, `maxspeed`, `lowspeed`, `overspeed`, `braking`, `tilt`, `score`, `created_at`; `idx_ride_history_user_time`, `idx_ride_history_ride_id`).
  - `day_ride` (`id` PK, `user_id`, `date_label`, `avg_score`, `total_trips`, `total_overspeed`, `total_breaking`, `total_tilt`, `updated_at`, `UNIQUE (user_id, date_label)`; `idx_day_ride_user_date`).
  - `month_ride` (`id` PK, `user_id`, `month_label`, `avg_score`, `total_trips`, `total_overspeed`, `total_breaking`, `total_tilt`, `updated_at`, `UNIQUE (user_id, month_label)`; `idx_month_ride_user_month`).
  - `ai_report` (`id` PK, `user_id`, `report`, `created_at`; `idx_ai_report_user_created`).
  - `line_contact_person` (`id` PK, `user_id`, `line_user_id`, `verification_code`, `contact_name`, `status`, `created_at`; `idx_line_contact_user`, `idx_line_contact_code`).
  - `nr_rides` (`ride_id` PK, `user_id`, `route_id`, `road_type`, `time_slot`, `weather`, `illumination`, `traffic_density`, `traffic_level`, `split_group`, `model_version`, `device_case`, `duration_sec`, `distance_km`, `avg_fps`, `avg_latency_ms`, `max_cpu_temp`, `hard_example_count`, `r2_video_prefix`, `created_at`; `idx_nr_rides_scenario`, `idx_nr_rides_split`).
  - `nr_hard_examples` (`id` PK, `ride_id`, `frame_id`, `camera`, `r2_image_key`, `detected_class`, `confidence`, `roll_deg`, `reason_tags`, `triage_status`, `created_at`; `idx_nr_hard_ride`, `idx_nr_hard_triage`).
  - `nr_model_evals` (`id` PK, `model_version`, `scenario_axis`, `scenario_value`, `precision`, `recall`, `f1`, `map50`, `map50_95`, `fnr`, `fps`, `latency_ms`, `evaluated_at`; `idx_nr_evals_axis`).
  - `nr_collection_todos` (`id` PK, `road_name`, `route_id`, `time_slot`, `device_case`, `status`, `notes`, `created_at`, `completed_at`; `idx_nr_todos_status`).
- `[supabase_schema.sql]` — PostgreSQL DDL for v2.0 Naturalistic Riding study defining `public.nr_rides`, `public.nr_hard_examples` (with GIN index `idx_nr_hard_reasons` on `reason_tags JSONB`), and `public.nr_model_evals`, plus RLS enablement and policies (`Allow public read *`, `Allow research write *`).
- `[index.html]` (sampled lines 1-200 of 1603) — Dark-mode web UI shell declaring header buttons (`syncFromCloudflare(false)`, `loadDemoData(true)`, `toggleSettingsModal(true)`), connection status strip (`connDot`, `connStatusText`, `connLatency`, `connDbStatus`, `connR2Status`, `connLineStatus`, `headerActiveCaseBadge`, `connLastSync`), and navigation tabs via `switchTab(...)`: `overview`, `telemetry`, `triage`, `benchmark`, `importer`, `appfleet`. (JS implementation past line 200 was not read.)
- Subdirectories:
  - `worker`: [./worker/EGM.md](./worker/EGM.md) - Cloudflare Workers configuration and `visor-api` backend source.

## Invariants
- `[d1_schema.sql:CHECK constraints]` — Enum domains: `line_contact_person.status` (`pending`, `verified`); `nr_rides.route_id` (`R1`-`R5`), `time_slot` (`T1`-`T6`), `weather` (`W0`-`W4`), `illumination` (`Daylight`, `Backlight`, `Dusk`, `Night`, `Artificial light`), `traffic_level` (`Low`, `Medium`, `High`), `split_group` (`train`, `val`, `test`), `device_case` (`case1`, `case2`, `case3`); `nr_hard_examples.camera` (`front`, `rear`), `triage_status` (`pending`, `fp`, `fn`, `verified`); `nr_model_evals.model_version` (`M0`, `M1`); `nr_collection_todos.route_id` (`R1`-`R5`, `CUSTOM`), `time_slot` (`T1`-`T6`, `ANY`), `device_case` (`case1`-`case3`), `status` (`todo`, `in_progress`, `done`).
- `[d1_schema.sql:day_ride]`, `[d1_schema.sql:month_ride]` — Composite uniqueness on `(user_id, date_label)` and `(user_id, month_label)`; column name is spelled `total_breaking`.
- `[d1_schema.sql]` vs `[supabase_schema.sql]` — Verified schema divergences: D1 defines no foreign keys (`nr_rides.user_id`, `nr_hard_examples.ride_id` unconstrained), stores `nr_hard_examples.reason_tags` as `TEXT` default `'[]'`, and includes `nr_rides.device_case`, `nr_collection_todos`, and the 6 core app tables; Supabase defines `REFERENCES auth.users(id) ON DELETE SET NULL`, `REFERENCES public.nr_rides(ride_id) ON DELETE CASCADE`, and `JSONB` `reason_tags`, and omits `device_case`, `nr_collection_todos`, and the 6 core app tables.
- `[supabase_schema.sql:RLS policies]` — Row Level Security is enabled on all 3 tables, but policies currently grant unrestricted `USING (true)` / `WITH CHECK (true)` for `SELECT` and `ALL`.

## Side Effects
- `[d1_schema.sql]` / `[supabase_schema.sql]` — Creates tables, indexes, and (Supabase only) RLS policies on target SQLite/D1 or PostgreSQL databases when applied.
- `[index.html:lines 7-8]` — Loads external scripts from `https://cdn.tailwindcss.com` and `https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js`.

## Verification
- Run: `pytest tests/`
