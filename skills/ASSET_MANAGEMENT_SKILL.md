# Asset Management Skill

> **RME Alpha AI — Skill: Gestión de Assets**
>
> Nivel: Especializado  
> Dominio: Comprender formatos, recursos y procesos de administración de assets del cliente Tibia.  
> Basado en: `workspace_core/asset_constants.py`, `workspace_core/material_sync/`, `resources/` (data-15.30, data-15.33, materials), `workspace_core/adapter.py` (AssetProvider, AppearanceProvider), `workspace_core/services.py` (AssetService).

---

## 1. Descripción

Esta Skill permite a un agente de IA comprender los formatos de archivo, recursos y procesos de administración de assets de RME Alpha AI. Los assets del cliente Tibia (`appearances-*.dat`, `Tibia.dat`, `Tibia.spr`, `catalog-content.json`) no están incluidos en el repositorio por motivos legales; el usuario debe proporcionarlos en el primer inicio.

---

## 2. Objetivo

Permitir que un agente autorizado:

- Consulte los assets disponibles del perfil de activo activo.
- Entienda los árboles de assets versionados (15.24, 15.30, 15.33).
- Comprenda el sistema de sincronización de materiales (`material_sync`).
- Conozca los formatos de archivo de assets (XML, JSON, DAT, SPR).

---

## 3. Instrucciones de uso

1. **Consultar assets activos**: usar `rme_get_assets` para obtener el manifiesto de assets del perfil activo.
2. **Consultar tilesets y sprites**: usar `rme_get_tilesets` y `rme_get_sprite_grid` para explorar el catálogo de sprites.
3. **Consultar información de ítems**: usar `rme_get_item_type_info` para capacidades de un ítem específico.
4. **No asumir** que los assets del cliente Tibia están presentes; verificar con `rme_get_assets` si `official_appearances` es true.
5. **Respetar las reglas de sincronización**: `resources/materials` (15.24 base) es intocable; la carpeta del cliente es read-only.

---

## 4. Contexto del proyecto

### Estructura de assets versionados

```
resources/
├── materials/              # Árbol base 15.24 (INTOCABLE)
│   ├── materials.xml
│   ├── brushs.xml
│   ├── borders.xml
│   ├── tilesets.xml
│   ├── brushs/*.xml
│   ├── borders/*.xml
│   └── tilesets/*.xml
├── data-15.30/             # Árbol dedicado 15.30 (Summer 2026)
│   ├── materials.xml
│   ├── brushs.xml
│   ├── borders.xml
│   ├── tilesets.xml
│   └── ...
├── data-15.33/             # Árbol dedicado 15.33 (CipSoft)
│   ├── materials.xml
│   ├── brushs.xml
│   ├── borders.xml
│   ├── tilesets.xml
│   └── ...
└── items.xml               # Ítems del cliente
```

### Formatos de archivo de assets

| Formato | Uso |
|---|---|
| XML | `items.xml`, `materials.xml`, `brushs.xml`, `borders.xml`, `tilesets.xml`, y archivos específicos por categoría |
| JSON | `catalog-content.json` (catálogo de sprites) |
| DAT | `appearances-*.dat` (datos de apariciones del cliente Tibia) |
| SPR | `Tibia.spr` (sprites del cliente Tibia) |

### Sistema de sincronización de materiales (`workspace_core/material_sync/`)

| Módulo | Propósito |
|---|---|
| `source.py` | Lectura de assets desde la carpeta del cliente Tibia |
| `refresh.py` | Actualización de árboles versionados |
| `writer.py` | Escritura controlada de assets (solo con diff confirmado y `.bak`) |

### Reglas de sincronización

- **Targets**: `items_xml`, `tilesets` (~100 archivos), `brushs` (16 archivos), `borders`.
- **Read-only-first**: Scan reporta `dead_refs` vs `new_ids` — nada se escribe sin un diff confirmado.
- **Backups**: Cada write mantiene un `.bak` de seguridad.
- **Carpeta del cliente**: read-only.
- **resources/materials (15.24 base)**: intocable.
- **Fluid OTB IDs 1–20**: excluidos.

---

## 5. Procedimientos

### 5.1 Consultar assets del perfil activo

```json
{
  "name": "rme_get_assets",
  "arguments": {}
}
```

Respuesta incluye: `asset_root`, `catalog_entries`, `sprite_sheets`, `official_appearances`, `available`.

### 5.2 Listar tilesets de una categoría

```json
{
  "name": "rme_get_tilesets",
  "arguments": {
    "category_id": "appearance_category_1"
  }
}
```

O sin `category_id` para todos los tilesets.

### 5.3 Obtener sprite grid de un tileset

```json
{
  "name": "rme_get_sprite_grid",
  "arguments": {
    "tileset_id": "catalog_sheet_0_1_50"
  }
}
```

### 5.4 Consultar información de tipo de ítem

```json
{
  "name": "rme_get_item_type_info",
  "arguments": {
    "item_id": 33
  }
}
```

Respuesta incluye: `readable`, `writeable`, `allow_dist_read`, `max_text_length`, `write_once_item_id`, `unpassable`.

---

## 6. Restricciones

- **Assets del cliente Tibia no incluidos**: `appearances-*.dat`, `Tibia.dat`, `Tibia.spr` no están en el repositorio por motivos legales. El usuario debe proporcionarlos en el primer inicio.
- **resources/materials intocable**: el árbol base 15.24 nunca se modifica.
- **Carpeta del cliente read-only**: solo se lee para sincronización; no se escribe.
- **Fluid OTB IDs 1–20 excluidos**: no se usan en sincronización.
- **No escribir IDs de ítem directamente**: toda modificación de mapa debe ir por brush engines y materiales certificados.

---

## 7. Herramientas MCP relacionadas

| Herramienta | Propósito |
|---|---|
| `rme_get_assets` | Manifiesto de assets del perfil activo. |
| `rme_get_tilesets` | Listado de tilesets por categoría. |
| `rme_get_sprite_grid` | Sprites de un tileset específico. |
| `rme_get_item_type_info` | Capacidades certificadas de un ítem (legible, escribible, flags). |
| `rme_get_status` | Estado del proyecto incluyendo assets disponibles. |

---

## 8. Ejemplos prácticos

### Ejemplo 1: Consultar manifiesto de assets

```json
{
  "name": "rme_get_assets",
  "arguments": {}
}
```

### Ejemplo 2: Listar tilesets de categoría de apariencias

```json
{
  "name": "rme_get_tilesets",
  "arguments": {
    "category_id": "appearance_category_5"
  }
}
```

### Ejemplo 3: Obtener sprites de un tileset

```json
{
  "name": "rme_get_sprite_grid",
  "arguments": {
    "tileset_id": "appearance_page_5_0"
  }
}
```

### Ejemplo 4: Verificar si un ítem es escribible

```json
{
  "name": "rme_get_item_type_info",
  "arguments": {
    "item_id": 3031  // Gold coin
  }
}
```

---

## 9. Criterios de validación

- El agente sabe que los assets del cliente Tibia no están incluidos en el repositorio.
- El agente sabe consultar `rme_get_assets` para verificar disponibilidad de assets.
- El agente conoce los árboles versionados (15.24, 15.30, 15.33) y sabe que 15.24 es intocable.
- El agente sabe que `rme_get_item_type_info` devuelve capacidades como `readable`, `writeable`, `unpassable`.
- El agente sabe que las reglas de sincronización requieren diff confirmado y backups `.bak`.

---

*Skill generada durante la Fase 7 del MCP Server universal para RME Alpha AI. Basada exclusivamente en código fuente real del repositorio.*
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
