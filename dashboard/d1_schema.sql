-- ==============================================================================
-- V.I.S.O.R. Unified Cloudflare D1 Schema (SQLite)
-- 完整替代原 Supabase Auth + PostgreSQL + Edge Functions，永不休眠暫停
-- ==============================================================================

-- 1. 使用者帳號表 (替代 Supabase Auth)
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    email TEXT UNIQUE NOT NULL,
    display_name TEXT,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_users_username ON users (username);

-- 2. 騎乘紀錄與危險事件明細 (原 ride_history)
CREATE TABLE IF NOT EXISTS ride_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    ride_id TEXT,
    class TEXT NOT NULL DEFAULT 'normal',
    count INTEGER DEFAULT 0,
    time TEXT NOT NULL,
    endtime TEXT,
    duration INTEGER DEFAULT 0,
    location TEXT,
    "limit" INTEGER DEFAULT 0,
    maxspeed REAL DEFAULT 0,
    lowspeed REAL DEFAULT 0,
    overspeed REAL DEFAULT 0,
    braking REAL DEFAULT 0,
    tilt REAL DEFAULT 0,
    score REAL DEFAULT 100,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_ride_history_user_time ON ride_history (user_id, time DESC);
CREATE INDEX IF NOT EXISTS idx_ride_history_ride_id ON ride_history (ride_id);

-- 3. 每日安全統計表 (原 day_ride，由 Worker 於寫入 ride_history 時自動彙整)
CREATE TABLE IF NOT EXISTS day_ride (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    date_label TEXT NOT NULL,
    avg_score REAL DEFAULT 100,
    total_trips INTEGER DEFAULT 0,
    total_overspeed INTEGER DEFAULT 0,
    total_breaking INTEGER DEFAULT 0,
    total_tilt INTEGER DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, date_label)
);
CREATE INDEX IF NOT EXISTS idx_day_ride_user_date ON day_ride (user_id, date_label DESC);

-- 4. 每月安全統計表 (原 month_ride，由 Worker 自動彙整)
CREATE TABLE IF NOT EXISTS month_ride (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    month_label TEXT NOT NULL,
    avg_score REAL DEFAULT 100,
    total_trips INTEGER DEFAULT 0,
    total_overspeed INTEGER DEFAULT 0,
    total_breaking INTEGER DEFAULT 0,
    total_tilt INTEGER DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, month_label)
);
CREATE INDEX IF NOT EXISTS idx_month_ride_user_month ON month_ride (user_id, month_label DESC);

-- 5. AI 深度安全體檢報告 (原 ai_report)
CREATE TABLE IF NOT EXISTS ai_report (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    report TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_ai_report_user_created ON ai_report (user_id, created_at DESC);

-- 6. LINE 官方帳號緊急聯絡人綁定表 (原 line_contact_person)
CREATE TABLE IF NOT EXISTS line_contact_person (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    line_user_id TEXT,
    verification_code TEXT,
    contact_name TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'verified')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_line_contact_user ON line_contact_person (user_id, status);
CREATE INDEX IF NOT EXISTS idx_line_contact_code ON line_contact_person (verification_code);

-- 7. 自然騎乘實證 5D 實驗矩陣主表 (v2.0 Naturalistic Riding Study)
CREATE TABLE IF NOT EXISTS nr_rides (
    ride_id TEXT PRIMARY KEY,
    user_id TEXT,
    route_id TEXT NOT NULL CHECK (route_id IN ('R1', 'R2', 'R3', 'R4', 'R5')),
    road_type TEXT NOT NULL,
    time_slot TEXT NOT NULL CHECK (time_slot IN ('T1', 'T2', 'T3', 'T4', 'T5', 'T6')),
    weather TEXT NOT NULL CHECK (weather IN ('W0', 'W1', 'W2', 'W3', 'W4')),
    illumination TEXT NOT NULL CHECK (illumination IN ('Daylight', 'Backlight', 'Dusk', 'Night', 'Artificial light')),
    traffic_density REAL DEFAULT 0.0,
    traffic_level TEXT CHECK (traffic_level IN ('Low', 'Medium', 'High')),
    split_group TEXT NOT NULL DEFAULT 'train' CHECK (split_group IN ('train', 'val', 'test')),
    model_version TEXT NOT NULL DEFAULT 'M0',
    device_case TEXT NOT NULL DEFAULT 'case3' CHECK (device_case IN ('case1', 'case2', 'case3')),
    duration_sec REAL DEFAULT 0.0,
    distance_km REAL DEFAULT 0.0,
    avg_fps REAL DEFAULT 0.0,
    avg_latency_ms REAL DEFAULT 0.0,
    max_cpu_temp REAL DEFAULT 0.0,
    hard_example_count INTEGER DEFAULT 0,
    r2_video_prefix TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_nr_rides_scenario ON nr_rides (route_id, time_slot, weather, illumination);
CREATE INDEX IF NOT EXISTS idx_nr_rides_split ON nr_rides (split_group);

-- 8. 困難樣本挖掘與篩查清單 (Hard Example Triage)
CREATE TABLE IF NOT EXISTS nr_hard_examples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ride_id TEXT NOT NULL,
    frame_id INTEGER NOT NULL,
    camera TEXT NOT NULL DEFAULT 'front' CHECK (camera IN ('front', 'rear')),
    r2_image_key TEXT,
    detected_class TEXT,
    confidence REAL DEFAULT 0.0,
    roll_deg REAL DEFAULT 0.0,
    reason_tags TEXT NOT NULL DEFAULT '[]',
    triage_status TEXT NOT NULL DEFAULT 'pending' CHECK (triage_status IN ('pending', 'fp', 'fn', 'verified')),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_nr_hard_ride ON nr_hard_examples (ride_id);
CREATE INDEX IF NOT EXISTS idx_nr_hard_triage ON nr_hard_examples (triage_status);

-- 9. Before-After 模型量化評估矩陣 (M0 vs M1)
CREATE TABLE IF NOT EXISTS nr_model_evals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_version TEXT NOT NULL CHECK (model_version IN ('M0', 'M1')),
    scenario_axis TEXT NOT NULL,
    scenario_value TEXT NOT NULL,
    precision REAL DEFAULT 0.0,
    recall REAL DEFAULT 0.0,
    f1 REAL DEFAULT 0.0,
    map50 REAL DEFAULT 0.0,
    map50_95 REAL DEFAULT 0.0,
    fnr REAL DEFAULT 0.0,
    fps REAL DEFAULT 0.0,
    latency_ms REAL DEFAULT 0.0,
    evaluated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_nr_evals_axis ON nr_model_evals (model_version, scenario_axis, scenario_value);

-- 10. 收集路段待辦清單 (Road Segment Collection Todo List)
CREATE TABLE IF NOT EXISTS nr_collection_todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    road_name TEXT NOT NULL,
    route_id TEXT NOT NULL DEFAULT 'R1' CHECK (route_id IN ('R1', 'R2', 'R3', 'R4', 'R5', 'CUSTOM')),
    time_slot TEXT NOT NULL DEFAULT 'ANY' CHECK (time_slot IN ('T1', 'T2', 'T3', 'T4', 'T5', 'T6', 'ANY')),
    device_case TEXT NOT NULL DEFAULT 'case3' CHECK (device_case IN ('case1', 'case2', 'case3')),
    status TEXT NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'in_progress', 'done')),
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_nr_todos_status ON nr_collection_todos (status, device_case, created_at DESC);
