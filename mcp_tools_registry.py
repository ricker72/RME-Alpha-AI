"""Registro de herramientas MCP con esquemas de entrada y salida claramente definidos.

Cada herramienta registrada expone:

- `name`: nombre único de la herramienta MCP.
- `description`: descripción legible para clientes.
- `input_schema`: esqueleto JSON Schema que describe los parámetros de entrada.
- `output_schema`: esqueleto JSON Schema que describe la forma de la respuesta.
- `category`: categoría del master prompt (A..G).
- `permission_level`: nivel de permiso requerido (READ/WRITE/EXECUTE/ADMIN).
- `handler`: función invocable que ejecuta la operación sobre el proyecto.

El registro es el único punto donde se declaran las herramientas disponibles.
El dispatcher (`mcp_server.py`) consulta este registro para `tools/list` y
para validar los argumentos antes de invocar el handler.

No se inventan capacidades: cada handler delega en métodos reales de
`WorkspaceServices` / `ICoreEngine` ya existentes en el proyecto.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class McpToolDefinition:
    """Definición inmutable de una herramienta MCP."""

    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    category: str
    permission_level: str
    handler: Callable[..., Any]
    destuctive: bool = False  # True si la operación modifica el mapa o archivos
    requires_open_map: bool = False  # True si necesita un mapa OTBM cargado

    def to_mcp_entry(self) -> dict[str, Any]:
        """Devuelve la entrada tal como se espera en `tools/list` del MCP."""
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


# ---------------------------------------------------------------------------
# Registro global de herramientas MCP
# ---------------------------------------------------------------------------
_tool_registry: Optional["ToolRegistry"] = None


def get_tool_registry() -> "ToolRegistry":
    """Devuelve el registro global de herramientas MCP (singleton perezoso)."""
    global _tool_registry
    if _tool_registry is None:
        _tool_registry = ToolRegistry()
        _register_builtin_tools(_tool_registry)
    return _tool_registry


def _register_builtin_tools(registry: "ToolRegistry") -> None:
    """Registra las herramientas base del registro, incluyendo capture_viewport_patch."""
    import inspect

    from mcp_tools_registry_handlers import (
        capture_viewport_patch_handler,
        compile_macro_blueprint_handler,
        sync_and_inspect_human_preferences_handler,
        evaluate_and_repair_map_handler,
    )
    from mcp_operations import create_new_otbm_map, inpaint_map_region, generate_quest_and_npcs, remaster_map_region

    def _adapt(fn):
        """Adapt a keyword-only operation to the ``(args, client_name)`` contract.

        ``mcp_operations`` exposes plain functions with explicit keyword
        parameters, while the registry/bridge handlers receive a single
        ``args`` dict.  Filter the dict to the parameters the function actually
        accepts so stale schema keys cannot raise ``TypeError``.
        """
        accepted = {
            name for name, param in inspect.signature(fn).parameters.items()
            if param.kind in (
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            )
        }

        def handler(args: dict[str, Any], client_name: Optional[str] = None) -> Any:
            payload = {key: value for key, value in (args or {}).items() if key in accepted}
            return fn(**payload)

        handler.__name__ = getattr(fn, "__name__", "adapted_handler")
        return handler

    registry.register(
        McpToolDefinition(
            name='capture_viewport_patch',
            description=(
                'Renderiza un sector rectangular del viewport (x1,y1,x2,y2 en piso z) '
                'a un archivo PNG usando el motor visual del editor. '
                'Útil para auditoría visual CipSoft: inspección de bordes, '
                'pasillos tácticos y narrativa ambiental.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'x1': {'type': 'integer', 'description': 'Coordenada X inicial del sector'},
                    'y1': {'type': 'integer', 'description': 'Coordenada Y inicial del sector'},
                    'x2': {'type': 'integer', 'description': 'Coordenada X final del sector'},
                    'y2': {'type': 'integer', 'description': 'Coordenada Y final del sector'},
                    'z': {'type': 'integer', 'description': 'Piso (floor) a renderizar', 'default': 0},
                    'output_path': {'type': 'string', 'description': 'Ruta del archivo PNG de salida'},
                },
                'required': ['x1', 'y1', 'x2', 'y2', 'output_path'],
            },
            output_schema={
                'type': 'object',
                'properties': {
                    'ok': {'type': 'boolean'},
                    'message': {'type': 'string'},
                    'output_path': {'type': 'string'},
                    'width': {'type': 'integer'},
                    'height': {'type': 'integer'},
                    'tile_count': {'type': 'integer'},
                },
            },
            category='visual',
            permission_level='READ',
            handler=capture_viewport_patch_handler,
            requires_open_map=True,
        )
    )

    registry.register(
        McpToolDefinition(
            name='compile_macro_blueprint',
            description=(
                'Valida un MacroBlueprint (grafo topológico), lo compila a un layout '
                'espacial con coordenadas (x, y, z), hidrata desde SQLite RAG, opcionalmente '
                'puebla ecología (spawns y casas) y exporta sidecars XML. Devuelve coordenadas '
                'de sectores clave para inspección visual con capture_viewport_patch.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'blueprint_json': {
                        'type': 'object',
                        'description': 'MacroBlueprint como dict JSON (blueprint_type, theme_biome, nodes, edges)',
                    },
                    'origin_x': {
                        'type': 'integer',
                        'description': 'Coordenada X de origen para el nodo entrance',
                        'default': 0,
                    },
                    'origin_y': {
                        'type': 'integer',
                        'description': 'Coordenada Y de origen para el nodo entrance',
                        'default': 0,
                    },
                    'dry_run': {
                        'type': 'boolean',
                        'description': 'Si True, solo valida y compila sin modificar el mapa',
                        'default': True,
                    },
                    'db_path': {
                        'type': 'string',
                        'description': 'Ruta opcional a la base de conocimiento SQLite para hidratación RAG',
                    },
                    'populate_ecology': {
                        'type': 'boolean',
                        'description': 'Si True, genera spawns de criaturas y casas, y exporta sidecars XML (*-monster.xml, *-house.xml)',
                        'default': False,
                    },
                    'map_name': {
                        'type': 'string',
                        'description': 'Nombre base para los archivos sidecar XML generados',
                        'default': 'rme_map',
                    },
                    'sidecar_output_dir': {
                        'type': 'string',
                        'description': 'Directorio de salida para los sidecars XML',
                        'default': 'exports/sidecars',
                    },
                },
                'required': ['blueprint_json'],
            },
            output_schema={
                'type': 'object',
                'properties': {
                    'ok': {'type': 'boolean'},
                    'message': {'type': 'string'},
                    'dry_run': {'type': 'boolean'},
                    'applied': {'type': 'boolean'},
                    'applied_tiles': {'type': 'array'},
                    'layout': {'type': 'object'},
                    'validation': {'type': 'object'},
                    'key_sectors': {'type': 'array'},
                    'statistics': {'type': 'object'},
                    'populate_ecology': {'type': 'boolean'},
                    'ecology': {'type': 'object'},
                    'sidecar_paths': {'type': 'object'},
                },
            },
            category='macro',
            permission_level='WRITE',
            handler=compile_macro_blueprint_handler,
            requires_open_map=False,
        )
    )

    registry.register(
        McpToolDefinition(
            name='sync_and_inspect_human_preferences',
            description=(
                'Procesa registros pendientes de human_feedback.jsonl hacia SQLite y devuelve '
                'un resumen de las últimas correcciones realizadas por el usuario. '
                'Permite que Nemotron consulte errores corregidos antes de diseñar un mapa nuevo.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'limit': {
                        'type': 'integer',
                        'description': 'Número máximo de correcciones recientes a devolver',
                        'default': 5,
                    },
                    'jsonl_path': {
                        'type': 'string',
                        'description': 'Ruta opcional al archivo human_feedback.jsonl',
                    },
                    'db_path': {
                        'type': 'string',
                        'description': 'Ruta opcional a la base de datos SQLite',
                    },
                },
                'required': [],
            },
            output_schema={
                'type': 'object',
                'properties': {
                    'ok': {'type': 'boolean'},
                    'message': {'type': 'string'},
                    'processed': {'type': 'integer'},
                    'promoted': {'type': 'integer'},
                    'recent_corrections': {'type': 'array'},
                },
            },
            category='macro',
            permission_level='READ',
            handler=sync_and_inspect_human_preferences_handler,
            requires_open_map=False,
        )
    )

    registry.register(
        McpToolDefinition(
            name='evaluate_and_repair_map',
            description=(
                'Evalúa un sector del mapa con HumanMapperScore y, si el resultado '
                'no es auto-aprobable (score < 88 o hay blockers), ejecuta '
                'auto-reparación selectiva en las capas penalizadas. '
                'Devuelve el desglose completo del score, blockers restantes y '
                'coordenadas para inspección visual con capture_viewport_patch.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'x1': {
                        'type': 'integer',
                        'description': 'Coordenada X inicial del sector',
                    },
                    'y1': {
                        'type': 'integer',
                        'description': 'Coordenada Y inicial del sector',
                    },
                    'x2': {
                        'type': 'integer',
                        'description': 'Coordenada X final del sector',
                    },
                    'y2': {
                        'type': 'integer',
                        'description': 'Coordenada Y final del sector',
                    },
                    'z': {
                        'type': 'integer',
                        'description': 'Piso (floor) a evaluar',
                        'default': 0,
                    },
                    'auto_repair_layers': {
                        'type': 'boolean',
                        'description': 'Si True, ejecuta auto-reparación en capas penalizadas',
                        'default': True,
                    },
                },
                'required': ['x1', 'y1', 'x2', 'y2'],
            },
            output_schema={
                'type': 'object',
                'properties': {
                    'ok': {'type': 'boolean'},
                    'message': {'type': 'string'},
                    'score': {'type': 'number'},
                    'can_auto_accept': {'type': 'boolean'},
                    'blockers': {'type': 'array'},
                    'dimensions': {'type': 'object'},
                    'repaired_layers': {'type': 'array'},
                    'inspection_sectors': {'type': 'array'},
                },
            },
            category='macro',
            permission_level='WRITE',
            handler=evaluate_and_repair_map_handler,
            requires_open_map=False,
        )
    )

    registry.register(
        McpToolDefinition(
            name='rme_create_new_map',
            description=(
                'Crea un archivo .otbm nuevo y valido desde cero usando el '
                'serializador binario certificado de core/ (cabecera '
                '\\x00\\x00\\x00\\x00, nodo raiz 0xFE 0x00 OTBM_ROOTV1 y escaping '
                '0xFD), compatible al 100 % con RME, Canary/TFS y el pipeline de '
                '8 capas (EightLayerMapCompiler). Valida la ruta de salida con '
                'mcp_security.py, opcionalmente inicializa sidecars XML vacios '
                '(monster.xml / house.xml) y puede dejar el mapa cargado en la '
                'sesion MCP activa mediante rme_open_map.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'output_path': {
                        'type': 'string',
                        'description': 'Ruta del archivo .otbm a crear (ej. projects/generated/dragon_hunt.otbm)',
                    },
                    'width': {
                        'type': 'integer',
                        'description': 'Ancho del mapa en SQMs',
                        'default': 256,
                    },
                    'height': {
                        'type': 'integer',
                        'description': 'Alto del mapa en SQMs',
                        'default': 256,
                    },
                    'otbm_version': {
                        'type': 'integer',
                        'description': 'Version OTBM',
                        'default': 2,
                    },
                    'description': {
                        'type': 'string',
                        'description': 'Descripcion del mapa',
                        'default': 'Generated by RME-Alpha-AI',
                    },
                    'towns': {
                        'type': 'array',
                        'description': 'Pueblos opcionales [{id, name, temple_x, temple_y, temple_z}]',
                        'default': [],
                    },
                    'create_empty_sidecars': {
                        'type': 'boolean',
                        'description': 'Si True, crea monster.xml y house.xml vacios junto al .otbm',
                        'default': True,
                    },
                    'load_into_editor': {
                        'type': 'boolean',
                        'description': 'Si True, intenta cargar el mapa en la sesion MCP activa (rme_open_map)',
                        'default': True,
                    },
                },
                'required': ['output_path'],
            },
            output_schema={
                'type': 'object',
                'properties': {
                    'ok': {'type': 'boolean'},
                    'path': {'type': 'string'},
                    'width': {'type': 'integer'},
                    'height': {'type': 'integer'},
                    'otbm_version': {'type': 'integer'},
                    'description': {'type': 'string'},
                    'towns': {'type': 'array'},
                    'sidecars': {'type': 'array'},
                    'warnings': {'type': 'array'},
                    'loaded_into_editor': {'type': 'boolean'},
                    'load_reason': {'type': 'string'},
                    'message': {'type': 'string'},
                },
            },
            category='map',
            permission_level='WRITE',
            handler=_adapt(create_new_otbm_map),
            destuctive=True,
            requires_open_map=False,
        )
    )

    registry.register(
        McpToolDefinition(
            name='rme_inpaint_region',
            description=(
                'Rellena una region rectangular (x1, y1, x2, y2, z) del mapa '
                'activo usando el motor de inpainting contextual: analiza el '
                'anillo de borde (suelo dominante, entradas de camino, paredes '
                'parciales), consulta las estadisticas del bioma en SQLite, '
                'trazada caminos que conecten las entradas de perimetro, aplica '
                'bordes coherentes en la costura, pobla decoracion segun '
                'decoration_density y valida el parche con HumanMapperScore. '
                'Se ejecuta dentro de una transaccion reversible (Undo) y notifica '
                'al LiveDeltaBus (actor=ia) y al HumanFeedbackTracker.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'x1': {
                        'type': 'integer',
                        'description': 'Coordenada X inicial del rectangulo',
                    },
                    'y1': {
                        'type': 'integer',
                        'description': 'Coordenada Y inicial del rectangulo',
                    },
                    'x2': {
                        'type': 'integer',
                        'description': 'Coordenada X final del rectangulo',
                    },
                    'y2': {
                        'type': 'integer',
                        'description': 'Coordenada Y final del rectangulo',
                    },
                    'z': {
                        'type': 'integer',
                        'description': 'Piso (floor) a rellenar',
                        'default': 0,
                    },
                    'prompt_hint': {
                        'type': 'string',
                        'description': 'Pista opcional de estilo (ej. "claro de bosque con fogata", "cruce de calle empedrada")',
                        'default': '',
                    },
                    'preserve_existing_structures': {
                        'type': 'boolean',
                        'description': 'Si True, no sobrescribe casas, spawns ni NPCs existentes',
                        'default': True,
                    },
                },
                'required': ['x1', 'y1', 'x2', 'y2', 'z'],
            },
            output_schema={
                'type': 'object',
                'properties': {
                    'ok': {'type': 'boolean'},
                    'x1': {'type': 'integer'},
                    'y1': {'type': 'integer'},
                    'x2': {'type': 'integer'},
                    'y2': {'type': 'integer'},
                    'z': {'type': 'integer'},
                    'prompt_hint': {'type': 'string'},
                    'tiles_applied': {'type': 'integer'},
                    'applied': {'type': 'array'},
                    'score': {'type': 'object'},
                    'biome': {'type': 'string'},
                    'message': {'type': 'string'},
                },
            },
            category='map',
            permission_level='WRITE',
            handler=_adapt(inpaint_map_region),
            destuctive=True,
            requires_open_map=True,
        )
    )

    registry.register(
        McpToolDefinition(
            name='rme_generate_quest_and_npcs',
            description=(
                'Genera NPCs y objetos de quest (cofres/palancas) en una region '
                'rectangular del mapa activo, serializa el sidecar '
                '<mapa>-npc.xml y escribe scripts .lua funcionales para Canary '
                '(RevScriptSys) y TFS 1.x en exports/quests_lua/. Soporta los '
                'arquetipos city_market (NPCs urbanos) y dungeon_chest (cofre de '
                'recompensa con storage check y recompensa unica). Se ejecuta en '
                'una transaccion reversible (Undo) y notifica al LiveDeltaBus '
                '(actor=ia) y al HumanFeedbackTracker.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'x1': {
                        'type': 'integer',
                        'description': 'Coordenada X inicial del rectangulo',
                    },
                    'y1': {
                        'type': 'integer',
                        'description': 'Coordenada Y inicial del rectangulo',
                    },
                    'x2': {
                        'type': 'integer',
                        'description': 'Coordenada X final del rectangulo',
                    },
                    'y2': {
                        'type': 'integer',
                        'description': 'Coordenada Y final del rectangulo',
                    },
                    'z': {
                        'type': 'integer',
                        'description': 'Piso (floor) a poblar',
                        'default': 0,
                    },
                    'archetype': {
                        'type': 'string',
                        'description': 'Arquetipo: city_market o dungeon_chest',
                        'default': 'city_market',
                    },
                    'reward_item_ids': {
                        'type': 'array',
                        'description': 'IDs de items de recompensa para el cofre (solo dungeon_chest)',
                        'default': None,
                    },
                    'npc_names': {
                        'type': 'array',
                        'description': 'Nombres de NPC opcionales para sobrescribir los por defecto',
                        'default': None,
                    },
                },
                'required': ['x1', 'y1', 'x2', 'y2', 'z'],
            },
            output_schema={
                'type': 'object',
                'properties': {
                    'ok': {'type': 'boolean'},
                    'x1': {'type': 'integer'},
                    'y1': {'type': 'integer'},
                    'x2': {'type': 'integer'},
                    'y2': {'type': 'integer'},
                    'z': {'type': 'integer'},
                    'archetype': {'type': 'string'},
                    'map_name': {'type': 'string'},
                    'npcs': {'type': 'array'},
                    'quest_objects': {'type': 'array'},
                    'npc_xml_path': {'type': 'string'},
                    'lua_script_paths': {'type': 'array'},
                    'tiles_applied': {'type': 'integer'},
                    'message': {'type': 'string'},
                },
            },
            category='map',
            permission_level='WRITE',
            handler=_adapt(generate_quest_and_npcs),
            destuctive=True,
            requires_open_map=True,
        )
    )

    registry.register(
        McpToolDefinition(
            name='rme_remaster_region',
            description=(
                'Moderniza una región rectangular de un mapa clásico (8.60 / '
                '10.98) a la estética y riqueza visual de Tibia 15.33. Ejecuta '
                'tres pasadas: variación de suelo (variantes naturales del mismo '
                'material), re-bordeado inteligente (borders.xml / transition_edges) '
                'y enriquecimiento micro-ambiental (detalles no bloqueantes). '
                'Preserva al 100 % rutas, puertas, casas, escaleras y spawns. '
                'Se ejecuta en una transacción reversible (Undo) y notifica al '
                'LiveDeltaBus (actor=ia) y al HumanFeedbackTracker. Devuelve el '
                'comparativo de HumanMapperScore (antes/después).'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'x1': {
                        'type': 'integer',
                        'description': 'Coordenada X inicial del rectangulo',
                    },
                    'y1': {
                        'type': 'integer',
                        'description': 'Coordenada Y inicial del rectangulo',
                    },
                    'x2': {
                        'type': 'integer',
                        'description': 'Coordenada X final del rectangulo',
                    },
                    'y2': {
                        'type': 'integer',
                        'description': 'Coordenada Y final del rectangulo',
                    },
                    'z': {
                        'type': 'integer',
                        'description': 'Piso (floor) a modernizar',
                        'default': 0,
                    },
                    'intensity': {
                        'type': 'string',
                        'description': 'Intensidad de la modernización: subtle, balanced o rich',
                        'default': 'balanced',
                    },
                    'preserve_houses': {
                        'type': 'boolean',
                        'description': 'Si True, no modifica tiles con house_id',
                        'default': True,
                    },
                },
                'required': ['x1', 'y1', 'x2', 'y2', 'z'],
            },
            output_schema={
                'type': 'object',
                'properties': {
                    'ok': {'type': 'boolean'},
                    'x1': {'type': 'integer'},
                    'y1': {'type': 'integer'},
                    'x2': {'type': 'integer'},
                    'y2': {'type': 'integer'},
                    'z': {'type': 'integer'},
                    'intensity': {'type': 'string'},
                    'preserve_houses': {'type': 'boolean'},
                    'before_score': {'type': 'object'},
                    'after_score': {'type': 'object'},
                    'score_before': {'type': 'number'},
                    'score_after': {'type': 'number'},
                    'tiles_changed': {'type': 'array'},
                    'applied': {'type': 'array'},
                    'analysis': {'type': 'object'},
                    'message': {'type': 'string'},
                },
            },
            category='map',
            permission_level='WRITE',
            handler=_adapt(remaster_map_region),
            destuctive=True,
            requires_open_map=True,
        )
    )


class ToolRegistry:
    """Registro central de herramientas MCP."""

    def __init__(self) -> None:
        self._tools: dict[str, McpToolDefinition] = {}
        self._lock = __import__("threading").RLock()

    def register(self, tool: McpToolDefinition) -> None:
        """Registra una herramienta (reemplaza si ya existe el mismo nombre)."""
        with self._lock:
            self._tools[tool.name] = tool

    def unregister(self, name: str) -> bool:
        with self._lock:
            return self._tools.pop(name, None) is not None

    def get(self, name: str) -> Optional[McpToolDefinition]:
        with self._lock:
            return self._tools.get(name)

    def list_tools(self) -> list[McpToolDefinition]:
        with self._lock:
            return list(self._tools.values())

    def to_mcp_list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [tool.to_mcp_entry() for tool in self._tools.values()]

    def contains(self, name: str) -> bool:
        with self._lock:
            return name in self._tools


__all__ = ["McpToolDefinition", "ToolRegistry"]
