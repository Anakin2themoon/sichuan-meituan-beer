CREATE TABLE IF NOT EXISTS province_collection_batches(
 id TEXT PRIMARY KEY, city_code TEXT, channel TEXT NOT NULL,
 status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS province_collection_steps(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 batch_id TEXT NOT NULL REFERENCES province_collection_batches(id),
 target_id TEXT NOT NULL REFERENCES sampling_targets(id),
 stage TEXT NOT NULL, status TEXT NOT NULL, result_json TEXT NOT NULL,
 observed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS menu_collection_backlog(
 id TEXT PRIMARY KEY, shop_id TEXT NOT NULL REFERENCES shops(id),
 location_id TEXT NOT NULL REFERENCES locations(id), channel TEXT NOT NULL,
 confirmation_id TEXT NOT NULL REFERENCES location_channel_confirmations(id),
 status TEXT NOT NULL, reason TEXT, updated_at TEXT NOT NULL,
 UNIQUE(shop_id,location_id,channel)
);
