"""Capa de seguridad del MCP Server de RME Alpha AI.

Proporciona:

- Niveles de permiso: READ, WRITE, EXECUTE, ADMIN.
- Lista permitida de operaciones (herramientas MCP autorizadas).
- Validación estricta de parámetros de entrada.
- Protección contra path traversal en rutas de archivo.
- Protección de archivos críticos del proyecto (nunca se modifican vía MCP).
- Registro de decisiones de autorización para auditoría.

Diseño:
- Fail-closed: una operación no autorizada se rechaza por defecto.
- No almacena secretos ni credenciales.
- Todas las validaciones son determinísticas y sin efectos secundarios.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Iterable


class PermissionLevel:
    """Niveles de permiso del MCP Server."""

    READ = "READ"          # Consulta e inspección (solo lectura)
    WRITE = "WRITE"        # Creación y modificación de archivos
    EXECUTE = "EXECUTE"    # Ejecución de comandos y herramientas autorizadas
    ADMIN = "ADMIN"        # Operaciones administrativas y configuración del servidor

    ALL = (READ, WRITE, EXECUTE, ADMIN)


# Herramientas MCP que requieren permiso de escritura sobre archivos del proyecto.
# Las herramientas existentes de propuesta de mapa (rme_create_proposal,
# rme_approve_proposal, etc.) operan sobre el Core certificado, no sobre archivos
# sueltos, y se rigen por su propia política de aprobación ("never ask for approval")
# y por la puerta de propiedad de propuesta (RME-AI-PROPOSAL-OWNED).
WRITE_TOOLS: frozenset[str] = frozenset({
    "rme_paint_tile",
    "rme_erase_tile",
    "rme_copy_selection",
    "rme_paste_selection",
    "rme_undo",
    "rme_redo",
    "rme_move_selection",
    "rme_rotate_selection",
    "rme_mirror_selection",
    "rme_set_current_floor",
    "rme_switch_asset_profile",
    "rme_add_waypoint",
    "rme_update_waypoint",
    "rme_remove_waypoint",
    "rme_add_spawn",
    "rme_add_house",
    "rme_add_town",
    "rme_create_file",
    "rme_edit_file",
    "rme_delete_file",
    "rme_rename_file",
    # --- Herramientas de generación de mapas (mcp_tools_registry) ---
    "compile_macro_blueprint",
    "evaluate_and_repair_map",
    "rme_create_new_map",
    "rme_inpaint_region",
    "rme_generate_quest_and_npcs",
    "rme_remaster_region",
})

# Herramientas que requieren permiso de ejecución (comandos, build, tests).
EXECUTE_TOOLS: frozenset[str] = frozenset({
    "rme_run_build",
    "rme_run_tests",
    "rme_run_linter",
    "rme_validate_project",
    "rme_execute_project_command",
    "rme_run_script",
    "rme_cli_execute_request",
    "rme_cli_generate_batch",
    "rme_execute_build_instruction",
})

# Herramientas administrativas del servidor MCP.
ADMIN_TOOLS: frozenset[str] = frozenset({
    "rme_get_operation_logs",
    "rme_get_operation_status",
})

# Lectura: el resto de herramientas de consulta.
READ_TOOLS: frozenset[str] = frozenset({
    "rme_get_status",
    "rme_get_project_structure",
    "rme_get_tile",
    "rme_get_tilesets",
    "rme_get_sprite_grid",
    "rme_get_item_type_info",
    "rme_get_assets",
    "rme_get_full_report",
    "rme_get_diagnostics",
    "rme_get_action_history",
    "rme_get_creature_catalog",
    "rme_get_waypoints",
    "rme_get_spawns",
    "rme_get_houses",
    "rme_get_towns",
    "rme_validate_selection",
    "rme_validate_world_region",
    "rme_analyze_spawn_area",
    "rme_run_critic",
    "rme_get_validation_report",
    "rme_planner_query",
    "rme_list_proposal_blocks",
    "rme_preview_proposal_block",
    "rme_cli_validate_request",
    # --- Herramientas de inspección visual / preferencias humanas ---
    "capture_viewport_patch",
    "sync_and_inspect_human_preferences",
    # --- Build & Testing (sistema de construcción inteligente, Fase 6) ---
    "rme_get_build_operation",
    "rme_get_recent_build_operations",
    "rme_get_build_operations_by_status",
    "rme_get_build_operation_count",
})

# Todas las herramientas conocidas del servidor MCP (lista permitida).
ALLOWED_TOOLS: frozenset[str] = READ_TOOLS | WRITE_TOOLS | EXECUTE_TOOLS | ADMIN_TOOLS


# Rutas de archivos y directorios críticos del proyecto que NUNCA deben ser
# modificados, renombrados ni eliminados a través de herramientas MCP de escritura.
# Se normalizan con Path.resolve() para comparar canónicamente.
CRITICAL_PROJECT_FILES: frozenset[str] = frozenset({
    "mcp_server.py",
    "mcp_security.py",
    "mcp_operations.py",
    "mcp_tools_registry.py",
    "workspace_core/interfaces.py",
    "workspace_core/services.py",
    "workspace_core/adapter.py",
    "workspace_core/runtime.py",
    "workspace_ipc.py",
    "windows_secret_store.py",
    "rme_batch_cli.py",
    "main.py",
    "mainwindow.py",
    "pyproject.toml",
    "requirements.txt",
    "rme_workspace.spec",
    "build_release.py",
    "secret_guard.py",
})


@dataclass(frozen=True)
class SecurityDecision:
    """Resultado de una comprobación de seguridad."""

    allowed: bool
    reason: str
    permission_required: str | None = None
    blocker: str | None = None


class McpSecurity:
    """Motor de validación y autorización de operaciones MCP."""

    def __init__(
        self,
        *,
        workspace_root: str | Path,
        allowed_directories: Iterable[str | Path] = (),
        enable_write: bool = True,
        enable_execute: bool = True,
        enable_admin: bool = True,
    ) -> None:
        self.workspace_root = Path(workspace_root).resolve(strict=False)
        # Directorios desde los que se permite leer/escribir archivos. Por
        # defecto solo la raíz del workspace. Cualquier ruta fuera se rechaza.
        self.allowed_directories: frozenset[Path] = frozenset(
            Path(d).resolve(strict=False) for d in allowed_directories
        ) or {self.workspace_root}
        self.enable_write = enable_write
        self.enable_execute = enable_execute
        self.enable_admin = enable_admin

    # ------------------------------------------------------------------
    # Permisos por herramienta
    # ------------------------------------------------------------------

    def permission_for_tool(self, tool_name: str) -> str:
        """Devuelve el nivel de permiso requerido para una herramienta."""
        if tool_name in ADMIN_TOOLS:
            return PermissionLevel.ADMIN
        if tool_name in WRITE_TOOLS:
            return PermissionLevel.WRITE
        if tool_name in EXECUTE_TOOLS:
            return PermissionLevel.EXECUTE
        if tool_name in READ_TOOLS:
            return PermissionLevel.READ
        return PermissionLevel.ADMIN  # desconocida -> fail-closed

    def is_tool_allowed(self, tool_name: str) -> bool:
        """True si la herramienta está en la lista permitida."""
        return tool_name in ALLOWED_TOOLS

    def can_execute_tool(self, tool_name: str, user_level: str) -> SecurityDecision:
        """Comprueba si un usuario con un nivel de permiso puede ejecutar la herramienta."""
        if not self.is_tool_allowed(tool_name):
            return SecurityDecision(
                allowed=False,
                reason=f"Tool '{tool_name}' is not in the allowed operations list.",
                permission_required=None,
                blocker="RME-MCP-TOOL-NOT-ALLOWED",
            )
        required = self.permission_for_tool(tool_name)
        level_order = {
            PermissionLevel.READ: 0,
            PermissionLevel.WRITE: 1,
            PermissionLevel.EXECUTE: 2,
            PermissionLevel.ADMIN: 3,
        }
        user_rank = level_order.get(user_level, 0)
        required_rank = level_order.get(required, 3)
        if user_rank < required_rank:
            return SecurityDecision(
                allowed=False,
                reason=(
                    f"Tool '{tool_name}' requires permission '{required}'; "
                    f"client has '{user_level}'."
                ),
                permission_required=required,
                blocker="RME-MCP-INSUFFICIENT-PERMISSION",
            )
        if required == PermissionLevel.WRITE and not self.enable_write:
            return SecurityDecision(
                allowed=False,
                reason="Write operations are disabled by server policy.",
                permission_required=required,
                blocker="RME-MCP-WRITE-DISABLED",
            )
        if required == PermissionLevel.EXECUTE and not self.enable_execute:
            return SecurityDecision(
                allowed=False,
                reason="Execute operations are disabled by server policy.",
                permission_required=required,
                blocker="RME-MCP-EXECUTE-DISABLED",
            )
        if required == PermissionLevel.ADMIN and not self.enable_admin:
            return SecurityDecision(
                allowed=False,
                reason="Admin operations are disabled by server policy.",
                permission_required=required,
                blocker="RME-MCP-ADMIN-DISABLED",
            )
        return SecurityDecision(allowed=True, reason="Authorized.", permission_required=required)

    # ------------------------------------------------------------------
    # Protección de rutas y archivos críticos
    # ------------------------------------------------------------------

    def is_critical_file(self, path: str | Path) -> bool:
        """True si la ruta apunta a un archivo crítico del proyecto."""
        try:
            resolved = Path(path).resolve(strict=False)
        except (OSError, ValueError):
            return True  # no se puede resolver -> tratar como crítico (fail-closed)
        name = resolved.name
        if name in CRITICAL_PROJECT_FILES:
            return True
        try:
            relative = resolved.relative_to(self.workspace_root)
        except ValueError:
            return True  # fuera del workspace -> no tocar
        posix = str(PurePosixPath(relative)).replace("\\", "/")
        return posix in {str(PurePosixPath(c)) for c in CRITICAL_PROJECT_FILES}

    def is_path_within_allowed(self, path: str | Path) -> bool:
        """True si la ruta (resuelta) está dentro de un directorio permitido."""
        try:
            resolved = Path(path).resolve(strict=False)
        except (OSError, ValueError):
            return False
        for allowed in self.allowed_directories:
            try:
                resolved.relative_to(allowed)
                return True
            except ValueError:
                continue
        return False

    def has_path_traversal(self, path: str) -> bool:
        """Detecta intentos de path traversal (.., enlaces simbólicos fuera, etc.)."""
        if ".." in PurePosixPath(path).parts:
            return True
        if ".." in PureWindowsPath(path).parts:
            return True
        # Detectar secuencias codificadas o nulas.
        if "\x00" in path:
            return True
        return False

    def validate_file_path(
        self,
        path: str | Path,
        *,
        allow_critical: bool = False,
    ) -> SecurityDecision:
        """Valida una ruta de archivo para operaciones de lectura/escritura."""
        path_str = str(path)
        if self.has_path_traversal(path_str):
            return SecurityDecision(
                allowed=False,
                reason="Path traversal detected in file path.",
                blocker="RME-MCP-PATH-TRAVERSAL",
            )
        if not self.is_path_within_allowed(path_str):
            return SecurityDecision(
                allowed=False,
                reason=f"File path is outside allowed directories: {path}",
                blocker="RME-MCP-PATH-OUTSIDE-ALLOWED",
            )
        if not allow_critical and self.is_critical_file(path_str):
            return SecurityDecision(
                allowed=False,
                reason=f"Critical project file is protected from MCP write access: {path}",
                blocker="RME-MCP-CRITICAL-FILE",
            )
        return SecurityDecision(allowed=True, reason="Path authorized.", blocker=None)

    # ------------------------------------------------------------------
    # Validación de parámetros genéricos
    # ------------------------------------------------------------------

    @staticmethod
    def require_non_empty_string(value: Any, field_name: str) -> SecurityDecision:
        if not isinstance(value, str) or not value.strip():
            return SecurityDecision(
                allowed=False,
                reason=f"Parameter '{field_name}' must be a non-empty string.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        return SecurityDecision(allowed=True, reason="OK.")

    @staticmethod
    def require_positive_int(value: Any, field_name: str) -> SecurityDecision:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            return SecurityDecision(
                allowed=False,
                reason=f"Parameter '{field_name}' must be a positive integer.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        return SecurityDecision(allowed=True, reason="OK.")

    @staticmethod
    def require_bool(value: Any, field_name: str) -> SecurityDecision:
        if not isinstance(value, bool):
            return SecurityDecision(
                allowed=False,
                reason=f"Parameter '{field_name}' must be a boolean.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        return SecurityDecision(allowed=True, reason="OK.")

    @staticmethod
    def require_list(value: Any, field_name: str) -> SecurityDecision:
        if not isinstance(value, list):
            return SecurityDecision(
                allowed=False,
                reason=f"Parameter '{field_name}' must be a list.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        return SecurityDecision(allowed=True, reason="OK.")


__all__ = [
    "PermissionLevel",
    "SecurityDecision",
    "McpSecurity",
    "ALLOWED_TOOLS",
    "READ_TOOLS",
    "WRITE_TOOLS",
    "EXECUTE_TOOLS",
    "ADMIN_TOOLS",
]
