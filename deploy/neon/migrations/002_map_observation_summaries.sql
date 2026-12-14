-- Aggregate-only map observation exchange; exact map data stays local.
CREATE TABLE IF NOT EXISTS map_observation_summaries (
    source_sha256 TEXT PRIMARY KEY,
    source_label TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    client_version TEXT,
    parser_version INTEGER NOT NULL,
    floors JSONB NOT NULL,
    material_frequency JSONB NOT NULL,
    gameplay_entity_counts JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS map_observation_summaries_label_idx
    ON map_observation_summaries (lower(source_label));
