CREATE TABLE IF NOT EXISTS location_channel_confirmations(
 id TEXT PRIMARY KEY,
 location_id TEXT NOT NULL REFERENCES locations(id),
 channel TEXT NOT NULL CHECK(channel IN ('flash','food')),
 evidence_id TEXT NOT NULL REFERENCES evidence(id),
 poi_evidence_id TEXT NOT NULL REFERENCES evidence(id),
 observed_at TEXT NOT NULL,
 UNIQUE(location_id,channel,evidence_id)
);
CREATE TABLE IF NOT EXISTS shop_ui_observations(
 id TEXT PRIMARY KEY,
 shop_id TEXT NOT NULL REFERENCES shops(id),
 location_id TEXT NOT NULL REFERENCES locations(id),
 evidence_id TEXT NOT NULL REFERENCES evidence(id),
 observed_at TEXT NOT NULL,
 name_raw TEXT NOT NULL,
 sales_raw TEXT,
 delivery_raw TEXT,
 name_status TEXT NOT NULL,
 entrypoint TEXT NOT NULL,
 UNIQUE(shop_id,location_id,evidence_id)
);

