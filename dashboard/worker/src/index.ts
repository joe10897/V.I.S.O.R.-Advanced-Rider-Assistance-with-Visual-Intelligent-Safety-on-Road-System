// V.I.S.O.R. Unified Cloudflare Backend Worker (D1 + Auth + LINE SOS + v2.0 Research API + Optional R2 Media)
// Run `npx wrangler types` in dashboard/worker/ to regenerate exact binding types from wrangler.toml.

interface D1PreparedStatement {
  bind(...values: unknown[]): D1PreparedStatement;
  first<T = Record<string, unknown>>(colName?: string): Promise<T | null>;
  all<T = Record<string, unknown>>(): Promise<{ results: T[]; success: boolean; meta?: Record<string, unknown> }>;
  run(): Promise<{ success: boolean; meta?: Record<string, unknown> }>;
}

interface D1Database {
  prepare(query: string): D1PreparedStatement;
  batch(statements: D1PreparedStatement[]): Promise<unknown[]>;
}

interface WorkerEnv {
  VISOR_DB: D1Database;
  VISOR_MEDIA?: R2Bucket;
  AUTH_SECRET?: string;
  UPLOAD_SECRET?: string;
  LINE_CHANNEL_ACCESS_TOKEN?: string;
  LINE_CHANNEL_SECRET?: string;
  ALLOWED_ORIGIN?: string;
}

const ALLOWED_MEDIA_KEY = /^[a-zA-Z0-9_\-./]+$/;

const TABLE_SCHEMA: Record<string, { columns: string[]; jsonCols?: string[]; pk: string }> = {
  ride_history: {
    pk: "id",
    columns: [
      "id", "user_id", "ride_id", "class", "count", "time", "endtime", "duration",
      "location", "limit", "maxspeed", "lowspeed", "overspeed", "braking", "tilt", "score", "created_at",
    ],
  },
  day_ride: {
    pk: "id",
    columns: ["id", "user_id", "date_label", "avg_score", "total_trips", "total_overspeed", "total_breaking", "total_tilt", "updated_at"],
  },
  month_ride: {
    pk: "id",
    columns: ["id", "user_id", "month_label", "avg_score", "total_trips", "total_overspeed", "total_breaking", "total_tilt", "updated_at"],
  },
  ai_report: {
    pk: "id",
    columns: ["id", "user_id", "report", "created_at"],
  },
  line_contact_person: {
    pk: "id",
    columns: ["id", "user_id", "line_user_id", "verification_code", "contact_name", "status", "created_at"],
  },
  nr_rides: {
    pk: "ride_id",
    columns: [
      "ride_id", "user_id", "route_id", "road_type", "time_slot", "weather", "illumination",
      "traffic_density", "traffic_level", "split_group", "model_version", "device_case",
      "duration_sec", "distance_km", "avg_fps", "avg_latency_ms", "max_cpu_temp",
      "hard_example_count", "r2_video_prefix", "created_at",
    ],
  },
  nr_hard_examples: {
    pk: "id",
    jsonCols: ["reason_tags"],
    columns: [
      "id", "ride_id", "frame_id", "camera", "r2_image_key", "detected_class",
      "confidence", "roll_deg", "reason_tags", "triage_status", "created_at",
    ],
  },
  nr_model_evals: {
    pk: "id",
    columns: [
      "id", "model_version", "scenario_axis", "scenario_value", "precision",
      "recall", "f1", "map50", "map50_95", "fnr", "fps", "latency_ms", "evaluated_at",
    ],
  },
  nr_collection_todos: {
    pk: "id",
    columns: ["id", "road_name", "route_id", "time_slot", "device_case", "status", "notes", "created_at", "completed_at"],
  },
};

const OPERATORS: Record<string, string> = {
  eq: "=",
  neq: "!=",
  gt: ">",
  gte: ">=",
  lt: "<",
  lte: "<=",
};

function buildCorsHeaders(origin: string): HeadersInit {
  return {
    "Access-Control-Allow-Origin": origin || "*",
    "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "Authorization, Content-Type, x-visor-token, Prefer",
    "Access-Control-Max-Age": "86400",
  };
}

function jsonRes(body: unknown, status: number, corsOrigin: string): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...buildCorsHeaders(corsOrigin),
    },
  });
}

function toHex(buf: ArrayBuffer | Uint8Array): string {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  return Array.from(bytes).map((b) => b.toString(16).padStart(2, "0")).join("");
}

function fromHex(hex: string): Uint8Array {
  const arr = new Uint8Array(Math.floor(hex.length / 2));
  for (let i = 0; i < arr.length; i++) {
    arr[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  }
  return arr;
}

function base64UrlEncode(data: Uint8Array | string): string {
  const bytes = typeof data === "string" ? new TextEncoder().encode(data) : data;
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function base64UrlDecode(str: string): Uint8Array {
  const pad = str.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((str.length + 3) % 4);
  const bin = atob(pad);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes;
}

async function hashPassword(password: string, saltHex: string): Promise<string> {
  const enc = new TextEncoder();
  const keyMaterial = await crypto.subtle.importKey("raw", enc.encode(password), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits(
    { name: "PBKDF2", salt: fromHex(saltHex), iterations: 100000, hash: "SHA-256" },
    keyMaterial,
    256
  );
  return toHex(bits);
}

async function signJwt(payload: Record<string, unknown>, secret: string): Promise<string> {
  const headerB64 = base64UrlEncode(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const payloadB64 = base64UrlEncode(JSON.stringify(payload));
  const data = `${headerB64}.${payloadB64}`;
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(data));
  return `${data}.${base64UrlEncode(new Uint8Array(sig))}`;
}

async function verifyJwt(token: string, secret: string): Promise<Record<string, unknown> | null> {
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  const [headerB64, payloadB64, sigB64] = parts;
  let header: Record<string, unknown>;
  let payload: Record<string, unknown>;
  let providedSig: Uint8Array;
  try {
    const decoder = new TextDecoder();
    header = JSON.parse(decoder.decode(base64UrlDecode(headerB64))) as Record<string, unknown>;
    payload = JSON.parse(decoder.decode(base64UrlDecode(payloadB64))) as Record<string, unknown>;
    providedSig = base64UrlDecode(sigB64);
  } catch {
    return null;
  }
  if (!header || typeof header !== "object" || header.alg !== "HS256") return null;
  const data = `${headerB64}.${payloadB64}`;
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const expectedSig = new Uint8Array(await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(data)));
  if (expectedSig.length !== providedSig.length) return null;
  if (!crypto.subtle.timingSafeEqual(expectedSig, providedSig)) return null;
  if (!payload || typeof payload !== "object") return null;
  if (typeof payload.exp !== "number" || !Number.isFinite(payload.exp) || Date.now() / 1000 > payload.exp) {
    return null;
  }
  return payload;
}

async function verifyBearerSecret(authHeader: string | null, expectedSecret: string | undefined): Promise<boolean> {
  if (!authHeader || !expectedSecret || !authHeader.startsWith("Bearer ")) return false;
  const provided = authHeader.slice(7).trim();
  if (!provided) return false;
  const enc = new TextEncoder();
  const [h1, h2] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(provided)),
    crypto.subtle.digest("SHA-256", enc.encode(expectedSecret)),
  ]);
  return crypto.subtle.timingSafeEqual(h1, h2);
}

async function getSessionUser(request: Request, env: WorkerEnv): Promise<Record<string, unknown> | null> {
  if (!env.AUTH_SECRET) return null;
  const auth = request.headers.get("Authorization");
  if (!auth || !auth.startsWith("Bearer ")) return null;
  const token = auth.slice(7).trim();
  const claims = await verifyJwt(token, env.AUTH_SECRET);
  if (!claims || typeof claims.sub !== "string") return null;
  return {
    id: claims.sub,
    email: claims.email || `${claims.username || "rider"}@visor.com`,
    user_metadata: { display_name: claims.display_name || claims.username || "Rider" },
  };
}

async function recomputeUserAggregates(db: D1Database, userId: string, timeIso: string): Promise<void> {
  const dateLabel = String(timeIso || "").slice(0, 10);
  const monthLabel = String(timeIso || "").slice(0, 7);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dateLabel)) return;

  const dayStats = await db
    .prepare(
      `SELECT
        COUNT(DISTINCT COALESCE(ride_id, CAST(id AS TEXT))) AS total_trips,
        COALESCE(SUM(CASE WHEN class = 'overspeed' THEN MAX(count, 1) ELSE 0 END), 0) AS total_overspeed,
        COALESCE(SUM(CASE WHEN class = 'braking' THEN MAX(count, 1) ELSE 0 END), 0) AS total_breaking,
        COALESCE(SUM(CASE WHEN class = 'tilt' THEN MAX(count, 1) ELSE 0 END), 0) AS total_tilt
       FROM ride_history
       WHERE user_id = ? AND substr("time", 1, 10) = ?`
    )
    .bind(userId, dateLabel)
    .first<{ total_trips: number; total_overspeed: number; total_breaking: number; total_tilt: number }>();

  const dayAvgRow = await db
    .prepare(
      `SELECT ROUND(AVG(ride_score), 1) AS avg_score FROM (
         SELECT MIN(score) AS ride_score FROM ride_history
         WHERE user_id = ? AND substr("time", 1, 10) = ?
         GROUP BY COALESCE(ride_id, CAST(id AS TEXT))
       )`
    )
    .bind(userId, dateLabel)
    .first<{ avg_score: number | null }>();

  await db
    .prepare(
      `INSERT INTO day_ride (user_id, date_label, avg_score, total_trips, total_overspeed, total_breaking, total_tilt, updated_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))
       ON CONFLICT(user_id, date_label) DO UPDATE SET
         avg_score = excluded.avg_score,
         total_trips = excluded.total_trips,
         total_overspeed = excluded.total_overspeed,
         total_breaking = excluded.total_breaking,
         total_tilt = excluded.total_tilt,
         updated_at = datetime('now')`
    )
    .bind(
      userId,
      dateLabel,
      dayAvgRow?.avg_score ?? 100,
      dayStats?.total_trips ?? 0,
      dayStats?.total_overspeed ?? 0,
      dayStats?.total_breaking ?? 0,
      dayStats?.total_tilt ?? 0
    )
    .run();

  if (/^\d{4}-\d{2}$/.test(monthLabel)) {
    const monthStats = await db
      .prepare(
        `SELECT
          COALESCE(SUM(total_trips), 0) AS total_trips,
          ROUND(COALESCE(AVG(avg_score), 100), 1) AS avg_score,
          COALESCE(SUM(total_overspeed), 0) AS total_overspeed,
          COALESCE(SUM(total_breaking), 0) AS total_breaking,
          COALESCE(SUM(total_tilt), 0) AS total_tilt
         FROM day_ride
         WHERE user_id = ? AND substr(date_label, 1, 7) = ?`
      )
      .bind(userId, monthLabel)
      .first<{ total_trips: number; avg_score: number; total_overspeed: number; total_breaking: number; total_tilt: number }>();

    await db
      .prepare(
        `INSERT INTO month_ride (user_id, month_label, avg_score, total_trips, total_overspeed, total_breaking, total_tilt, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))
         ON CONFLICT(user_id, month_label) DO UPDATE SET
           avg_score = excluded.avg_score,
           total_trips = excluded.total_trips,
           total_overspeed = excluded.total_overspeed,
           total_breaking = excluded.total_breaking,
           total_tilt = excluded.total_tilt,
           updated_at = datetime('now')`
      )
      .bind(
        userId,
        monthLabel,
        monthStats?.avg_score ?? 100,
        monthStats?.total_trips ?? 0,
        monthStats?.total_overspeed ?? 0,
        monthStats?.total_breaking ?? 0,
        monthStats?.total_tilt ?? 0
      )
      .run();
  }
}

async function handleAuth(request: Request, env: WorkerEnv, subPath: string, corsOrigin: string): Promise<Response> {
  if (!env.AUTH_SECRET) {
    return jsonRes({ error: { message: "Server AUTH_SECRET not configured" } }, 500, corsOrigin);
  }

  if (subPath === "/api/auth/session" && request.method === "GET") {
    const user = await getSessionUser(request, env);
    return jsonRes({ data: { user, session: user ? { user } : null }, error: null }, 200, corsOrigin);
  }

  if (subPath === "/api/auth/logout" && request.method === "POST") {
    return jsonRes({ error: null }, 200, corsOrigin);
  }

  const body = (await request.json().catch(() => ({}))) as Record<string, unknown>;
  const rawEmail = String(body.email || "").trim().toLowerCase();
  const password = String(body.password || "");

  if (subPath === "/api/auth/signup" && request.method === "POST") {
    if (!rawEmail || password.length < 6) {
      return jsonRes({ data: { user: null }, error: { message: "請提供有效帳號與至少 6 字元密碼" } }, 400, corsOrigin);
    }
    const meta = (body.options as Record<string, unknown> | undefined)?.data as Record<string, unknown> | undefined;
    const displayName = String(meta?.display_name || body.display_name || rawEmail.split("@")[0]).trim();
    const username = displayName.toLowerCase();

    const existing = await env.VISOR_DB
      .prepare("SELECT id FROM users WHERE lower(email) = ? OR lower(username) = ?")
      .bind(rawEmail, username)
      .first();
    if (existing) {
      return jsonRes({ data: { user: null }, error: { message: "User already registered" } }, 409, corsOrigin);
    }

    const saltBytes = new Uint8Array(16);
    crypto.getRandomValues(saltBytes);
    const saltHex = toHex(saltBytes);
    const passHash = await hashPassword(password, saltHex);
    const userId = crypto.randomUUID();

    await env.VISOR_DB
      .prepare("INSERT INTO users (id, username, email, display_name, password_hash, password_salt) VALUES (?, ?, ?, ?, ?, ?)")
      .bind(userId, username, rawEmail, displayName, passHash, saltHex)
      .run();

    const userObj = { id: userId, email: rawEmail, user_metadata: { display_name: displayName } };
    const token = await signJwt(
      { sub: userId, email: rawEmail, username, display_name: displayName, exp: Math.floor(Date.now() / 1000) + 60 * 60 * 24 * 30 },
      env.AUTH_SECRET
    );
    return jsonRes({ data: { user: userObj, session: { access_token: token, user: userObj } }, error: null }, 200, corsOrigin);
  }

  if (subPath === "/api/auth/login" && request.method === "POST") {
    const rawUser = String(body.username || rawEmail).trim().toLowerCase();
    if (!rawUser || !password) {
      return jsonRes({ data: { user: null, session: null }, error: { message: "Invalid login credentials" } }, 401, corsOrigin);
    }

    const row = await env.VISOR_DB
      .prepare("SELECT id, username, email, display_name, password_hash, password_salt FROM users WHERE lower(email) = ? OR lower(username) = ?")
      .bind(rawEmail || rawUser, rawUser)
      .first<{ id: string; username: string; email: string; display_name: string; password_hash: string; password_salt: string }>();

    if (!row) {
      return jsonRes({ data: { user: null, session: null }, error: { message: "Invalid login credentials" } }, 401, corsOrigin);
    }

    const calcHex = await hashPassword(password, row.password_salt);
    const expectedBytes = fromHex(row.password_hash);
    const providedBytes = fromHex(calcHex);
    const match = expectedBytes.length === providedBytes.length && crypto.subtle.timingSafeEqual(expectedBytes, providedBytes);
    if (!match) {
      return jsonRes({ data: { user: null, session: null }, error: { message: "Invalid login credentials" } }, 401, corsOrigin);
    }

    const userObj = { id: row.id, email: row.email, user_metadata: { display_name: row.display_name || row.username } };
    const token = await signJwt(
      { sub: row.id, email: row.email, username: row.username, display_name: row.display_name, exp: Math.floor(Date.now() / 1000) + 60 * 60 * 24 * 30 },
      env.AUTH_SECRET
    );
    return jsonRes({ data: { user: userObj, session: { access_token: token, user: userObj } }, error: null }, 200, corsOrigin);
  }

  return jsonRes({ error: { message: "Unsupported auth route" } }, 404, corsOrigin);
}

interface FilterSpec {
  col: string;
  op: string;
  val: unknown;
}

function buildWhereClause(
  filters: FilterSpec[] | undefined,
  allowedCols: string[]
): { clause: string; params: unknown[] } | { error: string } {
  if (!Array.isArray(filters) || filters.length === 0) {
    return { clause: "", params: [] };
  }
  const parts: string[] = [];
  const params: unknown[] = [];
  for (const f of filters) {
    if (!allowedCols.includes(f.col)) {
      return { error: `Invalid column in filter: ${f.col}` };
    }
    const sqlOp = OPERATORS[f.op];
    if (!sqlOp) {
      return { error: `Invalid operator: ${f.op}` };
    }
    parts.push(`"${f.col}" ${sqlOp} ?`);
    params.push(f.val ?? null);
  }
  return { clause: " WHERE " + parts.join(" AND "), params };
}

function serializeValue(val: unknown, col: string, jsonCols?: string[]): unknown {
  if (val === undefined) return null;
  if (jsonCols?.includes(col) && typeof val !== "string") {
    return JSON.stringify(val ?? []);
  }
  return val;
}

function hydrateRows(rows: Record<string, unknown>[], jsonCols?: string[]): Record<string, unknown>[] {
  if (!jsonCols || jsonCols.length === 0) return rows;
  return rows.map((r) => {
    const out = { ...r };
    for (const jc of jsonCols) {
      if (typeof out[jc] === "string") {
        try {
          out[jc] = JSON.parse(out[jc] as string);
        } catch {
          out[jc] = [];
        }
      }
    }
    return out;
  });
}

const USER_SCOPED_TABLES = new Set(["ride_history", "day_ride", "month_ride", "ai_report", "line_contact_person"]);
const AUTH_REQUIRED_WRITE_TABLES = new Set(["line_contact_person", "ai_report"]);

async function handleDbQuery(request: Request, env: WorkerEnv, table: string, corsOrigin: string): Promise<Response> {
  const schema = TABLE_SCHEMA[table];
  if (!schema) {
    return jsonRes({ data: null, error: { message: `Table '${table}' is not allowed` } }, 403, corsOrigin);
  }

  const body = (await request.json().catch(() => ({}))) as Record<string, unknown>;
  const op = String(body.op || "select");
  const filters = Array.isArray(body.filters) ? ([...(body.filters as FilterSpec[])]) : [];

  const authHeader = request.headers.get("Authorization");
  const hasAuthHeader = Boolean(authHeader && authHeader.trim().length > 0);
  let sessionUser: Record<string, unknown> | null = null;
  if (hasAuthHeader) {
    sessionUser = await getSessionUser(request, env);
    if (!sessionUser || typeof sessionUser.id !== "string") {
      return jsonRes({ data: null, error: { message: "Unauthorized" } }, 401, corsOrigin);
    }
  } else if (AUTH_REQUIRED_WRITE_TABLES.has(table) && ["insert", "upsert", "update", "delete"].includes(op)) {
    return jsonRes({ data: null, error: { message: "Unauthorized: authentication required for writes" } }, 401, corsOrigin);
  }

  const isUserScoped = Boolean(sessionUser && typeof sessionUser.id === "string" && USER_SCOPED_TABLES.has(table));
  if (isUserScoped && sessionUser) {
    const uid = sessionUser.id as string;
    for (const f of filters) {
      if (f.col === "user_id" && (f.op !== "eq" || f.val !== uid)) {
        return jsonRes({ data: null, error: { message: "Forbidden: user_id mismatch" } }, 403, corsOrigin);
      }
    }
    const hasOwnUidEq = filters.some((f) => f.col === "user_id" && f.op === "eq" && f.val === uid);
    if (!hasOwnUidEq && (op === "select" || op === "update" || op === "delete")) {
      filters.push({ col: "user_id", op: "eq", val: uid });
    }
  }

  if (op === "select") {
    const whereRes = buildWhereClause(filters, schema.columns);
    if ("error" in whereRes) return jsonRes({ data: null, error: { message: whereRes.error } }, 400, corsOrigin);

    if (body.head === true && body.count === "exact") {
      const sql = `SELECT COUNT(*) AS cnt FROM "${table}"${whereRes.clause}`;
      const row = await env.VISOR_DB.prepare(sql).bind(...whereRes.params).first<{ cnt: number }>();
      return jsonRes({ data: null, count: row?.cnt ?? 0, error: null }, 200, corsOrigin);
    }

    const reqColsRaw = typeof body.columns === "string" && body.columns !== "*"
      ? body.columns.split(",").map((s) => s.trim()).filter((c) => schema.columns.includes(c))
      : [];
    const colExpr = reqColsRaw.length > 0 ? reqColsRaw.map((c) => `"${c}"`).join(", ") : "*";

    let sql = `SELECT ${colExpr} FROM "${table}"${whereRes.clause}`;
    const order = body.order as { col?: string; ascending?: boolean } | undefined;
    if (order?.col && schema.columns.includes(order.col)) {
      sql += ` ORDER BY "${order.col}" ${order.ascending === false ? "DESC" : "ASC"}`;
    }
    if (typeof body.limit === "number" && body.limit > 0) {
      sql += ` LIMIT ${Math.min(1000, Math.floor(body.limit))}`;
    }

    const res = await env.VISOR_DB.prepare(sql).bind(...whereRes.params).all();
    const rows = hydrateRows(res.results || [], schema.jsonCols);
    if (body.maybeSingle === true) {
      return jsonRes({ data: rows[0] || null, error: null }, 200, corsOrigin);
    }
    return jsonRes({ data: rows, count: rows.length, error: null }, 200, corsOrigin);
  }

  if (op === "insert" || op === "upsert") {
    const rawRows = Array.isArray(body.rows) ? (body.rows as Record<string, unknown>[]) : [];
    if (rawRows.length === 0) return jsonRes({ data: [], error: null }, 200, corsOrigin);

    let conflictCols: string[] = [schema.pk];
    if (typeof body.onConflict === "string" && body.onConflict.trim().length > 0) {
      const requestedCols = body.onConflict.split(",").map((c) => c.trim()).filter(Boolean);
      if (requestedCols.length === 0 || requestedCols.some((c) => !schema.columns.includes(c))) {
        return jsonRes({ data: null, error: { message: `Invalid onConflict column(s): ${body.onConflict}` } }, 400, corsOrigin);
      }
      conflictCols = requestedCols;
    }
    const conflictExpr = conflictCols.map((c) => `"${c}"`).join(", ");
    const conflictSet = new Set(conflictCols);

    const stmts: D1PreparedStatement[] = [];
    const aggregatePairs = new Map<string, { userId: string; timeIso: string }>();

    for (const rawRow of rawRows) {
      const rowObj = { ...rawRow };
      if (sessionUser && typeof sessionUser.id === "string" && schema.columns.includes("user_id")) {
        if (isUserScoped && rowObj.user_id !== undefined && rowObj.user_id !== null && rowObj.user_id !== "" && rowObj.user_id !== sessionUser.id) {
          return jsonRes({ data: null, error: { message: "Forbidden: user_id mismatch" } }, 403, corsOrigin);
        }
        if (!rowObj.user_id) {
          rowObj.user_id = sessionUser.id;
        }
      }
      const cols = Object.keys(rowObj).filter((c) => schema.columns.includes(c));
      if (cols.length === 0) continue;
      const colList = cols.map((c) => `"${c}"`).join(", ");
      const placeholders = cols.map(() => "?").join(", ");
      const values = cols.map((c) => serializeValue(rowObj[c], c, schema.jsonCols));

      let sql = `INSERT INTO "${table}" (${colList}) VALUES (${placeholders})`;
      if (op === "upsert") {
        const updates = cols.filter((c) => !conflictSet.has(c)).map((c) => `"${c}" = excluded."${c}"`).join(", ");
        if (updates) {
          sql += ` ON CONFLICT(${conflictExpr}) DO UPDATE SET ${updates}`;
        } else {
          sql += ` ON CONFLICT(${conflictExpr}) DO NOTHING`;
        }
      }
      stmts.push(env.VISOR_DB.prepare(sql).bind(...values));

      if (table === "ride_history" && typeof rowObj.user_id === "string" && typeof rowObj.time === "string") {
        const key = `${rowObj.user_id}::${rowObj.time.slice(0, 10)}`;
        aggregatePairs.set(key, { userId: rowObj.user_id, timeIso: rowObj.time });
      }
    }

    if (stmts.length > 0) {
      await env.VISOR_DB.batch(stmts);
    }
    if (aggregatePairs.size > 0) {
      for (const pair of aggregatePairs.values()) {
        await recomputeUserAggregates(env.VISOR_DB, pair.userId, pair.timeIso);
      }
    }
    return jsonRes({ data: rawRows, error: null }, 200, corsOrigin);
  }

  if (op === "update") {
    const valuesObj = (body.values || {}) as Record<string, unknown>;
    if (isUserScoped && sessionUser && Object.prototype.hasOwnProperty.call(valuesObj, "user_id") && valuesObj.user_id !== sessionUser.id) {
      return jsonRes({ data: null, error: { message: "Forbidden: cannot reassign user_id" } }, 403, corsOrigin);
    }
    const updateCols = Object.keys(valuesObj).filter((c) => schema.columns.includes(c) && c !== schema.pk);
    if (updateCols.length === 0) {
      return jsonRes({ data: null, error: { message: "No valid columns to update" } }, 400, corsOrigin);
    }
    const whereRes = buildWhereClause(filters, schema.columns);
    if ("error" in whereRes) return jsonRes({ data: null, error: { message: whereRes.error } }, 400, corsOrigin);
    if (!whereRes.clause) return jsonRes({ data: null, error: { message: "Update requires at least one filter" } }, 400, corsOrigin);

    const setClause = updateCols.map((c) => `"${c}" = ?`).join(", ");
    const setVals = updateCols.map((c) => serializeValue(valuesObj[c], c, schema.jsonCols));
    const sql = `UPDATE "${table}" SET ${setClause}${whereRes.clause}`;
    await env.VISOR_DB.prepare(sql).bind(...setVals, ...whereRes.params).run();
    return jsonRes({ data: [valuesObj], error: null }, 200, corsOrigin);
  }

  if (op === "delete") {
    const whereRes = buildWhereClause(filters, schema.columns);
    if ("error" in whereRes) return jsonRes({ data: null, error: { message: whereRes.error } }, 400, corsOrigin);
    if (!whereRes.clause) return jsonRes({ data: null, error: { message: "Delete requires at least one filter" } }, 400, corsOrigin);
    const sql = `DELETE FROM "${table}"${whereRes.clause}`;
    await env.VISOR_DB.prepare(sql).bind(...whereRes.params).run();
    return jsonRes({ data: null, error: null }, 200, corsOrigin);
  }

  return jsonRes({ data: null, error: { message: `Unsupported op: ${op}` } }, 400, corsOrigin);
}

async function handleSendSos(request: Request, env: WorkerEnv, corsOrigin: string): Promise<Response> {
  const body = (await request.json().catch(() => ({}))) as Record<string, unknown>;
  const userId = String(body.user_id || "").trim();
  const message = String(body.message || "🚨【V.I.S.O.R. 緊急求救】騎士發生狀況，請立即查看位置！");
  const loc = (body.location || {}) as { lat?: number; lng?: number };

  const authHeader = request.headers.get("Authorization");
  if (authHeader && authHeader.trim().length > 0) {
    const sessionUser = await getSessionUser(request, env);
    if (!sessionUser || typeof sessionUser.id !== "string") {
      return jsonRes({ data: null, error: { message: "Unauthorized" } }, 401, corsOrigin);
    }
    if (!userId) {
      return jsonRes({ data: null, error: { message: "缺少 user_id，無法查詢緊急聯絡人" } }, 400, corsOrigin);
    }
    if (sessionUser.id !== userId) {
      return jsonRes({ data: null, error: { message: "Forbidden: user_id mismatch" } }, 403, corsOrigin);
    }
  } else if (!userId) {
    return jsonRes({ data: null, error: { message: "缺少 user_id，無法查詢緊急聯絡人" } }, 400, corsOrigin);
  }

  const contactsRes = await env.VISOR_DB
    .prepare("SELECT id, line_user_id, contact_name FROM line_contact_person WHERE user_id = ? AND status = 'verified'")
    .bind(userId)
    .all<{ id: number; line_user_id: string | null; contact_name: string | null }>();
  const contacts = contactsRes.results || [];
  if (contacts.length === 0) {
    return jsonRes({ data: null, error: { message: "尚未綁定已驗證的 LINE 緊急聯絡人" } }, 404, corsOrigin);
  }

  if (!env.LINE_CHANNEL_ACCESS_TOKEN) {
    return jsonRes(
      {
        data: null,
        error: {
          message: "Cloudflare Worker 尚未設定 LINE_CHANNEL_ACCESS_TOKEN（請管理員執行 wrangler secret put 後即可觸發實際推播）",
        },
      },
      400,
      corsOrigin
    );
  }

  const lineMessages: Array<Record<string, unknown>> = [{ type: "text", text: message }];
  if (typeof loc.lat === "number" && typeof loc.lng === "number" && !Number.isNaN(loc.lat) && !Number.isNaN(loc.lng)) {
    lineMessages.push({
      type: "location",
      title: "V.I.S.O.R. 騎士緊急定位",
      address: `${loc.lat.toFixed(6)}, ${loc.lng.toFixed(6)}`,
      latitude: loc.lat,
      longitude: loc.lng,
    });
  }

  let sentCount = 0;
  for (const c of contacts) {
    if (!c.line_user_id) continue;
    const pushRes = await fetch("https://api.line.me/v2/bot/message/push", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${env.LINE_CHANNEL_ACCESS_TOKEN}`,
      },
      body: JSON.stringify({ to: c.line_user_id, messages: lineMessages }),
    });
    if (pushRes.ok) {
      sentCount += 1;
    } else {
      const errBody = await pushRes.text().catch(() => "");
      console.error(JSON.stringify({ message: "LINE push failed", contact_id: c.id, status: pushRes.status, error: errBody.slice(0, 300) }));
    }
  }

  return jsonRes({ data: { sent: sentCount > 0, delivered_count: sentCount, total_contacts: contacts.length }, error: null }, 200, corsOrigin);
}

async function handleLineWebhook(request: Request, env: WorkerEnv, corsOrigin: string): Promise<Response> {
  const rawBody = await request.text();
  if (env.LINE_CHANNEL_SECRET) {
    const sigHeader = request.headers.get("x-line-signature") || "";
    const key = await crypto.subtle.importKey(
      "raw",
      new TextEncoder().encode(env.LINE_CHANNEL_SECRET),
      { name: "HMAC", hash: "SHA-256" },
      false,
      ["sign"]
    );
    const mac = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(rawBody));
    const expectedB64 = btoa(String.fromCharCode(...new Uint8Array(mac)));
    const enc = new TextEncoder();
    const [h1, h2] = await Promise.all([
      crypto.subtle.digest("SHA-256", enc.encode(sigHeader)),
      crypto.subtle.digest("SHA-256", enc.encode(expectedB64)),
    ]);
    if (!crypto.subtle.timingSafeEqual(h1, h2)) {
      return jsonRes({ error: "Invalid LINE signature" }, 401, corsOrigin);
    }
  }

  let body: { events?: Array<Record<string, unknown>> };
  try {
    body = JSON.parse(rawBody || "{}") as { events?: Array<Record<string, unknown>> };
  } catch {
    return jsonRes({ error: "Invalid JSON body" }, 400, corsOrigin);
  }
  const events = Array.isArray(body.events) ? body.events : [];

  for (const ev of events) {
    const msg = ev.message as { type?: string; text?: string } | undefined;
    const source = ev.source as { userId?: string } | undefined;
    const replyToken = ev.replyToken as string | undefined;
    if (ev.type === "message" && msg?.type === "text" && source?.userId) {
      const codeMatch = (msg.text || "").trim().match(/^\d{6}$/);
      if (!codeMatch) continue;
      const code = codeMatch[0];
      const pending = await env.VISOR_DB
        .prepare("SELECT id, user_id FROM line_contact_person WHERE verification_code = ? AND status = 'pending'")
        .bind(code)
        .first<{ id: number; user_id: string }>();

      let replyText = "❌ 驗證碼無效或已過期，請在 V.I.S.O.R. App 重新產生驗證碼。";
      if (pending) {
        let displayName = "LINE 緊急聯絡人";
        if (env.LINE_CHANNEL_ACCESS_TOKEN) {
          const profRes = await fetch(`https://api.line.me/v2/bot/profile/${source.userId}`, {
            headers: { Authorization: `Bearer ${env.LINE_CHANNEL_ACCESS_TOKEN}` },
          });
          if (profRes.ok) {
            const prof = (await profRes.json()) as { displayName?: string };
            if (prof.displayName) displayName = prof.displayName;
          }
        }
        await env.VISOR_DB
          .prepare("UPDATE line_contact_person SET status = 'verified', line_user_id = ?, contact_name = ? WHERE id = ?")
          .bind(source.userId, displayName, pending.id)
          .run();
        replyText = `✅ 綁定成功！您（${displayName}）已成為 V.I.S.O.R. 騎士的緊急聯絡人，發生緊急狀況時系統會第一時間推播通知您。`;
      }

      if (replyToken && env.LINE_CHANNEL_ACCESS_TOKEN) {
        await fetch("https://api.line.me/v2/bot/message/reply", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${env.LINE_CHANNEL_ACCESS_TOKEN}`,
          },
          body: JSON.stringify({ replyToken, messages: [{ type: "text", text: replyText }] }),
        });
      }
    }
  }

  return jsonRes({ ok: true }, 200, corsOrigin);
}

export default {
  async fetch(request: Request, env: WorkerEnv): Promise<Response> {
    const corsOrigin = env.ALLOWED_ORIGIN || "*";
    const url = new URL(request.url);
    const pathname = url.pathname;

    try {
      if (request.method === "OPTIONS") {
        return new Response(null, { status: 204, headers: buildCorsHeaders(corsOrigin) });
      }

      if (pathname === "/health" && request.method === "GET") {
        await env.VISOR_DB.prepare("SELECT 1").first();
        return jsonRes(
          {
            status: "ok",
            service: "visor-api",
            database: "visor-db (Cloudflare D1)",
            d1_ok: true,
            server_time: new Date().toISOString(),
            r2_enabled: Boolean(env.VISOR_MEDIA),
            line_configured: Boolean(env.LINE_CHANNEL_ACCESS_TOKEN),
          },
          200,
          corsOrigin
        );
      }

      if (pathname.startsWith("/api/auth/")) {
        return await handleAuth(request, env, pathname, corsOrigin);
      }

      if (pathname.startsWith("/api/db/") && pathname.endsWith("/query") && request.method === "POST") {
        const segments = pathname.split("/").filter(Boolean);
        const table = segments[2] || "";
        return await handleDbQuery(request, env, table, corsOrigin);
      }

      if (pathname === "/api/functions/send-sos" && request.method === "POST") {
        return await handleSendSos(request, env, corsOrigin);
      }

      if (pathname === "/api/line/webhook" && request.method === "POST") {
        return await handleLineWebhook(request, env, corsOrigin);
      }

      if (pathname.startsWith("/api/media/")) {
        if (!env.VISOR_MEDIA) {
          return jsonRes(
            { error: "R2 storage not enabled yet. Enable R2 in Cloudflare Dashboard and attach VISOR_MEDIA bucket." },
            501,
            corsOrigin
          );
        }
        let rawKey: string;
        try {
          rawKey = decodeURIComponent(pathname.slice("/api/media/".length)).replace(/^\/+/, "");
        } catch {
          return jsonRes({ error: "Invalid media key encoding" }, 400, corsOrigin);
        }
        if (!rawKey || rawKey.includes("..") || !ALLOWED_MEDIA_KEY.test(rawKey)) {
          return jsonRes({ error: "Invalid media key" }, 400, corsOrigin);
        }
        if (request.method === "PUT") {
          const authorized = await verifyBearerSecret(request.headers.get("Authorization"), env.UPLOAD_SECRET);
          if (!authorized) return jsonRes({ error: "Unauthorized" }, 401, corsOrigin);
          if (!request.body) return jsonRes({ error: "Missing body stream" }, 400, corsOrigin);
          const contentType = request.headers.get("Content-Type") || "application/octet-stream";
          const putRes = await env.VISOR_MEDIA.put(rawKey, request.body, { httpMetadata: { contentType } });
          return jsonRes({ ok: true, key: rawKey, size: putRes?.size ?? 0, etag: putRes?.etag ?? null }, 201, corsOrigin);
        }
        if (request.method === "GET") {
          const obj = await env.VISOR_MEDIA.get(rawKey);
          if (!obj) return jsonRes({ error: "Not found" }, 404, corsOrigin);
          const headers = new Headers(buildCorsHeaders(corsOrigin));
          obj.writeHttpMetadata(headers);
          headers.set("etag", obj.httpEtag);
          headers.set("Cache-Control", "public, max-age=86400");
          return new Response(obj.body, { status: 200, headers });
        }
        return jsonRes({ error: "Method not allowed" }, 405, corsOrigin);
      }

      return jsonRes({ error: "Not found", path: pathname }, 404, corsOrigin);
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      console.error(JSON.stringify({ message: "visor-api unhandled error", path: pathname, error: message }));
      return jsonRes({ error: { message } }, 500, corsOrigin);
    }
  },
};
