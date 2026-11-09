CREATE TABLE IF NOT EXISTS menu_ui_observations(
 id TEXT PRIMARY KEY,
 shop_id TEXT NOT NULL REFERENCES shops(id),
 location_id TEXT NOT NULL REFERENCES locations(id),
 evidence_id TEXT NOT NULL REFERENCES evidence(id),
 context_evidence_id TEXT NOT NULL REFERENCES evidence(id),
 observed_at TEXT NOT NULL,
 product_name TEXT NOT NULL,
 primary_display_price TEXT,
 primary_display_raw TEXT,
 price_semantics TEXT NOT NULL,
 secondary_prices_json TEXT NOT NULL,
 sales_raw TEXT,
 beer_classification TEXT NOT NULL,
 variant_status TEXT NOT NULL,
 UNIQUE(shop_id,location_id,evidence_id,product_name)
);

