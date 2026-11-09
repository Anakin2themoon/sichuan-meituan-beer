CREATE TABLE IF NOT EXISTS flash_shop_discoveries(
 id TEXT PRIMARY KEY,city_context_id TEXT NOT NULL REFERENCES flash_city_contexts(id),
 evidence_id TEXT NOT NULL REFERENCES evidence(id),observed_at TEXT NOT NULL,
 shop_name_raw TEXT NOT NULL,shop_sales_raw TEXT,delivery_raw TEXT,minimum_order_raw TEXT,
 merchant_classification TEXT NOT NULL,specialist_candidate INTEGER NOT NULL,
 query_raw TEXT NOT NULL,raw_texts_json TEXT NOT NULL,
 UNIQUE(city_context_id,evidence_id,shop_name_raw)
);
CREATE INDEX IF NOT EXISTS ix_flash_shops_context ON flash_shop_discoveries(city_context_id,shop_name_raw);
