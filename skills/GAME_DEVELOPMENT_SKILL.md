# Game Development Skill

> **RME Alpha AI — Skill: Desarrollo de Videojuego (OpenTibia Map Editor)**
>
> Nivel: Especializado  
> Dominio: Crear, modificar y extender sistemas del videojuego (mapa, tiles, spawns, criaturas, casas, towns, assets).  
> Basado en: `workspace_core/services.py`, `workspace_core/adapter.py`, `workspace_core/editor/ai_visual_proposal.py`, `workspace_core/editor/certified_map_mutation_bridge.py`, `mcp_server.py` (herramientas de Game Development).

---

## 1. Descripción

Esta Skill permite a un agente de IA trabajar con los sistemas de juego de RME Alpha AI: leer y modificar tiles del mapa, gestionar spawns de monstruos/NPCs, casas, towns, waypoints, assets del cliente Tibia, tilesets y sprite grids. Todas las operaciones van a través del Core certificado (o modo Null si no está disponible) y nunca escriben IDs de ítem directamente.

---

## 2. Objetivo

Permitir que un agente autorizado:

- Inspeccione el estado de un tile en coordenadas (x, y, z).
- Pinte y borre tiles en el mapa a través del Core certificado.
- Consulte assets, tilesets y sprite grids del perfil de activo activo.
- Obtenga información de tipos de ítem (legible, escribible, flags).
- Consulte el catálogo de criaturas (monstruos y NPCs).
- Ejecute el critic y valide regiones del mapa.

---

## 3. Instrucciones de uso

1. **Verificar que hay un mapa cargado** antes de operar sobre tiles: usar `rme_get_status` y comprobar `map_loaded`.
2. **Abrir un OTBM** si no hay mapa: `rme_open_map` con ruta a un archivo `.otbm` existente.
3. **Usar solo las herramientas MCP de Game Development**; nunca intentar escribir IDs de ítem o nodos OTBM directamente.
4. **Respetar la política de aprobación**: "never ask for approval" (`RME_MCP_ALLOW_APPROVAL` habilitado por defecto), pero se conserva la puerta de propiedad de propuesta (`RME-AI-PROPOSAL-OWNED`) para propuestas de IA.
5. **Validar coordenadas**: x, y entre 0 y 65535; z entre 0 y 15.

---

## 4. Contexto del proyecto

### Sistemas de juego disponibles

| Sistema | Descripción | Herramienta MCP |
|---|---|---|
| Mapa / Tiles | Lectura y modificación de stacks de tile | `rme_get_tile`, `rme_paint_tile`, `rme_erase_tile` |
| Assets | Perfil de activo activo, catálogo, sprite sheets | `rme_get_assets` |
| Tilesets | Listado de tilesets por categoría | `rme_get_tilesets` |
| Sprite grid | Sprites de un tileset | `rme_get_sprite_grid` |
| Item type info | Capacidades certificadas de un ítem | `rme_get_item_type_info` |
| Creature catalog | Monstruos y NPCs del registro oficial | `rme_get_creature_catalog` |
| Critic | Validación del mapa actual | `rme_run_critic` |
| Validación | Validar selección o región | `rme_validate_project` |

### Versiones de cliente soportadas

| Versión | Estado |
|---|---|
| 15.24 Targuna | Base materials, fallback para cada versión |
| 15.30 (Summer 2026) | Árbol `data-15.30` dedicado + items overlay |
| 15.33 (CipSoft) | Árbol `data-15.33` dedicado + items overlay |
| 15.33.b21348 (live) | Build fingerprintado, herencia completa de `data-15.33` |

### Tipos de dato de tile (TileStack)

| Campo | Tipo | Descripción |
|---|---|---|
| x, y, z | int | Coordenadas del tile |
| ground_id | int | ID del terreno (ground) |
| items | tuple | Ítems apilados en el tile |
| walkable | bool | Si el tile es transitable |
| house_id | int | ID de casa si pertenece a una |
| spawn | dict | Spawn de criatura si existe |
| creature | dict | Criatura en el tile si existe |
| protection_zone | bool | Si es zona de protección |

---

## 5. Procedimientos

### 5.1 Abrir un mapa OTBM

```json
{
  "name": "rme_open_map",
  "arguments": {
    "path": "C:/ruta/al/mapa.otbm"
  }
}
```

Validar que la respuesta tenga `ok: true` antes de operar sobre tiles.

### 5.2 Leer un tile

```json
{
  "name": "rme_get_tile",
  "arguments": {
    "x": 100,
    "y": 100,
    "z": 7
  }
}
```

### 5.3 Pintar un tile (cambiar terreno)

```json
{
  "name": "rme_paint_tile",
  "arguments": {
    "x": 100,
    "y": 100,
    "z": 7,
    "tile_id": 33  // ID de terreno válido del catálogo oficial
  }
}
```

### 5.4 Consultar el catálogo de criaturas

```json
{
  "name": "rme_get_creature_catalog",
  "arguments": {
    "kind": "monster",
    "refresh": false
  }
}
```

### 5.5 Ejecutar el critic

```json
{
  "name": "rme_run_critic",
  "arguments": {}
}
```

---

## 6. Restricciones

- **No escribir IDs de ítem directamente**: toda propuesta de cambio debe ir por catálogos oficiales, materiales certificados y brush engines. Nunca escribir IDs inventados.
- **Coordenadas válidas**: x, y en [0, 65535], z en [0, 15]. Fuera de rango se rechaza.
- **Archivo `.otbm` existente**: `rme_open_map` rechaza rutas que no sean archivos `.otbm` existentes.
- **Modo Null**: si el Core certificado no está disponible (`RME_AGENT_CORE_PATH` no resuelto), operaciones como export OTBM están bloqueadas (`RULE-33-C`).
- **Un solo slot de propuesta de IA**: solo puede haber una propuesta pendiente a la vez. Otros clientes quedan bloqueados con `RME-AI-PROPOSAL-OWNED`.
- **Archivos críticos protegidos**: `mcp_server.py`, `workspace_core/*`, `main.py`, etc. no se pueden modificar vía MCP.

---

## 7. Herramientas MCP relacionadas

| Categoría | Herramientas |
|---|---|
| Lectura de tiles | `rme_get_tile` |
| Modificación de tiles | `rme_paint_tile`, `rme_erase_tile` |
| Assets | `rme_get_assets` |
| Tilesets | `rme_get_tilesets` |
| Sprites | `rme_get_sprite_grid` |
| Item info | `rme_get_item_type_info` |
| Criaturas | `rme_get_creature_catalog` |
| Validación | `rme_run_critic`, `rme_validate_project`, `rme_get_validation_report` |
| Apertura de mapa | `rme_open_map` |

---

## 8. Ejemplos prácticos

### Ejemplo 1: Abrir un mapa y leer un tile

```json
{
  "name": "rme_open_map",
  "arguments": {
    "path": "C:/Mapas/Towns/Venore Town.otbm"
  }
}
```

Luego:

```json
{
  "name": "rme_get_tile",
  "arguments": {
    "x": 32810,
    "y": 32220,
    "z": 7
  }
}
```

### Ejemplo 2: Consultar assets del perfil activo

```json
{
  "name": "rme_get_assets",
  "arguments": {}
}
```

### Ejemplo 3: Validar una región antes de construir

```json
{
  "name": "rme_validate_project",
  "arguments": {
    "min_x": 100,
    "min_y": 100,
    "max_x": 120,
    "max_y": 120,
    "z": 7
  }
}
```

---

## 9. Criterios de validación

- El agente sabe abrir un `.otbm` existente y verificar que `ok: true`.
- El agente sabe leer un tile con coordenadas válidas (x, y, z enteros).
- El agente sabe que `rme_paint_tile` requiere `tile_id` válido y coordenadas dentro de rango.
- El agente sabe que no puede escribir IDs de ítem inventados; debe usar catálogos oficiales.
- El agente sabe que el Core certificado es opcional y que en modo Null ciertas operaciones están bloqueadas.

---

*Skill generada durante la Fase 7 del MCP Server universal para RME Alpha AI. Basada exclusivamente en código fuente real del repositorio.*
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
