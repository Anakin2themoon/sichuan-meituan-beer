CREATE TABLE IF NOT EXISTS flash_price_pairs(
 observation_id TEXT PRIMARY KEY REFERENCES flash_alcohol_observations(id),
 price TEXT, original_price TEXT, mapping_basis TEXT NOT NULL,
 parser_version INTEGER NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS city_collection_runs(
 id TEXT PRIMARY KEY, city_code TEXT NOT NULL REFERENCES areas(code), status TEXT NOT NULL,
 started_at TEXT NOT NULL, updated_at TEXT NOT NULL, config_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS city_collection_steps(
 id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES city_collection_runs(id),
 district_code TEXT NOT NULL REFERENCES areas(code), status TEXT NOT NULL, stage TEXT NOT NULL,
 result_json TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(run_id,district_code)
);
