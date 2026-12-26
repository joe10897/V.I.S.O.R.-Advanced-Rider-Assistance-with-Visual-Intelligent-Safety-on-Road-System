-- ==============================================================================
-- V.I.S.O.R. v2.0 Naturalistic Riding Validation Study - Supabase PostgreSQL DDL
-- 混合雲架構：Structured Metadata / Metrics 存 Supabase Postgres，影像/影片存 Cloudflare R2
-- ==============================================================================

-- 1. 每次有效騎乘之情境與聚合總表 (5D Experimental Matrix + Telemetry Summary)
CREATE TABLE IF NOT EXISTS public.nr_rides (
    ride_id TEXT PRIMARY KEY,
    user_id UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    route_id TEXT NOT NULL CHECK (route_id IN ('R1', 'R2', 'R3', 'R4', 'R5')),
    road_type TEXT NOT NULL,
    time_slot TEXT NOT NULL CHECK (time_slot IN ('T1', 'T2', 'T3', 'T4', 'T5', 'T6')),
    weather TEXT NOT NULL CHECK (weather IN ('W0', 'W1', 'W2', 'W3', 'W4')),
    illumination TEXT NOT NULL CHECK (illumination IN ('Daylight', 'Backlight', 'Dusk', 'Night', 'Artificial light')),
    traffic_density REAL DEFAULT 0.0,
    traffic_level TEXT CHECK (traffic_level IN ('Low', 'Medium', 'High')),
    split_group TEXT NOT NULL DEFAULT 'train' CHECK (split_group IN ('train', 'val', 'test')),
    model_version TEXT NOT NULL DEFAULT 'M0',
    duration_sec REAL DEFAULT 0.0,
    distance_km REAL DEFAULT 0.0,
    avg_fps REAL DEFAULT 0.0,
    avg_latency_ms REAL DEFAULT 0.0,
    max_cpu_temp REAL DEFAULT 0.0,
    hard_example_count INTEGER DEFAULT 0,
    r2_video_prefix TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_nr_rides_scenario ON public.nr_rides (route_id, time_slot, weather, illumination);
CREATE INDEX IF NOT EXISTS idx_nr_rides_split ON public.nr_rides (split_group);
CREATE INDEX IF NOT EXISTS idx_nr_rides_created ON public.nr_rides (created_at DESC);

-- 2. Stage B 困難樣本挖掘與人工篩查清單 (Hard Example Triage)
CREATE TABLE IF NOT EXISTS public.nr_hard_examples (
    id BIGSERIAL PRIMARY KEY,
    ride_id TEXT NOT NULL REFERENCES public.nr_rides(ride_id) ON DELETE CASCADE,
    frame_id INTEGER NOT NULL,
    camera TEXT NOT NULL DEFAULT 'front' CHECK (camera IN ('front', 'rear')),
    r2_image_key TEXT,
    detected_class TEXT,
    confidence REAL DEFAULT 0.0,
    roll_deg REAL DEFAULT 0.0,
    reason_tags JSONB NOT NULL DEFAULT '[]'::jsonb,
    triage_status TEXT NOT NULL DEFAULT 'pending' CHECK (triage_status IN ('pending', 'fp', 'fn', 'verified')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_nr_hard_ride ON public.nr_hard_examples (ride_id);
CREATE INDEX IF NOT EXISTS idx_nr_hard_triage ON public.nr_hard_examples (triage_status);
CREATE INDEX IF NOT EXISTS idx_nr_hard_reasons ON public.nr_hard_examples USING GIN (reason_tags);

-- 3. Before-After 模型量化評估矩陣 (M0 vs M1 Scenario-wise Evaluation)
CREATE TABLE IF NOT EXISTS public.nr_model_evals (
    id BIGSERIAL PRIMARY KEY,
    model_version TEXT NOT NULL CHECK (model_version IN ('M0', 'M1')),
    scenario_axis TEXT NOT NULL,   -- e.g. 'Overall', 'Weather', 'Illumination', 'Traffic', 'RoadType', 'LeanAngle'
    scenario_value TEXT NOT NULL,  -- e.g. 'All', 'Sunny', 'Rain', 'Night', 'High', '10-15'
    precision REAL DEFAULT 0.0,
    recall REAL DEFAULT 0.0,
    f1 REAL DEFAULT 0.0,
    map50 REAL DEFAULT 0.0,
    map50_95 REAL DEFAULT 0.0,
    fnr REAL DEFAULT 0.0,
    fps REAL DEFAULT 0.0,
    latency_ms REAL DEFAULT 0.0,
    evaluated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_nr_evals_axis ON public.nr_model_evals (model_version, scenario_axis, scenario_value);

-- ==============================================================================
-- Row Level Security (RLS)
-- 提示：開發與團隊專題驗證階段開啟讀取與研究端寫入權限；正式公開上線時請收緊為 authenticated + user_id 檢查
-- ==============================================================================
ALTER TABLE public.nr_rides ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nr_hard_examples ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.nr_model_evals ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'nr_rides' AND policyname = 'Allow public read nr_rides') THEN
        CREATE POLICY "Allow public read nr_rides" ON public.nr_rides FOR SELECT USING (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'nr_rides' AND policyname = 'Allow research write nr_rides') THEN
        CREATE POLICY "Allow research write nr_rides" ON public.nr_rides FOR ALL USING (true) WITH CHECK (true);
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'nr_hard_examples' AND policyname = 'Allow public read nr_hard_examples') THEN
        CREATE POLICY "Allow public read nr_hard_examples" ON public.nr_hard_examples FOR SELECT USING (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'nr_hard_examples' AND policyname = 'Allow research write nr_hard_examples') THEN
        CREATE POLICY "Allow research write nr_hard_examples" ON public.nr_hard_examples FOR ALL USING (true) WITH CHECK (true);
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'nr_model_evals' AND policyname = 'Allow public read nr_model_evals') THEN
        CREATE POLICY "Allow public read nr_model_evals" ON public.nr_model_evals FOR SELECT USING (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'nr_model_evals' AND policyname = 'Allow research write nr_model_evals') THEN
        CREATE POLICY "Allow research write nr_model_evals" ON public.nr_model_evals FOR ALL USING (true) WITH CHECK (true);
    END IF;
END $$;
