CREATE TABLE IF NOT EXISTS collection_tasks(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('native_address','food_directory','food_menu')),
 device_id TEXT NOT NULL, channel TEXT NOT NULL CHECK(channel IN ('food','flash')),
 scope_key TEXT NOT NULL, payload_json TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('queued','running','partial','complete','needs_review','blocked','cancelled')),
 attempt_count INTEGER NOT NULL DEFAULT 0, lease_token TEXT, lease_expires_at TEXT,
 checkpoint_json TEXT NOT NULL DEFAULT '{}', result_json TEXT, reason TEXT,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 UNIQUE(kind,device_id,channel,scope_key)
);
CREATE INDEX IF NOT EXISTS ix_collection_task_claim ON collection_tasks(status,created_at,id);
CREATE TABLE IF NOT EXISTS collection_task_events(
 id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL REFERENCES collection_tasks(id),
 status TEXT NOT NULL, reason TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS menu_collection_sessions(
 id TEXT PRIMARY KEY, shop_id TEXT NOT NULL REFERENCES shops(id),
 confirmation_id TEXT NOT NULL REFERENCES location_channel_confirmations(id),
 context_evidence_id TEXT NOT NULL REFERENCES evidence(id),
 status TEXT NOT NULL, reason TEXT, checkpoint_json TEXT NOT NULL,
 started_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS qualified_price_proofs(
 price_id TEXT PRIMARY KEY REFERENCES prices(id), session_id TEXT NOT NULL REFERENCES menu_collection_sessions(id),
 evidence_id TEXT NOT NULL REFERENCES evidence(id), product_name_raw TEXT NOT NULL,
 variant_json TEXT NOT NULL, selection_basis TEXT NOT NULL,
 price_semantics TEXT NOT NULL CHECK(price_semantics='standard_display')
);
