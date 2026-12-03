"""mcp_server_core/interfaces.py

Contratos (Protocolos y DTOs) que definen la interfaz estable entre los
módulos del MCP Server Core y el Project Adapter Layer.

Este archivo NO contiene lógica de negocio: solo define QUÉ métodos y
estructuras de datos espera cada módulo, para poder programar contra una
interfaz estable sin acoplamiento directo.

Terminología:
- Project Adapter: el único puente hacia RME Alpha AI (WorkspaceServices)
- CommandResult: resultado de ejecutar una herramienta MCP
- SecurityDecision: resultado de una comprobación de autorización
- ValidationDecision: resultado de validar parámetros de entrada
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, Iterable, Optional, Any, Literal, runtime_checkable


# ============================================================================
# DTOs de intercambio entre módulos del MCP Server Core
# ============================================================================

@dataclass(frozen=True)
class ToolDefinition:
    """Definición inmutable de una herramienta MCP registrada."""
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    category: str
    permission_level: str
    destructive: bool = False
    requires_open_map: bool = False


@dataclass(frozen=True)
class ResourceDefinition:
    """Definición inmutable de un resource MCP."""
    uri: str
    name: str
    mime_type: str
    description: str = ""


@dataclass(frozen=True)
class PromptDefinition:
    """Definición inmutable de un prompt MCP."""
    name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CommandResult:
    """Resultado estructurado de ejecutar una operación MCP."""
    ok: bool
    message: str = ""
    blocker: Optional[str] = None
    payload: Any = None
    operation_id: Optional[str] = None


@dataclass(frozen=True)
class SecurityDecision:
    """Resultado de una comprobación de autorización (Security Layer)."""
    allowed: bool
    reason: str = ""
    permission_required: Optional[str] = None
    blocker: Optional[str] = None


@dataclass(frozen=True)
class ValidationDecision:
    """Resultado de validar parámetros de entrada (Validation Engine)."""
    valid: bool
    reason: str = ""
    blocker: Optional[str] = None


@dataclass(frozen=True)
class PathDecision:
    """Resultado de validar una ruta de archivo (File System Manager)."""
    allowed: bool
    reason: str = ""
    blocker: Optional[str] = None
    resolved_path: Optional[str] = None


@dataclass(frozen=True)
class OperationRecord:
    """Registro de una operación ejecutada (Operation Tracker)."""
    operation_id: str
    timestamp: float
    client_name: Optional[str]
    tool: str
    method: str
    status: str  # "running" | "ok" | "error" | "blocked"
    message: str
    blocker: Optional[str]
    duration_ms: Optional[float]
    files_affected: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProjectStatus:
    """Estado del proyecto expuesto por el Project Adapter."""
    product: str = "RME Alpha AI"
    server_version: str = "0.2.0"
    core_ready: bool = False
    map_loaded: bool = False
    world_metadata: dict[str, Any] = field(default_factory=dict)
    ai_state: str = "idle"
    validation_state: str = "unknown"
    blocker: Optional[str] = None


@dataclass(frozen=True)
class TileInfo:
    """Información de un tile del mapa."""
    x: int
    y: int
    z: int
    ground_id: Optional[int] = None
    item_id: int = 0
    items: tuple[Any, ...] = ()
    walkable: bool = True
    house_id: Optional[int] = None
    spawn: Optional[Any] = None


@dataclass(frozen=True)
class MapMetadata:
    """Metadatos del mapa cargado."""
    width: int = 0
    height: int = 0
    floor_min: int = 0
    floor_max: int = 15
    current_floor: int = 7
    source_path: Optional[str] = None
    validation_state: str = "unknown"


@dataclass(frozen=True)
class ProjectContext:
    """Contexto actual del proyecto para el servidor MCP."""
    map_loaded: bool = False
    metadata: Optional[MapMetadata] = None
    current_floor: int = 7
    selection_count: int = 0
    assets_available: bool = False
    creature_catalogs: tuple[str, ...] = ()


@dataclass(frozen=True)
class AssetInfo:
    """Información de assets del cliente Tibia."""
    asset_root: str
    catalog_entries: int = 0
    sprite_sheets: int = 0
    official_appearances: bool = False
    available: bool = False


@dataclass(frozen=True)
class CriticResult:
    """Resultado del critic del proyecto."""
    score: float = 0.0
    diagnostics: tuple[dict[str, Any], ...] = ()
    message: str = ""


@dataclass(frozen=True)
class ValidationReport:
    """Reporte de validación del proyecto."""
    blockers: tuple[dict[str, str], ...] = ()
    warnings: tuple[dict[str, str], ...] = ()
    info: tuple[dict[str, str], ...] = ()


# ============================================================================
# Protocolos (interfaces estables) entre módulos
# ============================================================================

@runtime_checkable
class ICoreProjectAdapter(Protocol):
    """Interfaz estable del Project Adapter Layer.

    El MCP Server Core programa contra este protocolo, nunca contra
    WorkspaceServices o ICoreEngine directamente. Cualquier implementación
    que cumpla este protocolo puede conectarse al servidor.
    """

    def get_status(self) -> ProjectStatus:
        """Estado general del proyecto y del servidor."""
        ...

    def open_map(self, path: str) -> CommandResult:
        """Abrir un archivo OTBM existente."""
        ...

    def read_tile(self, x: int, y: int, z: int) -> TileInfo:
        """Leer el tile stack en una coordenada."""
        ...

    def paint_tile(self, x: int, y: int, z: int, tile_id: int) -> CommandResult:
        """Pintar un tile en el mapa."""
        ...

    def erase_tile(self, x: int, y: int, z: int) -> CommandResult:
        """Borrar un tile del mapa."""
        ...

    def get_assets(self) -> AssetInfo:
        """Listar assets disponibles del perfil activo."""
        ...

    def get_tilesets(self, category_id: Optional[str] = None) -> list[dict[str, Any]]:
        """Listar tilesets de una categoría (o todas)."""
        ...

    def get_sprite_grid(self, tileset_id: str) -> list[dict[str, Any]]:
        """Listar sprites de un tileset."""
        ...

    def get_item_type_info(self, item_id: int) -> dict[str, Any]:
        """Obtener capacidades certificadas de un tipo de ítem."""
        ...

    def get_creature_catalog(self, kind: str) -> list[dict[str, Any]]:
        """Listar monstruos o NPCs del catálogo certificado."""
        ...

    def run_critic(self) -> CriticResult:
        """Ejecutar el critic sobre el mapa actual."""
        ...

    def validate_selection(self, coords: Iterable[tuple[int, int, int]]) -> CommandResult:
        """Validar una selección de tiles."""
        ...

    def generate_validation_report(self) -> ValidationReport:
        """Generar un reporte de validación del mapa."""
        ...

    def get_full_report(self) -> dict[str, Any]:
        """Reporte completo de diagnósticos del workspace."""
        ...

    def get_diagnostics(self) -> tuple[str, ...]:
        """Diagnósticos crudos del engine."""
        ...

    def execute_blueprint(self, plan: dict[str, Any]) -> CommandResult:
        """Ejecutar un plan semántico certificado."""
        ...

    def export_otbm(self, destination: str) -> CommandResult:
        """Exportar el mapa a OTBM."""
        ...

    def get_operation_logs(self, limit: int) -> list[dict[str, Any]]:
        """Leer logs de operaciones MCP."""
        ...

    def get_operation_status(self, operation_id: str) -> Optional[dict[str, Any]]:
        """Obtener el estado de una operación por ID."""
        ...


@runtime_checkable
class IToolHandler(Protocol):
    """Interfaz para handlers de herramientas MCP."""
    def handle(self, args: dict[str, Any], client_name: Optional[str] = None) -> Any:
        ...


@runtime_checkable
class IValidationEngine(Protocol):
    """Interfaz del Validation Engine."""
    def validate_tool_args(self, tool_name: str, args: dict[str, Any]) -> ValidationDecision:
        ...

    def validate_coordinates(self, x: int, y: int, z: int) -> ValidationDecision:
        ...


@runtime_checkable
class ISecurityLayer(Protocol):
    """Interfaz de la Security Layer."""
    def can_execute(self, tool_name: str, user_level: str) -> SecurityDecision:
        ...

    def validate_path(self, path: str) -> PathDecision:
        ...

    def is_critical_file(self, path: str) -> bool:
        ...


@runtime_checkable
class IFileSystemManager(Protocol):
    """Interfaz del File System Manager."""
    def read_file(self, path: str) -> CommandResult:
        ...

    def create_file(self, path: str, content: str) -> CommandResult:
        ...

    def edit_file(self, path: str, old_string: str, new_string: str) -> CommandResult:
        ...

    def delete_file(self, path: str) -> CommandResult:
        ...

    def rename_file(self, old_path: str, new_path: str) -> CommandResult:
        ...

    def list_directory(self, path: str) -> CommandResult:
        ...


@runtime_checkable
class ICommandExecutionEngine(Protocol):
    """Interfaz del Command Execution Engine."""
    def execute(self, tool_name: str, args: dict[str, Any], client_name: Optional[str] = None) -> CommandResult:
        ...

    def cancel(self, operation_id: str) -> bool:
        ...

    def get_status(self, operation_id: str) -> Optional[dict[str, Any]]:
        ...


@runtime_checkable
class IResponseManagement(Protocol):
    """Interfaz de Response Management."""
    def success(self, message: str, payload: Any, operation_id: Optional[str] = None) -> dict[str, Any]:
        ...

    def failure(self, message: str, blocker: Optional[str], payload: Any = None,
                operation_id: Optional[str] = None) -> dict[str, Any]:
        ...

    def mcp_tool_response(self, result: Any) -> dict[str, Any]:
        ...

    def mcp_resource_response(self, uri: str, mime_type: str, text: str) -> dict[str, Any]:
        ...


# Niveles de permiso (reexportados para conveniencia)
PERMISSION_READ = "READ"
PERMISSION_WRITE = "WRITE"
PERMISSION_EXECUTE = "EXECUTE"
PERMISSION_ADMIN = "ADMIN"

PERMISSION_ALL = (PERMISSION_READ, PERMISSION_WRITE, PERMISSION_EXECUTE, PERMISSION_ADMIN)

__all__ = [
    "ToolDefinition",
    "ResourceDefinition",
    "PromptDefinition",
    "CommandResult",
    "SecurityDecision",
    "ValidationDecision",
    "PathDecision",
    "OperationRecord",
    "ProjectStatus",
    "TileInfo",
    "MapMetadata",
    "ProjectContext",
    "AssetInfo",
    "CriticResult",
    "ValidationReport",
    "ICoreProjectAdapter",
    "IToolHandler",
    "IValidationEngine",
    "ISecurityLayer",
    "IFileSystemManager",
    "ICommandExecutionEngine",
    "IResponseManagement",
    "PERMISSION_READ",
    "PERMISSION_WRITE",
    "PERMISSION_EXECUTE",
    "PERMISSION_ADMIN",
    "PERMISSION_ALL",
]
