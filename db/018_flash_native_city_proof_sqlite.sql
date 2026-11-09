-- Additional city proof when the main home displays only the public POI name.
-- Food confirmation establishes city/county; Flash delivery stays unverified.
CREATE TABLE IF NOT EXISTS flash_native_city_proofs(
 context_id TEXT PRIMARY KEY REFERENCES flash_city_contexts(id),
 confirmation_id TEXT NOT NULL REFERENCES location_channel_confirmations(id),
 basis TEXT NOT NULL CHECK(basis='native_food_city_main_flash_same_public_point')
);
