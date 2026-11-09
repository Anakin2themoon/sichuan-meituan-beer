-- Additive, idempotent MVP migration. Does not invent addresses or enqueue UI jobs.
CREATE TABLE IF NOT EXISTS sampling_targets(
 id TEXT PRIMARY KEY,
 city_code TEXT NOT NULL REFERENCES areas(code),
 district_code TEXT NOT NULL REFERENCES areas(code),
 slot TEXT NOT NULL,
 query_text TEXT NOT NULL,
 created_at TEXT NOT NULL,
 UNIQUE(city_code,district_code,slot)
);
CREATE TABLE IF NOT EXISTS sampling_runs(
 id TEXT PRIMARY KEY,
 target_id TEXT NOT NULL REFERENCES sampling_targets(id),
 channel TEXT NOT NULL CHECK(channel IN ('flash','food')),
 status TEXT NOT NULL DEFAULT 'planned',
 location_id TEXT REFERENCES locations(id),
 evidence_id TEXT REFERENCES evidence(id),
 reason TEXT,
 updated_at TEXT NOT NULL,
 UNIQUE(target_id,channel)
);
CREATE TABLE IF NOT EXISTS sampling_events(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 run_id TEXT NOT NULL REFERENCES sampling_runs(id),
 state TEXT NOT NULL,
 reason TEXT,
 evidence_id TEXT REFERENCES evidence(id),
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_sampling_runs_status ON sampling_runs(status,updated_at);

