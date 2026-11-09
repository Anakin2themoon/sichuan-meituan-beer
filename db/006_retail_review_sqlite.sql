-- Unbound retail evidence never enters qualified products/prices or coverage.
CREATE TABLE IF NOT EXISTS retail_ui_sessions(
 id TEXT PRIMARY KEY,
 shop_name_raw TEXT NOT NULL,
 device_id TEXT NOT NULL,
 context_evidence_id TEXT NOT NULL REFERENCES evidence(id),
 observed_at TEXT NOT NULL,
 entrypoint TEXT NOT NULL,
 channel_status TEXT NOT NULL CHECK(channel_status='unverified'),
 location_status TEXT NOT NULL CHECK(location_status='unverified'),
 menu_status TEXT NOT NULL CHECK(menu_status='partial_unverified_end')
);
CREATE TABLE IF NOT EXISTS retail_ui_observations(
 id TEXT PRIMARY KEY,
 session_id TEXT NOT NULL REFERENCES retail_ui_sessions(id),
 evidence_id TEXT NOT NULL REFERENCES evidence(id),
 observed_at TEXT NOT NULL,
 product_name_raw TEXT NOT NULL,
 beer_classification TEXT NOT NULL,
 display_price TEXT,
 display_price_raw TEXT,
 price_semantics TEXT NOT NULL,
 quantity_limit INTEGER,
 price_unit TEXT,
 secondary_prices_json TEXT NOT NULL,
 unit_prices_json TEXT NOT NULL,
 sales_raw TEXT,
 variant_trigger_visible INTEGER NOT NULL,
 UNIQUE(session_id,evidence_id,product_name_raw)
);
CREATE TABLE IF NOT EXISTS retail_variant_observations(
 id TEXT PRIMARY KEY,
 session_id TEXT NOT NULL REFERENCES retail_ui_sessions(id),
 evidence_id TEXT NOT NULL REFERENCES evidence(id),
 observed_at TEXT NOT NULL,
 product_name_raw TEXT NOT NULL,
 groups_json TEXT NOT NULL,
 all_options_visible INTEGER NOT NULL,
 display_price TEXT,
 display_price_raw TEXT,
 price_semantics TEXT NOT NULL,
 quantity_limit INTEGER,
 price_unit TEXT,
 secondary_prices_json TEXT NOT NULL,
 stock_raw TEXT,
 selection_status TEXT NOT NULL CHECK(selection_status='not_exposed_in_xml'),
 UNIQUE(session_id,evidence_id)
);
CREATE INDEX IF NOT EXISTS ix_retail_observations_session ON retail_ui_observations(session_id,observed_at);
