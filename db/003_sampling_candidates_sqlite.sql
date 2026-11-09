CREATE TABLE IF NOT EXISTS sampling_candidates(
 id TEXT PRIMARY KEY,
 city_code TEXT NOT NULL REFERENCES areas(code),
 district_code TEXT NOT NULL REFERENCES areas(code),
 label TEXT NOT NULL,
 address TEXT NOT NULL,
 source_poi_id TEXT,
 origin TEXT NOT NULL CHECK(origin='live_ui'),
 created_at TEXT NOT NULL,
 UNIQUE(city_code,district_code,label,address)
);
CREATE TABLE IF NOT EXISTS sampling_candidate_observations(
 id TEXT PRIMARY KEY,
 candidate_id TEXT NOT NULL REFERENCES sampling_candidates(id),
 evidence_id TEXT NOT NULL REFERENCES evidence(id),
 target_id TEXT REFERENCES sampling_targets(id),
 channel TEXT NOT NULL CHECK(channel IN ('flash','food')),
 observed_at TEXT NOT NULL,
 ui_rank INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_candidate_observations_target ON sampling_candidate_observations(target_id,evidence_id);

