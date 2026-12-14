# Map observation recordings

RME can scan OTBM maps and replay normalized observation captures. Exact tile
coordinates, item order, attributes, and entity positions stay in the local
`exports/map_observations/MAP_OBSERVATIONS.sqlite3` database. These records are
not copied into generated maps.

## Version 1 JSONL

The first line is a header. Later lines are tile or gameplay-entity observations.

```json
{"type":"header","format":"rme-map-observation-recording-v1","client_version":"14.x","floors":[7,9],"coverage_bounds":{"7":{"min_x":100,"min_y":200,"max_x":123,"max_y":223}}}
{"type":"tile","coord":[100,200,7],"state":"observed","ground_id":22648,"items":[{"id":22296,"subtype":3},{"id":9821}],"minimap_color":95,"confidence":0.98,"observed_at":"2026-12-13T12:00:00Z"}
{"type":"tile","coord":[101,200,7],"state":"known_empty","items":[],"confidence":1.0}
{"type":"entity","entity_type":"npc","coord":[104,203,7],"data":{"name":"Example NPC"},"confidence":0.9,"provenance":"verified-map-annotation"}
```

Supported entity types: `spawn`, `npc`, `shop`, `house`, and `town`. `provenance`
and confidence are retained per observation. Shop data is accepted only when
present in the source; it is never inferred from item IDs.

Bounds describe the recorder's expected coverage. Omitted coordinates remain
unknown; OTBM bounds describe only its serialized extent. Official minimap byte
colors are rendered per floor. Stacks retain source order and item attributes;
normalization annotates special fluid rendering without replacing official IDs.

## Commands and integrations

- `python scripts/scan_map_observations.py <map.otbm>` imports a source.
- Add `--reprocess` to replay it after parser improvements without recapturing.
- Extras → Map Observation Inspector shows floor coverage and supports replay.
- MCP: `rme_observe_map_source`, `rme_get_observation_coverage`, and
  `rme_reprocess_observation_source` provide read-only ingestion/reporting.
- Opening an OTBM starts reference and observation learning in a background thread.

## Shared Neon knowledge

Neon shares aggregate floor coverage, material frequencies, client/parser version,
and entity counts only. Coordinates, ordered stacks, local paths, and raw captures
remain local. Run `deploy/neon/migrations/003_neon_data_api_permissions.sql` in
Neon SQL Editor and refresh the Data API schema cache. RME obtains short-lived
anonymous JWTs from Neon Auth and syncs aggregates whenever a map opens or is
saved after edits. Set `RME_NEON_SHARE_MAP_OBSERVATIONS=0` to opt out. Planner
and configured models receive bounded aggregate material/floor evidence from
local observations and Neon search results; map topology is always generated anew.
