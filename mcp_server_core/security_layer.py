"""mcp_server_core/security_layer.py

Security Layer: control de acceso y autorización. Niveles de permiso:
- READ: consulta e inspección (solo lectura)
- WRITE: creación y modificación de archivos y tiles
- EXECUTE: ejecución de comandos y herramientas autorizadas
- ADMIN: operaciones administrativas y configuración del servidor

Reutiliza mcp_security.py (capa de seguridad de la raíz) para las decisiones
de autorización de rutas y permisos por herramienta.
"""

from __future__ import annotations

from typing import Optional

from mcp_server_core.interfaces import (
    ISecurityLayer,
    SecurityDecision,
    PathDecision,
    PERMISSION_READ,
    PERMISSION_WRITE,
    PERMISSION_EXECUTE,
    PERMISSION_ADMIN,
)

from mcp_security import McpSecurity as _BaseMcpSecurity


class SecurityLayer(ISecurityLayer):
    """Capa de seguridad del MCP Server."""

    def __init__(
        self,
        workspace_root: str,
        *,
        allowed_directories: Optional[list[str]] = None,
        enable_write: bool = True,
        enable_execute: bool = True,
        enable_admin: bool = True,
    ) -> None:
        self._security = _BaseMcpSecurity(
            workspace_root=workspace_root,
            allowed_directories=allowed_directories or [workspace_root],
            enable_write=enable_write,
            enable_execute=enable_execute,
            enable_admin=enable_admin,
        )

    # ------------------------------------------------------------------
    # Autorización por herramienta
    # ------------------------------------------------------------------

    def can_execute(self, tool_name: str, user_level: str) -> SecurityDecision:
        """Comprueba si un usuario con un nivel de permiso puede ejecutar la herramienta."""
        decision = self._security.can_execute_tool(tool_name, user_level)
        return SecurityDecision(
            allowed=decision.allowed,
            reason=decision.reason,
            permission_required=decision.permission_required,
            blocker=decision.blocker,
        )

    def permission_for_tool(self, tool_name: str) -> str:
        """Devuelve el nivel de permiso requerido para una herramienta."""
        return self._security.permission_for_tool(tool_name)

    # ------------------------------------------------------------------
    # Validación de rutas
    # ------------------------------------------------------------------

    def validate_path(self, path: str) -> PathDecision:
        """Valida una ruta de archivo para operaciones de lectura/escritura."""
        decision = self._security.validate_file_path(path, allow_critical=False)
        resolved: Optional[str] = None
        if decision.allowed:
            try:
                from pathlib import Path
                resolved = str(Path(path).expanduser().resolve())
            except (OSError, ValueError):
                resolved = None
        return PathDecision(
            allowed=decision.allowed,
            reason=decision.reason,
            blocker=decision.blocker,
            resolved_path=resolved,
        )

    def is_critical_file(self, path: str) -> bool:
        """True si la ruta apunta a un archivo crítico del proyecto."""
        return self._security.is_critical_file(path)


__all__ = ["SecurityLayer"]
