CREATE TABLE IF NOT EXISTS flash_store_categories(
 session_id TEXT NOT NULL REFERENCES flash_store_sessions(id),category_raw TEXT NOT NULL,
 evidence_id TEXT NOT NULL REFERENCES evidence(id),observed_at TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending',pages_read INTEGER NOT NULL DEFAULT 0,
 end_verified INTEGER NOT NULL DEFAULT 0,variants_verified INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(session_id,category_raw)
);
