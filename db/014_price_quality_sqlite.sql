CREATE TABLE IF NOT EXISTS flash_price_quality(
 observation_id TEXT PRIMARY KEY REFERENCES flash_alcohol_observations(id),
 included INTEGER NOT NULL, reasons_json TEXT NOT NULL, condition_text TEXT NOT NULL,
 rule_version INTEGER NOT NULL, updated_at TEXT NOT NULL
);
