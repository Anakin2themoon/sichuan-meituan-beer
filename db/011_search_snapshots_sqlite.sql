CREATE TABLE IF NOT EXISTS search_snapshots(
 id TEXT PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE, origin TEXT NOT NULL,
 appid TEXT, api TEXT, keyword TEXT NOT NULL, province TEXT NOT NULL, city TEXT NOT NULL,
 latitude TEXT, longitude TEXT, fetched_at TEXT NOT NULL, module_count INTEGER NOT NULL,
 product_count INTEGER NOT NULL, payload_json TEXT NOT NULL, imported_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS search_snapshot_products(
 id TEXT PRIMARY KEY, snapshot_id TEXT NOT NULL REFERENCES search_snapshots(id), row_number INTEGER NOT NULL,
 name TEXT NOT NULL, store_name TEXT NOT NULL, source_spu_id TEXT, source_sku_id TEXT,
 price_raw TEXT, original_price_raw TEXT, sales_raw TEXT, delivery_raw TEXT, image_url TEXT,
 beer_classification TEXT NOT NULL, merchant_classification TEXT NOT NULL, specialist_candidate INTEGER NOT NULL,
 price_semantics TEXT NOT NULL DEFAULT 'source_unspecified', UNIQUE(snapshot_id,row_number)
);
CREATE INDEX IF NOT EXISTS ix_search_snapshot_city ON search_snapshots(origin,city,fetched_at);
