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
