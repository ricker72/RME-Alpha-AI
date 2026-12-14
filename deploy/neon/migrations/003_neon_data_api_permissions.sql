-- Enables anonymous Neon Auth uploads of bounded aggregate map knowledge.
-- No coordinates, tile stacks, source paths, or API credentials are stored.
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

DO $migration$
BEGIN
    ALTER TABLE map_observation_summaries ADD CONSTRAINT map_observation_sha_check
        CHECK (source_sha256 ~ '^[0-9a-f]{64}$');
EXCEPTION WHEN duplicate_object THEN NULL;
END $migration$;
DO $migration$
BEGIN
    ALTER TABLE map_observation_summaries ADD CONSTRAINT map_observation_label_check
        CHECK (length(source_label) BETWEEN 1 AND 160);
EXCEPTION WHEN duplicate_object THEN NULL;
END $migration$;
DO $migration$
BEGIN
    ALTER TABLE map_observation_summaries ADD CONSTRAINT map_observation_kind_check
        CHECK (source_kind IN ('otbm','recording') AND parser_version > 0);
EXCEPTION WHEN duplicate_object THEN NULL;
END $migration$;
DO $migration$
BEGIN
    ALTER TABLE map_observation_summaries ADD CONSTRAINT map_observation_payload_size_check
        CHECK (octet_length(floors::text) <= 32768
           AND octet_length(material_frequency::text) <= 65536
           AND octet_length(gameplay_entity_counts::text) <= 4096);
EXCEPTION WHEN duplicate_object THEN NULL;
END $migration$;
DO $migration$
BEGIN
    ALTER TABLE map_observation_summaries ADD CONSTRAINT map_observation_array_bounds_check
        CHECK (CASE WHEN jsonb_typeof(floors)='array' THEN jsonb_array_length(floors)<=16 ELSE false END
           AND CASE WHEN jsonb_typeof(material_frequency)='array' THEN jsonb_array_length(material_frequency)<=256 ELSE false END
           AND jsonb_typeof(gameplay_entity_counts)='object');
EXCEPTION WHEN duplicate_object THEN NULL;
END $migration$;
DO $migration$
BEGIN
    ALTER TABLE map_observation_summaries ADD CONSTRAINT map_observation_client_version_check
        CHECK (client_version IS NULL OR length(client_version)<=64);
EXCEPTION WHEN duplicate_object THEN NULL;
END $migration$;

ALTER TABLE map_observation_summaries ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS map_observation_aggregate_read ON map_observation_summaries;
DROP POLICY IF EXISTS map_observation_aggregate_insert ON map_observation_summaries;
CREATE POLICY map_observation_aggregate_read ON map_observation_summaries
    FOR SELECT TO anonymous USING (true);
CREATE POLICY map_observation_aggregate_insert ON map_observation_summaries
    FOR INSERT TO anonymous WITH CHECK (true);
GRANT USAGE ON SCHEMA public TO anonymous;
GRANT SELECT, INSERT ON map_observation_summaries TO anonymous;
CREATE INDEX IF NOT EXISTS map_observation_summaries_label_idx
    ON map_observation_summaries (lower(source_label));
