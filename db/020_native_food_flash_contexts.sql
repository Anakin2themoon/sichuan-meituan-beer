CREATE TABLE flash_city_contexts_v2(
 id TEXT PRIMARY KEY, city_code TEXT NOT NULL REFERENCES areas(code), location_label TEXT NOT NULL,
 device_id TEXT NOT NULL, main_evidence_id TEXT REFERENCES evidence(id),
 flash_evidence_id TEXT NOT NULL REFERENCES evidence(id), observed_at TEXT NOT NULL,
 region_basis TEXT NOT NULL,
 delivery_verified INTEGER NOT NULL DEFAULT 0 CHECK(delivery_verified=0),
 CHECK((region_basis='visible_city_address_chain' AND main_evidence_id IS NOT NULL)
    OR (region_basis='native_food_flash_address_chain' AND main_evidence_id IS NULL))
);
INSERT INTO flash_city_contexts_v2 SELECT * FROM flash_city_contexts;
DROP TABLE flash_city_contexts;
ALTER TABLE flash_city_contexts_v2 RENAME TO flash_city_contexts;
CREATE TABLE flash_food_city_proofs(
 context_id TEXT PRIMARY KEY REFERENCES flash_city_contexts(id),
 confirmation_id TEXT NOT NULL REFERENCES location_channel_confirmations(id)
);
