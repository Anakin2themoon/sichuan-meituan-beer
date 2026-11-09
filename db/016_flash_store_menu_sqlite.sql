CREATE TABLE IF NOT EXISTS flash_store_sessions(
 id TEXT PRIMARY KEY,discovery_id TEXT NOT NULL REFERENCES flash_shop_discoveries(id),
 entry_evidence_id TEXT NOT NULL REFERENCES evidence(id),observed_at TEXT NOT NULL,
 shop_name_raw TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'partial',
 all_categories_verified INTEGER NOT NULL DEFAULT 0,all_variants_verified INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS flash_store_products(
 id TEXT PRIMARY KEY,session_id TEXT NOT NULL REFERENCES flash_store_sessions(id),
 evidence_id TEXT NOT NULL REFERENCES evidence(id),observed_at TEXT NOT NULL,
 product_name_raw TEXT NOT NULL,category_raw TEXT,display_amount TEXT,original_amount TEXT,
 display_price_raw TEXT,price_semantics TEXT NOT NULL,sales_raw TEXT,variant_trigger_visible INTEGER NOT NULL,
 secondary_prices_json TEXT NOT NULL,
 UNIQUE(session_id,evidence_id,product_name_raw)
);
