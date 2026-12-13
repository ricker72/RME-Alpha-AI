# RME-DSL-1.0 — Especificación del Lenguaje de Dominio Específico

**Versión:** 1.0
**Estado:** Borrador de especificación
**Última actualización:** 2026-12-04

---

## 1. VISIÓN GENERAL

RME-DSL-1.0 es un lenguaje declarativo basado en JSON que describe la composición de un chunk de mapa para OpenTibia, expresado exclusivamente en términos de **brushes**, **tilesets** y **materiales certificados** del pack activo. Sirve de contrato entre el modelo de IA (usuario → DSL) y el ejecutor (DSL → operaciones MCP / Subcore Lua).

El DSL refleja la estructura de chunks y biomas del almacén de conocimiento (`RME_PLANNER_KNOWLEDGE.sqlite3`, schema v6), donde:
- `reference_maps` → `meta` (bioma, dimensiones, archetype)
- `reference_floor_profiles` → capas de suelo, paredes, naturaleza, bordes
- `brushes` (tabla `rme_brushes`) → catálogo de brushes disponibles (`name`, `type`)
- `tilesets` (tabla `rme_tilesets`) → catálogo de tilesets disponibles

---

## 2. ESTRUCTURA DEL DOCUMENTO DSL

Un documento RME-DSL-1.0 válido es un objeto JSON con los siguientes campos de nivel superior:

| Campo | Tipo | Obligatorio | Descripción |
|-------|------|-------------|-------------|
| `dsl` | string | Sí | Identificador del dialecto. Valor fijo: `"RME-DSL-1.0"` |
| `meta` | objeto | Sí | Metadatos del chunk/bioma |
| `layers` | objeto | Sí | Capas de composición del mapa |

---

## 3. CAMPO `meta`

Contiene metadatos del chunk. Extraído de `reference_maps` y `reference_floor_profiles`.

```json
{
  "biome": "swamp_dark",
  "style_profile": "classic_tibia",
  "chunk_size": [16, 16],
  "floor": 7,
  "town": "Swamp",
  "archetype": "pantano"
}
```

| Campo | Tipo | Obligatorio | Descripción |
|-------|------|-------------|-------------|
| `biome` | string | Sí | Nombre del bioma (ej. `swamp_dark`, `venore_swamp`, `grass`) |
| `style_profile` | string | Sí | Perfil de estilo visual (ej. `classic_tibia`) |
| `chunk_size` | [int, int] | Sí | Dimensiones del chunk en tiles `[ancho, alto]` |
| `floor` | int | No | Nivel de piso (z) del chunk |
| `town` | string | No | Nombre de la ciudad/referencia asociada |
| `archetype` | string | No | Arquetipo de generación (ej. `pantano`) |

---

## 4. CAMPO `layers`

Contiene las capas de composición del mapa. Cada capa es un array de elementos o un objeto con configuración específica.

### 4.1 `layers.ground` — Suelo primario y secundario

Define el suelo principal y los suelos secundarios con cobertura parcial.

```json
{
  "ground": {
    "primary_brush": "muddy_floor",
    "secondary_brushes": [
      { "brush": "swamp_water", "coverage": 0.25 }
    ]
  }
}
```

| Campo | Tipo | Obligatorio | Descripción |
|-------|------|-------------|-------------|
| `primary_brush` | string | Sí | Brush principal del suelo. Debe existir en `brushes` con `type = "Ground"` |
| `secondary_brushes` | array[objeto] | No | Brushes secundarios con porcentaje de cobertura |

**Elemento de `secondary_brushes`:**

| Campo | Tipo | Obligatorio | Descripción |
|-------|------|-------------|-------------|
| `brush` | string | Sí | Nombre del brush secundario |
| `coverage` | float (0.0–1.0) | Sí | Fracción del área cubierta por este brush |

### 4.2 `layers.borders_and_paths` — Bordes y caminos

Array de elementos de borde o camino.

```json
{
  "borders_and_paths": [
    { "brush": "dirt_trail", "pattern": "diagonal_crossing" }
  ]
}
```

| Campo | Tipo | Obligatorio | Descripción |
|-------|------|-------------|-------------|
| `brush` | string | Sí | Brush de borde/camino |
| `pattern` | string | No | Patrón de colocación (ej. `diagonal_crossing`, `perimeter`, `random`) |

### 4.3 `layers.structures` — Estructuras (casas, muros, pisos)

Array de estructuras. Cada estructura tiene un `type` y campos específicos según el tipo.

```json
{
  "structures": [
    {
      "type": "house",
      "house": { "name": "Swamp Hut", "rent": 1200 },
      "wall_brush": "bamboo_wall",
      "floor_brush": "wooden_floor"
    }
  ]
}
```

| Campo | Tipo | Obligatorio | Descripción |
|-------|------|-------------|-------------|
| `type` | string | Sí | Tipo de estructura (`house`, `wall`, `door`, `stair`, `teleport`) |
| `house` | objeto | Sí (si type=`house`) | Datos de la casa |
| `wall_brush` | string | No | Brush de pared. Debe ser `type = "Wall"` |
| `floor_brush` | string | No | Brush de piso. Debe ser `type = "Ground"` |

**Objeto `house`:**

| Campo | Tipo | Obligatorio | Descripción |
|-------|------|-------------|-------------|
| `name` | string | Sí | Nombre de la casa |
| `rent` | int | No | Alquiler de la casa |

### 4.4 `layers.nature_and_doodads` — Naturaleza y elementos decorativos

Array de elementos naturales y doodads con densidad.

```json
{
  "nature_and_doodads": [
    { "brush": "dead_trees", "density": 0.12 },
    { "brush": "swamp_plants", "density": 0.20 }
  ]
}
```

| Campo | Tipo | Obligatorio | Descripción |
|-------|------|-------------|-------------|
| `brush` | string | Sí | Brush de naturaleza/doodad. Debe ser `type = "Doodad"` o `type = "Ground"` |
| `density` | float (0.0–1.0) | No | Densidad de colocación (fracción de tiles ocupados) |

### 4.5 `layers.raw_accents` — Accentos raw (ítems sin brush asignado)

Array de ítems RAW agrupados por tileset o nombre de ítem. Se usan cuando un ítem no tiene brush asignado en el catálogo.

```json
{
  "raw_accents": [
    {
      "tileset": "statues_and_ruins",
      "item_name": "mossy_pillar",
      "count": 2
    }
  ]
}
```

| Campo | Tipo | Obligatorio | Descripción |
|-------|------|-------------|-------------|
| `tileset` | string | Sí | Tileset al que pertenece el ítem. Debe existir en `tilesets` |
| `item_name` | string | Sí | Nombre del ítem raw |
| `count` | int | Sí | Cantidad de instancias a colocar |

### 4.6 `layers.spawns` — Spawns de criaturas

Configuración de spawns para el chunk.

```json
{
  "spawns": {
    "profile": "balanced",
    "level_range": [1, 10],
    "creatures": ["Swamp Troll", "Bog Raider"]
  }
}
```

| Campo | Tipo | Obligatorio | Descripción |
|-------|------|-------------|-------------|
| `profile` | string | Sí | Perfil de dificultad (`easy`, `balanced`, `hard`, `raid`) |
| `level_range` | [int, int] | Sí | Rango de niveles `[min, max]` |
| `creatures` | array[string] | Sí | Lista de nombres de criaturas |

---

## 5. EJEMPLO COMPLETO

```json
{
  "dsl": "RME-DSL-1.0",
  "meta": {
    "biome": "swamp_dark",
    "style_profile": "classic_tibia",
    "chunk_size": [16, 16],
    "floor": 7,
    "town": "Swamp",
    "archetype": "pantano"
  },
  "layers": {
    "ground": {
      "primary_brush": "muddy_floor",
      "secondary_brushes": [
        { "brush": "swamp_water", "coverage": 0.25 }
      ]
    },
    "borders_and_paths": [
      { "brush": "dirt_trail", "pattern": "diagonal_crossing" }
    ],
    "structures": [
      {
        "type": "house",
        "house": { "name": "Swamp Hut", "rent": 1200 },
        "wall_brush": "bamboo_wall",
        "floor_brush": "wooden_floor"
      }
    ],
    "nature_and_doodads": [
      { "brush": "dead_trees", "density": 0.12 },
      { "brush": "swamp_plants", "density": 0.20 }
    ],
    "raw_accents": [
      {
        "tileset": "statues_and_ruins",
        "item_name": "mossy_pillar",
        "count": 2
      }
    ],
    "spawns": {
      "profile": "balanced",
      "level_range": [1, 10],
      "creatures": ["Swamp Troll", "Bog Raider"]
    }
  }
}
```

---

## 6. REGLAS DE VALIDACIÓN

El validador DSL (`dsl_validator.py`) debe verificar:

1. `dsl` debe ser exactamente `"RME-DSL-1.0"`
2. `meta.biome` debe ser un bioma conocido del almacén de conocimiento
3. Cada `brush` referenciado en cualquier capa debe existir en la tabla `brushes` del pack activo
4. El `type` del brush debe ser compatible con la capa donde se usa:
   - `ground.primary_brush` → `type = "Ground"`
   - `ground.secondary_brushes[].brush` → `type = "Ground"`
   - `borders_and_paths[].brush` → `type = "Ground"` o `type = "Border"`
   - `structures[].wall_brush` → `type = "Wall"`
   - `structures[].floor_brush` → `type = "Ground"`
   - `nature_and_doodads[].brush` → `type = "Doodad"` o `type = "Ground"`
5. Cada `tileset` en `raw_accents` debe existir en la tabla `tilesets`
6. `coverage` y `density` deben estar en el rango [0.0, 1.0]
7. `spawns.profile` debe ser uno de: `easy`, `balanced`, `hard`, `raid`
8. `spawns.level_range[0]` <= `spawns.level_range[1]`

---

## 7. RELACIÓN CON EL ALMACÉN DE CONOCIMIENTO

| Concepto DSL | Tabla SQLite | Columna clave |
|-------------|-------------|---------------|
| bioma | `reference_maps` → `profile_json.biome_family_mixes` | `family_a.name`, `family_b.name` |
| brush | `rme_brushes` | `name`, `type` |
| tileset | `rme_tilesets` | `name` |
| suelo por floor | `reference_floor_profiles` → `profile_json.ground_materials` | `brushes[].name` |
| ítems por floor | `reference_floor_profiles` → `profile_json.material_usage` | `item_id` |

---

## 8. NOTAS DE IMPLEMENTACIÓN

- Todos los nombres de brush, tileset e ítem deben ser verificados contra el pack activo antes de aceptar un documento DSL.
- Los nombres enviados por el modelo de IA nunca se usan como IDs crudos; siempre se resuelven a través del catálogo de materiales.
- El campo `dsl` es inmutable: siempre `"RME-DSL-1.0"`.
