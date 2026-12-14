CREATE TABLE IF NOT EXISTS reference_maps (
    sha256 TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    source_label TEXT NOT NULL,
    profile JSONB NOT NULL,
    material_roles JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS reference_maps_name_idx ON reference_maps (lower(name));
CREATE INDEX IF NOT EXISTS reference_maps_profile_idx ON reference_maps USING GIN (profile);

CREATE TABLE IF NOT EXISTS reference_material_usage (
    map_sha256 TEXT NOT NULL REFERENCES reference_maps(sha256) ON DELETE CASCADE,
    role TEXT NOT NULL,
    item_id INTEGER NOT NULL,
    usage_count INTEGER NOT NULL,
    per_tile DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (map_sha256, role, item_id)
);

CREATE TABLE IF NOT EXISTS reference_transitions (
    map_sha256 TEXT NOT NULL REFERENCES reference_maps(sha256) ON DELETE CASCADE,
    ground_a INTEGER NOT NULL,
    ground_b INTEGER NOT NULL,
    edge_count INTEGER NOT NULL,
    PRIMARY KEY (map_sha256, ground_a, ground_b)
);

CREATE TABLE IF NOT EXISTS reference_floor_profiles (
    map_sha256 TEXT NOT NULL REFERENCES reference_maps(sha256) ON DELETE CASCADE,
    floor INTEGER NOT NULL,
    bounds JSONB NOT NULL,
    minimap JSONB NOT NULL,
    role_counts JSONB NOT NULL,
    connectors JSONB NOT NULL,
    PRIMARY KEY (map_sha256, floor)
);

CREATE TABLE IF NOT EXISTS reference_visual_packages (
    map_sha256 TEXT PRIMARY KEY REFERENCES reference_maps(sha256) ON DELETE CASCADE,
    manifest JSONB NOT NULL,
    package_sha256 TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reference_contributions (
    id BIGSERIAL PRIMARY KEY,
    map_sha256 TEXT NOT NULL REFERENCES reference_maps(sha256) ON DELETE CASCADE,
    contributor_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS reference_contributions_status_idx
    ON reference_contributions(status, created_at DESC);

CREATE TABLE IF NOT EXISTS reference_learning_events (
    id BIGSERIAL PRIMARY KEY,
    map_sha256 TEXT NOT NULL REFERENCES reference_maps(sha256) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS reference_learning_events_map_idx
    ON reference_learning_events(map_sha256, created_at DESC);

-- Aggregate-only community observations. Never store coordinates or tile stacks.
CREATE TABLE IF NOT EXISTS map_observation_summaries (
    source_sha256 TEXT PRIMARY KEY,
    source_label TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    client_version TEXT,
    parser_version INTEGER NOT NULL,
    floors JSONB NOT NULL,
    material_frequency JSONB NOT NULL,
    gameplay_entity_counts JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT map_observation_sha_check CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    CONSTRAINT map_observation_label_check CHECK (length(source_label) BETWEEN 1 AND 160),
    CONSTRAINT map_observation_kind_check CHECK (source_kind IN ('otbm','recording') AND parser_version > 0),
    CONSTRAINT map_observation_payload_size_check CHECK (octet_length(floors::text)<=32768 AND octet_length(material_frequency::text)<=65536 AND octet_length(gameplay_entity_counts::text)<=4096),
    CONSTRAINT map_observation_array_bounds_check CHECK (CASE WHEN jsonb_typeof(floors)='array' THEN jsonb_array_length(floors)<=16 ELSE false END AND CASE WHEN jsonb_typeof(material_frequency)='array' THEN jsonb_array_length(material_frequency)<=256 ELSE false END AND jsonb_typeof(gameplay_entity_counts)='object'),
    CONSTRAINT map_observation_client_version_check CHECK (client_version IS NULL OR length(client_version)<=64)
);
CREATE INDEX IF NOT EXISTS map_observation_summaries_label_idx
    ON map_observation_summaries (lower(source_label));

ALTER TABLE map_observation_summaries ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS map_observation_aggregate_read ON map_observation_summaries;
DROP POLICY IF EXISTS map_observation_aggregate_insert ON map_observation_summaries;
CREATE POLICY map_observation_aggregate_read ON map_observation_summaries
    FOR SELECT TO anonymous USING (true);
CREATE POLICY map_observation_aggregate_insert ON map_observation_summaries
    FOR INSERT TO anonymous WITH CHECK (true);
GRANT USAGE ON SCHEMA public TO anonymous;
GRANT SELECT, INSERT ON map_observation_summaries TO anonymous;
