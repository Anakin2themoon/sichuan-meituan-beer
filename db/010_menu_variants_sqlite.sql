CREATE TABLE IF NOT EXISTS menu_variant_inspections(
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES menu_collection_sessions(id),
 evidence_id TEXT NOT NULL REFERENCES evidence(id), product_name TEXT NOT NULL,
 groups_json TEXT NOT NULL, selected_json TEXT NOT NULL, price_raw TEXT,
 display_price TEXT, price_semantics TEXT NOT NULL, status TEXT NOT NULL,
 reason TEXT, observed_at TEXT NOT NULL,
 UNIQUE(session_id,evidence_id,product_name)
);
