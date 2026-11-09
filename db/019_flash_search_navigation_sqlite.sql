CREATE TABLE IF NOT EXISTS flash_search_navigation_proofs(
 context_id TEXT NOT NULL REFERENCES flash_city_contexts(id),
 query TEXT NOT NULL,
 origin_evidence_id TEXT NOT NULL REFERENCES evidence(id),
 search_evidence_id TEXT NOT NULL REFERENCES evidence(id),
 displayed_location TEXT NOT NULL,
 observed_at TEXT NOT NULL,
 PRIMARY KEY(context_id,query,search_evidence_id)
);
