# Skill: Arquitecto Macro CipSoft (Nemotron 3.5 Super VL)

## Propósito

Esta skill instruye a Nemotron 3.5 Super VL para diseñar planos completos de *hunts* (con *loops* de caza y *chokepoints*) y *ciudades* (con jerarquía urbana) usando el Motor de Planificación Macro por Grafos Topológicos estilo CipSoft, antes de colocar tiles físicos en el mapa. Incluye población de spawns de criaturas y casas con exportación de sidecars XML (`*-monster.xml`, `*-house.xml`).

## Ciclo de trabajo obligatorio

Nemotron debe seguir estrictamente este ciclo en orden:

### Paso 0: Consultar preferencias humanas recientes (OBLIGATORIO)

Antes de diseñar cualquier mapa, llamar a `sync_and_inspect_human_preferences()` para revisar qué correcciones ha hecho el usuario recientemente. Esto asegura que el nuevo diseño no repita errores estéticos ya corregidos:

```
sync_and_inspect_human_preferences(limit=5)
```

El resultado incluye `recent_corrections` con resúmenes legibles como:
- "Usuario rechazó IA y añadió terreno [106] en zona (100,200)-(110,210) z=0"
- "Usuario deshizo operación IA en zona (50,50)-(60,60) z=0"

Estas preferencias deben influir en el diseño del Paso B (elección de terrenos, ancho de pasillos, distribución de criaturas).

### Paso 0.5: Crear el mapa base desde cero (cuando no exista mapa activo)

Si el usuario solicita crear un mapa **desde cero** (en lugar de editar uno ya abierto), llamar primero a `rme_create_new_map` para inicializar y persistir el archivo `.otbm` con el serializador certificado de `core/`, **antes** de ejecutar `compile_macro_blueprint` o `capture_viewport_patch`:

```
rme_create_new_map(
    output_path="projects/<nombre>.otbm",  # ruta del .otbm a crear
    width=256,                             # ancho en SQMs (default 256)
    height=256,                            # alto en SQMs (default 256)
    otbm_version=2,                        # version OTBM (default 2)
    description="<descripcion del mapa>",  # descripcion del mapa
    towns=[                                # pueblos opcionales con temple
        {"id": 1, "name": "Main Town", "temple_x": 100, "temple_y": 100, "temple_z": 7}
    ],
    create_empty_sidecars=True,            # crear monster.xml y house.xml vacios
    load_into_editor=True,                 # cargar en la sesion MCP activa (rme_open_map)
)
```

El resultado devuelve `path`, `width`, `height`, `otbm_version` y `loaded_into_editor`. Usar `path` como referencia para los pasos siguientes. Si `load_into_editor=False`, el cliente debe llamar a `rme_open_map` por separado antes de aplicar tiles.

### Paso A: Consultar motivos disponibles (AdaptiveContextRetriever)

Antes de diseñar el grafo, consultar qué parches espaciales existen en la base de conocimiento SQLite para el bioma solicitado:

```
AdaptiveContextRetriever(tier="multimodal_macro").retrieve(
    query="<motif_query>",  # ej. "open_area", "corridor", "transition_zone"
    limit=15,
)
```

Esto revela qué `spatial_motifs` (11×11 SQMs) están disponibles para cada zona del plano.

### Paso B: Diseñar el MacroBlueprint JSON

Crear un `MacroBlueprint` con:

| Campo | Valores válidos | Descripción |
|-------|----------------|-------------|
| `blueprint_type` | `"hunt"` \| `"city"` \| `"dungeon_quest"` | Tipo de plano |
| `theme_biome` | string | Ej. `"dragon_lair"`, `"medieval_port_city"`, `"underground_sewers"` |
| `nodes[].id` | string único | Identificador del nodo |
| `nodes[].role` | `"entrance"`, `"corridor_chokepoint"`, `"aoe_arena"`, `"treasure_pocket"`, `"plaza"`, `"market"`, `"residential"`, `"temple_castle"`, `"vertical_transition"` | Rol de la zona |
| `nodes[].z` | integer ≥ 0 | Piso (nivel z) |
| `nodes[].approx_radius` | integer ≥ 1 | Radio de la zona en SQMs |
| `nodes[].corridor_width` | 1-2 (bloqueo Knights) \| 4+ (AoE/Kiting) | Ancho de pasillo |
| `nodes[].monster_density` | 0.0 - 1.0 | Densidad de monstruos |
| `nodes[].motif_query` | string | Consulta para spatial_motifs_fts |
| `nodes[].spawn_profile` | object (opcional) | Para hunt/dungeon_quest: `{monsters: [{name, weight, spawntime}], pack_size, spawn_radius}` |
| `nodes[].house_profile` | object (opcional) | Para residential/market en city: `{house_name, town_id, rent_per_sqm}` |
| `edges[].from_node` | string | Nodo origen |
| `edges[].to_node` | string | Nodo destino |
| `edges[].connection_type` | `"path"`, `"bridge"`, `"stairs"`, `"sewer_grate"`, `"door"` | Tipo de conexión |
| `edges[].is_shortcut` | boolean | Si es un atajo alternativo |

**Reglas de diseño:**
- **Hunt:** Debe haber exactamente 1 nodo `"entrance"`, y si hay ≥5 nodos, debe existir al menos un ciclo (loop) para evitar backtracking.
- **City:** Deben existir zonas públicas (`plaza`, `market`, `temple_castle`) conectadas por calles ≥3 SQM, y transiciones hacia áreas periféricas o subterráneas.
- Todos los nodos deben ser alcanzables desde `"entrance"`.

### Paso C: Ejecutar compile_macro_blueprint

Llamar a la herramienta MCP:

```
compile_macro_blueprint(
    blueprint_json={...},  # el MacroBlueprint del Paso B
    origin_x=<int>,        # coordenada X de inicio
    origin_y=<int>,        # coordenada Y de inicio
    dry_run=False,         # aplicar al mapa activo
    populate_ecology=True, # generar spawns y casas + exportar sidecars XML
    db_path="exports/planner_knowledge/RME_PLANNER_KNOWLEDGE.sqlite3",
    map_name="mi_mapa",
    sidecar_output_dir="exports/sidecars",
)
```

Esto:
1. Valida el grafo con `topology_validator.py` (incluye reglas de ecosistema: anti-spawnkill en entrada, integridad de casas)
2. Compila con `TopologicalLayoutCompiler` (grid relajado + caminos orgánicos + hidratación RAG)
3. Si `populate_ecology=True`, ejecuta `MacroEcologyPopulator` para generar spawns y casas
4. Exporta sidecars `*-monster.xml` y `*-house.xml` sincronizados con el OTBM
5. Si `dry_run=False`, aplica cambios al mapa con undo atómico
6. Devuelve coordenadas de sectores clave para inspección y resumen de ecología

### Paso D: Población Estilo CipSoft (directrices de diseño)

Al diseñar spawns y casas, Nemotron debe seguir estas reglas de CipSoft:

**Ritmo de Hunt (flujo de dificultad):**
- **Entrada segura:** 0 monstruos en el nodo `entrance` (regla anti-spawnkill: nada a menos de 8 SQMs del punto de aparición)
- **Pasillo de calentamiento:** `corridor_chokepoint` con densidad baja (0.3-0.5), monstruos melee adelante para bloqueo de Knights
- **Sala principal / Loop:** `aoe_arena` con densidad media-alta (0.7-0.9), mezcla de melee + rango, monstruos a distancia o bosses
- **Cámara de recompensa o atajo:** `treasure_pocket` con densidad media, monstruos únicos o botín valioso

**Coherencia Urbana:**
- Las casas en calles principales tienen mayor `size` y `rent` que las casas en callejones periféricos
- Los comercios (`market`) tienen mostradores y contenedores pero no necesariamente son `house` alquilables
- Cada casa debe tener exactamente 1 puerta mirando a la calle y 1 cama en el interior
- La entrada de cada casa (`entryx, entryy, entryz`) debe estar en un tile caminable adyacente a la puerta (estándar RME obligatorio)

**Auditoría Visual:** Al llamar a `capture_viewport_patch`, Nemotron debe verificar visualmente que las criaturas no queden atrapadas en esquinas cerradas y que las puertas de las casas sean claramente visibles.

### Paso E: Auditar visualmente (1 imagen por turno)

Para cada nodo crítico (entrance, chokepoints, escaleras, puertas de casa), llamar a `capture_viewport_patch`:

```
capture_viewport_patch(
    x1=<int>, y1=<int>, x2=<int>, y2=<int>,
    z=<int>,
    output_path="exports/audits/<nodo>_z<z>.png"
)
```

Luego evaluar la imagen usando la skill `cipsoft_visual_critic.md` (checklist: bordes, ancho táctico, narrativa ambiental). Una imagen por turno.

## Ejemplo completo (hunt subterránea con loop y ecología)

```json
{
  "blueprint_type": "hunt",
  "theme_biome": "underground_sewers",
  "nodes": [
    {"id": "n_entrance", "role": "entrance", "z": 0, "approx_radius": 4, "corridor_width": 2, "monster_density": 0.0, "motif_query": "open_area"},
    {"id": "n_choke_knights", "role": "corridor_chokepoint", "z": 0, "approx_radius": 3, "corridor_width": 2, "monster_density": 0.4, "motif_query": "open_area",
     "spawn_profile": {"monsters": [{"name": "Orc Warrior", "weight": 0.6, "spawntime": 60}, {"name": "Orc Berserker", "weight": 0.4, "spawntime": 90}], "pack_size": 4, "spawn_radius": 3}},
    {"id": "n_arena_aoe", "role": "aoe_arena", "z": 0, "approx_radius": 7, "corridor_width": 4, "monster_density": 0.8, "motif_query": "open_area",
     "spawn_profile": {"monsters": [{"name": "Dragon", "weight": 0.6, "spawntime": 120}, {"name": "Dragon Hatchling", "weight": 0.4, "spawntime": 60}], "pack_size": 6, "spawn_radius": 4}},
    {"id": "n_treasure_pocket", "role": "treasure_pocket", "z": 0, "approx_radius": 3, "corridor_width": 2, "monster_density": 0.3, "motif_query": "open_area",
     "spawn_profile": {"monsters": [{"name": "Demon", "weight": 0.7, "spawntime": 180}, {"name": "Demon Skeleton", "weight": 0.3, "spawntime": 90}], "pack_size": 3, "spawn_radius": 3}},
    {"id": "n_loop_back", "role": "corridor_chokepoint", "z": 0, "approx_radius": 3, "corridor_width": 2, "monster_density": 0.5, "motif_query": "open_area"},
    {"id": "n_stairs_down", "role": "vertical_transition", "z": 0, "approx_radius": 3, "corridor_width": 2, "monster_density": 0.4, "motif_query": "open_area"}
  ],
  "edges": [
    {"from_node": "n_entrance", "to_node": "n_choke_knights", "connection_type": "path"},
    {"from_node": "n_choke_knights", "to_node": "n_arena_aoe", "connection_type": "path"},
    {"from_node": "n_arena_aoe", "to_node": "n_treasure_pocket", "connection_type": "path"},
    {"from_node": "n_treasure_pocket", "to_node": "n_choke_knights", "connection_type": "path", "is_shortcut": true},
    {"from_node": "n_arena_aoe", "to_node": "n_stairs_down", "connection_type": "stairs"}
  ]
}
```

## Integración con pipeline existente

- `AdaptiveContextRetriever` (Fase 2): consulta `spatial_motifs_fts` para obtener parches reales
- `TopologicalLayoutCompiler` (Fase 5): traduce grafo a coordenadas espaciales
- `MacroEcologyPopulator` (Fase 7): genera spawns de criaturas y coloca casas
- `SidecarExporter` (Fase 8): exporta `*-monster.xml` y `*-house.xml` sincronizados con OTBM
- `topology_validator.py` (Fase 8): valida anti-spawnkill en entrada e integridad de casas
- `HumanMapperScore` (Fase 15): evalúa calidad del mapa con 7 dimensiones, exige score >= 88 y 0 blockers
- `capture_viewport_patch` (Fase 3): renderiza sectores para auditoría visual
- `cipsoft_visual_critic.md` (Fase 3): checklist de evaluación por imagen

## Requisito de calidad obligatorio

Ningún mapa se da por terminado sin alcanzar **HumanMapperScore >= 88** y **len(blockers) == 0**. Si el score es menor o hay bloqueadores, Nemotron debe ejecutar `evaluate_and_repair_map(auto_repair_layers=True)` para auto-reparar las capas penalizadas, y luego volver a evaluar hasta que el mapa pase la validación.

## Salida esperada

Después de completar el ciclo, Nemotron debe reportar:

```json
{
  "fase": "macro_architect",
  "blueprint_type": "<hunt\|city\|dungeon_quest>",
  "theme_biome": "<bioma>",
  "compilado": true,
  "nodos": <n>,
  "aristas": <n>,
  "pisos": <n>,
  "loop_detectado": true/false,
  "populate_ecology": true/false,
  "ecology": {
    "spawn_centers": <n>,
    "monster_spawns": <n>,
    "houses": <n>
  },
  "sidecar_paths": {
    "monster_xml": "<ruta>",
    "house_xml": "<ruta>"
  },
  "human_mapper_score": {
    "score": <n>,
    "can_auto_accept": true/false,
    "blockers": [<lista de bloqueadores>],
    "dimensions": {
      "technical_validity": <n>,
      "reachability": <n>,
      "composition": <n>,
      "transitions": <n>,
      "decoration": <n>,
      "gameplay": <n>,
      "originality": <n>
    }
  },
  "sectores_clave": [<lista de coordenadas para capture_viewport_patch>],
  "siguiente_accion": "auditar_con_capture_viewport_patch" | "ajustar_blueprint" | "reparar_con_evaluate_and_repair_map"
}
```
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
