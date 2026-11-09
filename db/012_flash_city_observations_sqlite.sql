CREATE TABLE IF NOT EXISTS flash_city_contexts(
 id TEXT PRIMARY KEY, city_code TEXT NOT NULL REFERENCES areas(code), location_label TEXT NOT NULL,
 device_id TEXT NOT NULL, main_evidence_id TEXT NOT NULL REFERENCES evidence(id),
 flash_evidence_id TEXT NOT NULL REFERENCES evidence(id), observed_at TEXT NOT NULL,
 region_basis TEXT NOT NULL CHECK(region_basis='visible_city_address_chain'),
 delivery_verified INTEGER NOT NULL DEFAULT 0 CHECK(delivery_verified=0)
);
CREATE TABLE IF NOT EXISTS flash_alcohol_observations(
 id TEXT PRIMARY KEY, city_context_id TEXT NOT NULL REFERENCES flash_city_contexts(id),
 evidence_id TEXT NOT NULL REFERENCES evidence(id), observed_at TEXT NOT NULL,
 product_name_raw TEXT NOT NULL, store_name_raw TEXT NOT NULL,
 display_amount TEXT, display_price_raw TEXT, secondary_prices_json TEXT NOT NULL,
 price_semantics TEXT NOT NULL, sales_raw TEXT, delivery_raw TEXT,
 beer_classification TEXT NOT NULL, merchant_classification TEXT NOT NULL,
 specialist_candidate INTEGER NOT NULL,
 UNIQUE(city_context_id,evidence_id,product_name_raw,store_name_raw)
);
