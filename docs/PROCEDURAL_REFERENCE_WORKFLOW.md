# Procedural Reference Workflow

The procedural designer follows this order for every generated map:

1. Inspect the reference OTBM/map and extract floor profiles, structures, routes, and adjacency.
2. Read the active `appearances-*.dat` and official catalog; resolve names, item IDs, roles, flags, and sprites.
3. Resolve the satellite/template associated with every selected official asset.
4. Inspect available `map-*.dat`, `staticmapdata-*.dat`, and `staticdata-*.dat` as client evidence.
5. Plan semantic geometry before tile IDs: terrain, elevation, borders, routes, houses, temples, cities, and shops.
6. Generate floor layers only within `z=0..15`; preserve stairs, ramps, ladders, and vertical connectivity.
7. Apply ground first, then borders, walls, complements, nature, structures, and gameplay metadata.
8. Validate official asset resolution, borders, walkability, connectivity, house structure, and spawn safety.
9. Materialize only through the certified Core and refresh only visible viewport chunks.

AI Studio sends this governance contract to every configured provider and to the
local planner. The model may assist analysis, but the procedural contract owns
ordering, evidence, IDs, satellites, floors, and final placement.

Rules:

- Never invent names, IDs, satellites, templates, borders, or sprite references.
- Reference maps teach proportions and composition, never copied absolute geometry.
- Unresolved assets block the layer instead of falling back to guessed materials.
- MCP and AI Studio use the same reference-first procedural contract.
- Certified Core rejects water, mountain-interior, border, and invalid-house collisions.
