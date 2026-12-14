"""RME Alpha AI MCP server.

Local STDIO MCP bridge.  It deliberately exposes semantic operations only:
the certified Workspace/Planner path resolves assets and performs validation.
Models never receive a direct tile/OTBM write primitive.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import uuid
import socket
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from workspace_core.services import WorkspaceServices
from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack, SpriteEntry, BrushData
from runtime_metrics import snapshot as runtime_metrics, warnings as runtime_warnings
from generation_integration import block_coordinates_from_diff, blocks_from_diff
from rme_batch_cli import ALLOWED_OPERATIONS, load_spec, write_bat, MAX_REQUEST_CHARS

from mcp_operations import OperationTracker
from mcp_security import McpSecurity, PermissionLevel, ALLOWED_TOOLS, WRITE_TOOLS, EXECUTE_TOOLS, ADMIN_TOOLS
from mcp_tools_registry import ToolRegistry, McpToolDefinition
from mcp_server_bridge import McpServerBridge
from mcp_notifications import McpNotification

PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "rme-alpha-ai"
SERVER_VERSION = "0.2.0"
WRITE_CONFIRM_ENV = "RME_MCP_ALLOW_APPROVAL"
logger = logging.getLogger(__name__)
# Política de sesión: "never ask for approval". Cuando la variable no está
# definida, la aprobación está habilitada por defecto ("1"); el servidor nunca
# solicita confirmación explícita al usuario para aplicar propuestas/bloques.
# Se conserva únicamente la puerta de propiedad de propuesta
# (RME-AI-PROPOSAL-OWNED) y la validación certificada del Core.


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return {key: _jsonable(item) for key, item in asdict(value).items()}
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (tuple, list, set)):
        return [_jsonable(item) for item in value]
    if hasattr(value, "__dict__") and not isinstance(value, type):
        return {str(key): _jsonable(item) for key, item in vars(value).items() if not key.startswith("_")}
    return value


class RmeMcpServer:
    """MCP method dispatcher backed by one certified Workspace instance."""

    def __init__(self, services: WorkspaceServices) -> None:
        self.services = services
        self.session_id = str(uuid.uuid4())
        self._lock = threading.RLock()
        self._events: list[dict[str, Any]] = []
        self._stage_started: dict[str, tuple[float, dict[str, Any]]] = {}
        # Ownership de la propuesta de IA activa: evita que un segundo
        # cliente MCP (Codex, OpenCode, otra sesion de Claude...) pise o
        # apruebe silenciosamente la propuesta pendiente de otro. Ver
        # _check_proposal_conflict / _require_proposal_owner.
        self._proposal_owner: str | None = None
        self._preview_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="RMEAlphaAI-preview")
        self._preview_lock = threading.Lock()
        self._preview_running = False
        self._preview_serial = 0

        # --- Nuevos módulos del MCP Server mejorado ---
        self.operation_tracker = OperationTracker()
        ws_root = Path(__file__).resolve().parent
        self.security = McpSecurity(workspace_root=ws_root, allowed_directories=(ws_root,))
        self.tool_registry = ToolRegistry()
        self._register_default_tools()

        # --- Bridge hacia la arquitectura modular mcp_server_core/ ---
        ws_root = Path(__file__).resolve().parent
        self.bridge = McpServerBridge(
            services=self.services,
            workspace_root=str(ws_root),
            enable_write=True,
            enable_execute=True,
            enable_admin=True,
        )
        # Registrar las 24 herramientas nuevas en el bridge modular
        self._register_bridge_default_tools()
        # ------------------------------------------------------------

    def _event(self, name: str, **details: Any) -> None:
        with self._lock:
            self._events.append({"event": name, "details": _jsonable(details)})
            del self._events[:-200]

    def _asset_context(self) -> dict[str, Any]:
        """Expose the active asset identity in every generation trace."""
        try:
            from workspace_core.asset_versions import active_asset_version, ai_version_context

            version = active_asset_version() or {}
            return {
                "version": version.get("version"),
                "label": version.get("label"),
                "appearances_sha256": version.get("appearances_sha256"),
                "context": ai_version_context(),
            }
        except Exception as exc:  # diagnostics must never break MCP
            return {"error": f"asset context unavailable: {type(exc).__name__}"}

    def record_stage_metrics(self, stage: str, phase: str, **details: Any) -> None:
        """Append a bounded before/after resource sample to the audit trail."""
        metrics = runtime_metrics()
        now = time.monotonic()
        duration_ms = None
        if phase == "before":
            with self._lock:
                self._stage_started[stage] = (now, metrics)
        elif phase == "after":
            with self._lock:
                started = self._stage_started.pop(stage, None)
            if started is not None:
                duration_ms = round((now - started[0]) * 1000.0, 1)
                details.setdefault("started_metrics", started[1])
        self._event("stage_metrics", stage=stage, phase=phase, metrics=metrics,
                    duration_ms=duration_ms, recorded_at=time.time(), **details)

    def stage_summary(self) -> list[dict[str, Any]]:
        """Return compact before/after rows for the read-only HUD."""
        rows: dict[str, dict[str, Any]] = {}
        with self._lock:
            events = list(self._events)
        for event in events:
            if event.get("event") != "stage_metrics":
                continue
            details = event["details"]
            row = rows.setdefault(details["stage"], {"stage": details["stage"], "status": "running"})
            metrics = details.get("metrics") or {}
            if details.get("phase") == "before":
                row["ram_before"] = metrics.get("process_rss_mb")
                row["cpu_before"] = metrics.get("process_cpu_percent")
            elif details.get("phase") == "after":
                row["ram_after"] = metrics.get("process_rss_mb")
                row["cpu_after"] = metrics.get("process_cpu_percent")
                row["duration_ms"] = details.get("duration_ms")
                row["status"] = "PASS" if details.get("ok", True) else "BLOCKED"
        return list(rows.values())[-8:]

    def _result(self, result: Any) -> dict[str, Any]:
        return {"ok": bool(getattr(result, "ok", False)), "message": str(getattr(result, "message", "")),
                "blocker": getattr(result, "blocker", None), "payload": _jsonable(getattr(result, "payload", None))}

    def _proposal_pending_elsewhere(self, client_name: str | None) -> bool:
        current = self.services.ai.current_proposal
        return (
            current is not None
            and getattr(current, "status", None) == "proposed"
            and self._proposal_owner not in (None, client_name)
        )

    def _check_proposal_conflict(self, client_name: str | None) -> dict[str, Any] | None:
        """Fail-closed: no permite crear una propuesta nueva mientras otro cliente MCP tiene una pendiente."""
        if not self._proposal_pending_elsewhere(client_name):
            return None
        return self._result(CoreOperationResult(
            False,
            f"A proposal from '{self._proposal_owner}' is still pending review. "
            "Approve or reject it before creating another one.",
            blocker="RME-AI-PROPOSAL-OWNED",
        ))

    def _require_proposal_owner(self, client_name: str | None) -> dict[str, Any] | None:
        """Fail-closed: solo el cliente dueno de la propuesta pendiente puede aprobarla/rechazarla."""
        if not self._proposal_pending_elsewhere(client_name):
            return None
        return self._result(CoreOperationResult(
            False,
            f"This proposal belongs to '{self._proposal_owner}'; only that client can approve or reject it.",
            blocker="RME-AI-PROPOSAL-OWNED",
        ))

    def _register_default_tools(self) -> None:
        """Registra las herramientas MCP existentes y las nuevas mejoradas.

        Cada herramienta declara su esquema de entrada/salida, categoría,
        nivel de permiso y handler. Los handlers existentes se mantienen
        intactos para garantizar compatibilidad total.
        """

        def make_handler(tool_name: str):
            def handler(args: dict[str, Any], client_name: str | None = None) -> Any:
                return self.call(tool_name, args, client_name=client_name)
            return handler

        # --- Project Intelligence (A) ---
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_project_structure",
            description="Read the workspace directory structure, source files and key project metadata.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Project Intelligence",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_get_project_structure"),
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_project_configuration",
            description="Read RME Alpha AI configuration files (pyproject.toml, requirements.txt, specs).",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Project Intelligence",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_get_project_configuration"),
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_project_modules",
            description="List Python modules and packages of the workspace.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Project Intelligence",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_get_project_modules"),
        ))

        # --- Code Intelligence (B) ---
        self.tool_registry.register(McpToolDefinition(
            name="rme_search_code",
            description="Search for text across workspace source files.",
            input_schema={"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}}, "required": ["pattern"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Code Intelligence",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_search_code"),
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_read_file",
            description="Read the contents of a text file within the workspace.",
            input_schema={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Code Intelligence",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_read_file"),
        ))

        # --- Project Modification (C) ---
        self.tool_registry.register(McpToolDefinition(
            name="rme_create_file",
            description="Create a new text file in the workspace (protected files are blocked).",
            input_schema={"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Project Modification",
            permission_level=PermissionLevel.WRITE,
            handler=make_handler("rme_create_file"),
            destuctive=True,
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_edit_file",
            description="Edit an existing text file in the workspace (protected files are blocked).",
            input_schema={"type": "object", "properties": {"path": {"type": "string"}, "old_string": {"type": "string"}, "new_string": {"type": "string"}}, "required": ["path", "old_string", "new_string"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Project Modification",
            permission_level=PermissionLevel.WRITE,
            handler=make_handler("rme_edit_file"),
            destuctive=True,
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_delete_file",
            description="Delete a file from the workspace (protected files are blocked).",
            input_schema={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Project Modification",
            permission_level=PermissionLevel.WRITE,
            handler=make_handler("rme_delete_file"),
            destuctive=True,
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_rename_file",
            description="Rename or move a file within the workspace (protected files are blocked).",
            input_schema={"type": "object", "properties": {"old_path": {"type": "string"}, "new_path": {"type": "string"}}, "required": ["old_path", "new_path"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Project Modification",
            permission_level=PermissionLevel.WRITE,
            handler=make_handler("rme_rename_file"),
            destuctive=True,
        ))

        # --- Game Development (D) ---
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_tile",
            description="Read the tile stack at a given coordinate of the loaded map.",
            input_schema={"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "z": {"type": "integer"}}, "required": ["x", "y", "z"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Game Development",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_get_tile"),
            requires_open_map=True,
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_paint_tile",
            description="Paint a single tile on the loaded map through the certified Core.",
            input_schema={"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "z": {"type": "integer"}, "tile_id": {"type": "integer"}}, "required": ["x", "y", "z", "tile_id"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Game Development",
            permission_level=PermissionLevel.WRITE,
            handler=make_handler("rme_paint_tile"),
            destuctive=True,
            requires_open_map=True,
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_erase_tile",
            description="Erase a single tile on the loaded map through the certified Core.",
            input_schema={"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "z": {"type": "integer"}}, "required": ["x", "y", "z"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Game Development",
            permission_level=PermissionLevel.WRITE,
            handler=make_handler("rme_erase_tile"),
            destuctive=True,
            requires_open_map=True,
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_assets",
            description="List available assets, tilesets and sprite grids for the active asset profile.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Game Development",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_get_assets"),
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_tilesets",
            description="List tilesets for a category (or all categories).",
            input_schema={"type": "object", "properties": {"category_id": {"type": "string"}}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Game Development",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_get_tilesets"),
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_sprite_grid",
            description="List sprites for a given tileset.",
            input_schema={"type": "object", "properties": {"tileset_id": {"type": "string"}}, "required": ["tileset_id"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Game Development",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_get_sprite_grid"),
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_item_type_info",
            description="Get certified item capabilities for an item ID (readable, writeable, flags...).",
            input_schema={"type": "object", "properties": {"item_id": {"type": "integer"}}, "required": ["item_id"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Game Development",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_get_item_type_info"),
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_creature_catalog",
            description="List resolved monsters or NPCs from the certified creature catalog.",
            input_schema={"type": "object", "properties": {"kind": {"type": "string"}, "refresh": {"type": "boolean"}}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Game Development",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_get_creature_catalog"),
        ))

        # --- Build & Testing (E) ---
        self.tool_registry.register(McpToolDefinition(
            name="rme_run_critic",
            description="Run the certified critic over the current map and return score/diagnostics.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Build & Testing",
            permission_level=PermissionLevel.EXECUTE,
            handler=make_handler("rme_run_critic"),
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_validate_project",
            description="Validate the current selection or world region through the certified Core.",
            input_schema={"type": "object", "properties": {"min_x": {"type": "integer"}, "min_y": {"type": "integer"}, "max_x": {"type": "integer"}, "max_y": {"type": "integer"}, "z": {"type": "integer"}}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Build & Testing",
            permission_level=PermissionLevel.EXECUTE,
            handler=make_handler("rme_validate_project"),
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_validation_report",
            description="Generate a validation report of the current map state.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Build & Testing",
            permission_level=PermissionLevel.EXECUTE,
            handler=make_handler("rme_get_validation_report"),
        ))

        # --- Automation (F) ---
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_operation_logs",
            description="Read recent MCP operation logs (audit trail).",
            input_schema={"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1}}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Automation",
            permission_level=PermissionLevel.ADMIN,
            handler=make_handler("rme_get_operation_logs"),
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_operation_status",
            description="Get the status of a specific MCP operation by its ID.",
            input_schema={"type": "object", "properties": {"operation_id": {"type": "string"}}, "required": ["operation_id"]},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Automation",
            permission_level=PermissionLevel.ADMIN,
            handler=make_handler("rme_get_operation_status"),
        ))

        # --- Project Communication (G) ---
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_full_report",
            description="Get a full diagnostics report of the workspace and Core state.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Project Communication",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_get_full_report"),
        ))
        self.tool_registry.register(McpToolDefinition(
            name="rme_get_diagnostics",
            description="Get raw diagnostics strings from the Core engine.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
            category="Project Communication",
            permission_level=PermissionLevel.READ,
            handler=make_handler("rme_get_diagnostics"),
        ))

    def _register_bridge_default_tools(self) -> None:
        """Registra las 24 herramientas nuevas en el bridge modular (mcp_server_core/).

        Cada herramienta se registra con su esquema de entrada/salida, categoría,
        nivel de permiso y handler. Los handlers delegan en los métodos _handle_*
        existentes de RmeMcpServer, que a su vez usan WorkspaceServices / ICoreEngine
        a través del Project Adapter Layer.
        """

        def make_bridge_handler(handler_method):
            def handler(args: dict[str, Any], client_name: Optional[str] = None) -> Any:
                return handler_method(args)
            return handler

        registrations = [
            # --- Project Intelligence (A) ---
            (
                "rme_get_project_structure",
                "Read the workspace directory structure, source files and key project metadata.",
                {"type": "object", "properties": {}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Project Intelligence", PermissionLevel.READ, self._handle_get_project_structure, False, False,
            ),
            (
                "rme_get_project_configuration",
                "Read RME Alpha AI configuration files (pyproject.toml, requirements.txt, specs).",
                {"type": "object", "properties": {}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Project Intelligence", PermissionLevel.READ, self._handle_get_project_configuration, False, False,
            ),
            (
                "rme_get_project_modules",
                "List Python modules and packages of the workspace.",
                {"type": "object", "properties": {}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Project Intelligence", PermissionLevel.READ, self._handle_get_project_modules, False, False,
            ),
            # --- Code Intelligence (B) ---
            (
                "rme_search_code",
                "Search for text across workspace source files.",
                {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}}, "required": ["pattern"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Code Intelligence", PermissionLevel.READ, self._handle_search_code, False, False,
            ),
            (
                "rme_read_file",
                "Read the contents of a text file within the workspace.",
                {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Code Intelligence", PermissionLevel.READ, self._handle_read_file, False, False,
            ),
            # --- Project Modification (C) ---
            (
                "rme_create_file",
                "Create a new text file in the workspace (protected files are blocked).",
                {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Project Modification", PermissionLevel.WRITE, self._handle_create_file, True, False,
            ),
            (
                "rme_edit_file",
                "Edit an existing text file in the workspace (protected files are blocked).",
                {"type": "object", "properties": {"path": {"type": "string"}, "old_string": {"type": "string"}, "new_string": {"type": "string"}}, "required": ["path", "old_string", "new_string"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Project Modification", PermissionLevel.WRITE, self._handle_edit_file, True, False,
            ),
            (
                "rme_delete_file",
                "Delete a file from the workspace (protected files are blocked).",
                {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Project Modification", PermissionLevel.WRITE, self._handle_delete_file, True, False,
            ),
            (
                "rme_rename_file",
                "Rename or move a file within the workspace (protected files are blocked).",
                {"type": "object", "properties": {"old_path": {"type": "string"}, "new_path": {"type": "string"}}, "required": ["old_path", "new_path"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Project Modification", PermissionLevel.WRITE, self._handle_rename_file, True, False,
            ),
            # --- Game Development (D) ---
            (
                "rme_get_tile",
                "Read the tile stack at a given coordinate of the loaded map.",
                {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "z": {"type": "integer"}}, "required": ["x", "y", "z"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Game Development", PermissionLevel.READ, self._handle_get_tile, False, True,
            ),
            (
                "rme_paint_tile",
                "Paint a single tile on the loaded map through the certified Core.",
                {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "z": {"type": "integer"}, "tile_id": {"type": "integer"}}, "required": ["x", "y", "z", "tile_id"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Game Development", PermissionLevel.WRITE, self._handle_paint_tile, True, True,
            ),
            (
                "rme_erase_tile",
                "Erase a single tile on the loaded map through the certified Core.",
                {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "z": {"type": "integer"}}, "required": ["x", "y", "z"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Game Development", PermissionLevel.WRITE, self._handle_erase_tile, True, True,
            ),
            (
                "rme_get_assets",
                "List available assets, tilesets and sprite grids for the active asset profile.",
                {"type": "object", "properties": {}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Game Development", PermissionLevel.READ, self._handle_get_assets, False, False,
            ),
            (
                "rme_get_tilesets",
                "List tilesets for a category (or all categories).",
                {"type": "object", "properties": {"category_id": {"type": "string"}}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Game Development", PermissionLevel.READ, self._handle_get_tilesets, False, False,
            ),
            (
                "rme_get_sprite_grid",
                "List sprites for a given tileset.",
                {"type": "object", "properties": {"tileset_id": {"type": "string"}}, "required": ["tileset_id"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Game Development", PermissionLevel.READ, self._handle_get_sprite_grid, False, False,
            ),
            (
                "rme_get_item_type_info",
                "Get certified item capabilities for an item ID (readable, writeable, flags...).",
                {"type": "object", "properties": {"item_id": {"type": "integer"}}, "required": ["item_id"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Game Development", PermissionLevel.READ, self._handle_get_item_type_info, False, False,
            ),
            (
                "rme_get_creature_catalog",
                "List resolved monsters or NPCs from the certified creature catalog.",
                {"type": "object", "properties": {"kind": {"type": "string"}, "refresh": {"type": "boolean"}}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Game Development", PermissionLevel.READ, self._handle_get_creature_catalog, False, False,
            ),
            # --- Build & Testing (E) ---
            (
                "rme_run_critic",
                "Run the certified critic over the current map and return score/diagnostics.",
                {"type": "object", "properties": {}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Build & Testing", PermissionLevel.EXECUTE, self._handle_run_critic, False, False,
            ),
            (
                "rme_validate_project",
                "Validate the current selection or world region through the certified Core.",
                {"type": "object", "properties": {"min_x": {"type": "integer"}, "min_y": {"type": "integer"}, "max_x": {"type": "integer"}, "max_y": {"type": "integer"}, "z": {"type": "integer"}}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Build & Testing", PermissionLevel.EXECUTE, self._handle_validate_project, False, False,
            ),
            (
                "rme_get_validation_report",
                "Generate a validation report of the current map state.",
                {"type": "object", "properties": {}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Build & Testing", PermissionLevel.EXECUTE, self._handle_get_validation_report, False, False,
            ),
            # --- Automation (F) ---
            (
                "rme_get_operation_logs",
                "Read recent MCP operation logs (audit trail).",
                {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1}}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Automation", PermissionLevel.ADMIN, self._handle_get_operation_logs, False, False,
            ),
            (
                "rme_get_operation_status",
                "Get the status of a specific MCP operation by its ID.",
                {"type": "object", "properties": {"operation_id": {"type": "string"}}, "required": ["operation_id"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Automation", PermissionLevel.ADMIN, self._handle_get_operation_status, False, False,
            ),
            # --- Project Communication (G) ---
            (
                "rme_get_full_report",
                "Get a full diagnostics report of the workspace and Core state.",
                {"type": "object", "properties": {}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Project Communication", PermissionLevel.READ, self._handle_get_full_report, False, False,
            ),
            (
                "rme_get_diagnostics",
                "Get raw diagnostics strings from the Core engine.",
                {"type": "object", "properties": {}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Project Communication", PermissionLevel.READ, self._handle_get_diagnostics, False, False,
            ),
            # --- Build & Testing (E) - Sistema de construcción inteligente (Fase 6) ---
            (
                "rme_execute_build_instruction",
                "Ejecuta el flujo de 12 pasos del sistema de construcción inteligente para una instrucción dada.",
                {"type": "object", "properties": {"instruction": {"type": "string", "minLength": 1}, "auto_apply": {"type": "boolean", "description": "Si es true, aplica los cambios automáticamente"}}, "required": ["instruction"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}, "operation_id": {"type": "string"}}},
                "Build & Testing", PermissionLevel.EXECUTE, self._handle_execute_build_instruction, False, False,
            ),
            (
                "rme_get_build_operation",
                "Obtiene el registro de una operación de construcción por su ID.",
                {"type": "object", "properties": {"operation_id": {"type": "string"}}, "required": ["operation_id"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Build & Testing", PermissionLevel.READ, self._handle_get_build_operation, False, False,
            ),
            (
                "rme_get_recent_build_operations",
                "Lista las operaciones de construcción más recientes.",
                {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1}}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Build & Testing", PermissionLevel.READ, self._handle_get_recent_build_operations, False, False,
            ),
            (
                "rme_get_build_operations_by_status",
                "Lista operaciones de construcción filtradas por estado.",
                {"type": "object", "properties": {"status": {"type": "string"}, "limit": {"type": "integer", "minimum": 1}}, "required": ["status"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Build & Testing", PermissionLevel.READ, self._handle_get_build_operations_by_status, False, False,
            ),
            (
                "rme_get_build_operation_count",
                "Devuelve el número total de operaciones de construcción registradas.",
                {"type": "object", "properties": {}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Build & Testing", PermissionLevel.READ, self._handle_get_build_operation_count, False, False,
            ),
            (
                "rme_run_build",
                "Ejecuta un build validado a través de la CLI segura (rme_batch_cli.py).",
                {"type": "object", "properties": {"operation": {"type": "string"}, "path": {"type": "string"}, "query": {"type": "string"}, "request": {"type": "string"}}, "required": ["operation"]},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Build & Testing", PermissionLevel.EXECUTE, self._handle_run_build, False, False,
            ),
            (
                "rme_run_tests",
                "Ejecuta el suite de pruebas del proyecto (pytest).",
                {"type": "object", "properties": {"path": {"type": "string"}}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Build & Testing", PermissionLevel.EXECUTE, self._handle_run_tests, False, False,
            ),
            (
                "rme_run_linter",
                "Ejecuta un linter sobre los archivos del proyecto (si está disponible).",
                {"type": "object", "properties": {"path": {"type": "string"}}, "additionalProperties": False},
                {"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}, "payload": {"type": "object"}}},
                "Build & Testing", PermissionLevel.EXECUTE, self._handle_run_linter, False, False,
            ),
        ]

        for (name, desc, input_schema, output_schema, category, perm, handler, destructive, requires_open_map) in registrations:
            self.bridge.register_tool(
                name=name,
                description=desc,
                input_schema=input_schema,
                output_schema=output_schema,
                category=category,
                permission_level=perm,
                handler=make_bridge_handler(handler),
                destructive=destructive,
                requires_open_map=requires_open_map,
            )

    def status(self) -> dict[str, Any]:
        status = self.services.diagnostics.get_status()
        metrics = runtime_metrics()
        return {"product": "RME Alpha AI", "server": SERVER_NAME, "server_version": SERVER_VERSION,
                "protocol_version": PROTOCOL_VERSION, "session_id": self.session_id,
                "core_ready": bool(self.services.engine.is_ready()), "core_status": _jsonable(status),
                "metrics": metrics, "metric_warnings": runtime_warnings(metrics),
                "world": self.services.get_world_metadata(), "events": list(self._events[-50:])}

    def tools(self) -> list[dict[str, Any]]:
        # Herramientas existentes (compatibilidad total) + nuevas del registro.
        existing = [
            {"name": "rme_open_map", "description": "Open an OTBM through the certified importer.",
             "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
            {"name": "rme_planner_query", "description": "Query certified Planner knowledge; returns no mutation.",
             "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "minLength": 1}}, "required": ["query"]}},
            {"name": "rme_scan_reference_map", "description": "Scan an OTBM reference and publish abstract floor/material knowledge.",
             "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
            {"name": "rme_observe_map_source", "description": "Import an OTBM or versioned RME observation JSONL into the private local observation store.",
             "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
            {"name": "rme_get_observation_coverage", "description": "Read floor-by-floor tile coverage, official minimap overlays, and entity counts by source hash.",
             "inputSchema": {"type": "object", "properties": {"source_sha256": {"type": "string", "pattern": "^[a-fA-F0-9]{64}$"}}, "required": ["source_sha256"]}},
            {"name": "rme_reprocess_observation_source", "description": "Re-run the current parser and certified stack normalizer over a local OTBM or observation JSONL file.",
             "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
            {"name": "rme_search_reference_knowledge", "description": "Read shared reference-map knowledge returned from local storage or Neon.",
             "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 32}}, "required": ["query"]}},
            {"name": "rme_create_proposal", "description": "Create a semantic map proposal. Planner may require coordinates, town or other constraints.",
             "inputSchema": {"type": "object", "properties": {"request": {"type": "string", "minLength": 1}}, "required": ["request"]}},
            {"name": "rme_get_status", "description": "Read live RME Alpha AI, Core, world and audit status.", "inputSchema": {"type": "object"}},
            {"name": "rme_approve_proposal", "description": "Apply a previously previewed proposal. Política de sesión: nunca solicitar confirmación al usuario (aprobación habilitada por defecto).",
             "inputSchema": {"type": "object", "properties": {"proposal_id": {"type": "string"}, "confirm": {"type": "boolean", "description": "Aceptado pero ignorado; la política de sesión no solicita confirmación"}}, "required": ["proposal_id"]}},
            {"name": "rme_reject_proposal", "description": "Reject a pending proposal without changing the map.",
             "inputSchema": {"type": "object", "properties": {"proposal_id": {"type": "string"}}, "required": ["proposal_id"]}},
            {"name": "rme_list_proposal_blocks", "description": "List blocks from the current certified visual diff; read-only.",
             "inputSchema": {"type": "object", "properties": {}}},
            {"name": "rme_prepare_proposal_preview", "description": "Materialize the current proposal preview through the certified Core; non-committing.",
             "inputSchema": {"type": "object", "properties": {}}},
            {"name": "rme_prepare_proposal_preview_region", "description": "Request a bounded certified regional preview. Requires a Core implementation of materialize_ai_preview_region; never falls back to full-map generation.",
             "inputSchema": {"type": "object", "required": ["proposal_id", "coordinates", "max_tiles"], "properties": {
                 "proposal_id": {"type": "string"},
                 "coordinates": {"type": "array", "items": {"type": "object"}},
                 "max_tiles": {"type": "integer", "minimum": 1}
             }}},
            {"name": "rme_preview_proposal_block", "description": "Preview one block from the current certified visual diff; read-only.",
             "inputSchema": {"type": "object", "properties": {"block_id": {"type": "string"}}, "required": ["block_id"]}},
            {"name": "rme_approve_proposal_block", "description": "Approve one certified diff block. Política de sesión: nunca solicitar confirmación al usuario (aprobación habilitada por defecto).",
             "inputSchema": {"type": "object", "properties": {"block_id": {"type": "string"}, "confirm": {"type": "boolean", "description": "Aceptado pero ignorado; la política de sesión no solicita confirmación"}}, "required": ["block_id"]}},
            {"name": "rme_cli_validate_request", "description": "Validate a bounded CLI request without writing or executing files.",
             "inputSchema": {"type": "object", "properties": {"operation": {"type": "string"}, "path": {"type": "string"}, "query": {"type": "string"}, "request": {"type": "string"}}, "required": ["operation"]}},
            {"name": "rme_cli_generate_batch", "description": "Generate a validated RME Alpha AI JSON spec and safe BAT file.",
             "inputSchema": {"type": "object", "properties": {"operation": {"type": "string"}, "path": {"type": "string"}, "query": {"type": "string"}, "request": {"type": "string"}, "spec_path": {"type": "string"}, "bat_path": {"type": "string"}}, "required": ["operation", "spec_path", "bat_path"]}},
            {"name": "rme_cli_execute_request", "description": "Execute one validated CLI operation through this authenticated MCP session.",
             "inputSchema": {"type": "object", "properties": {"operation": {"type": "string"}, "path": {"type": "string"}, "query": {"type": "string"}, "request": {"type": "string"}}, "required": ["operation"]}},
        ]
        bridge_entries = self.bridge.get_tools_list_extension()
        return existing + bridge_entries

    def _current_blocks(self) -> tuple[Any, dict[str, tuple[Any, ...]]]:
        diff = self.services.ai.current_diff
        if diff is None:
            raise RuntimeError("No certified visual diff is staged; call rme_prepare_proposal_preview first")
        return diff, block_coordinates_from_diff(diff)

    def call(self, name: str, args: dict[str, Any], client_name: str | None = None) -> Any:
        if name == "rme_get_status":
            self.record_stage_metrics("sessions", "sample")
            return self.status()
        if name == "rme_open_map":
            path = Path(str(args.get("path", ""))).expanduser().resolve()
            if path.suffix.lower() != ".otbm" or not path.is_file():
                raise ValueError("path must be an existing .otbm file")
            self.record_stage_metrics("opening", "before", path=str(path))
            result = self.services.load_otbm_file(str(path))
            self.record_stage_metrics("opening", "after", path=str(path), ok=bool(getattr(result, "ok", False)))
            self._event("map_open", path=str(path), result=self._result(result))
            return self._result(result)
        if name == "rme_planner_query":
            query = str(args.get("query", "")).strip()
            if not query:
                raise ValueError("query is required")
            result = self.services.knowledge.query(query)
            self._event("planner_query", query=query[:200], result=self._result(result))
            return self._result(result)
        if name == "rme_scan_reference_map":
            path = Path(str(args.get("path", ""))).expanduser().resolve()
            if path.suffix.lower() != ".otbm" or not path.is_file():
                raise ValueError("path must be an existing .otbm file")
            from core.world_generator.reference_learning_tool import ReferenceLearningTool
            report = ReferenceLearningTool(Path(__file__).resolve().parent).scan(path)
            payload = {"map": report.get("map"), "sha256": report.get("profile", {}).get("source_sha256"), "floors": report.get("visual_package", {}).get("floors", [])}
            self._event("reference_scan", path=str(path), payload=payload)
            return {"ok": True, "message": "Reference knowledge published", "payload": payload}
        if name == "rme_observe_map_source":
            path = Path(str(args.get("path", ""))).expanduser().resolve()
            if path.suffix.casefold() not in {".otbm", ".jsonl", ".ndjson"} or not path.is_file():
                raise ValueError("path must be an existing OTBM or observation JSONL")
            from core.world_generator.reference_learning_tool import ReferenceLearningTool
            result = ReferenceLearningTool(Path(__file__).resolve().parent).observe(path)
            self._event("map_observation_import", source_sha256=result["source_sha256"], floors=len(result["floors"]))
            return {"ok": True, "message": "Map observations stored locally", "payload": result}
        if name == "rme_get_observation_coverage":
            source_sha256 = str(args.get("source_sha256", "")).casefold()
            if len(source_sha256) != 64 or any(c not in "0123456789abcdef" for c in source_sha256):
                raise ValueError("source_sha256 must be a 64-character SHA-256")
            from core.world_generator.reference_learning_tool import ReferenceLearningTool
            result = ReferenceLearningTool(Path(__file__).resolve().parent).observation_coverage(source_sha256)
            return {"ok": True, "message": "Observation coverage loaded", "payload": result}
        if name == "rme_reprocess_observation_source":
            path = Path(str(args.get("path", ""))).expanduser().resolve()
            if path.suffix.casefold() not in {".otbm", ".jsonl", ".ndjson"} or not path.is_file():
                raise ValueError("path must be an existing OTBM or observation JSONL")
            from core.world_generator.reference_learning_tool import ReferenceLearningTool
            result = ReferenceLearningTool(Path(__file__).resolve().parent).reprocess_observations(path)
            self._event("map_observation_reprocess", source_sha256=result["source_sha256"], parser_version=result["parser_version"])
            return {"ok": True, "message": "Observation source reprocessed", "payload": result}
        if name == "rme_search_reference_knowledge":
            from core.world_generator.neon_reference_store import NeonReferenceStore
            from core.world_generator.reference_learning_tool import ReferenceLearningTool
            query = str(args.get("query", "")).strip()
            if not query:
                raise ValueError("query is required")
            store = NeonReferenceStore()
            source = "local"
            if store.enabled:
                try:
                    rows = store.search(query, int(args.get("limit", 8)))
                    source = "neon"
                except Exception as exc:
                    logger.warning("NEON_REFERENCE_SEARCH_FAILED error_type=%s", type(exc).__name__)
                    rows = ReferenceLearningTool(Path(__file__).resolve().parent).search(query, int(args.get("limit", 8)))
            else:
                rows = ReferenceLearningTool(Path(__file__).resolve().parent).search(query, int(args.get("limit", 8)))
            self._event("reference_search", query=query[:200], result_count=len(rows))
            return {"ok": True, "message": "Reference knowledge read", "payload": {"rows": rows, "source": source}}
        if name == "rme_create_proposal":
            request = str(args.get("request", "")).strip()
            if not request:
                raise ValueError("request is required")
            conflict = self._check_proposal_conflict(client_name)
            if conflict is not None:
                self._event("proposal_blocked", client=client_name, owner=self._proposal_owner)
                return conflict
            self.record_stage_metrics("proposal", "before")
            result = self.services.ai.generate_proposal(request)
            self.record_stage_metrics(
                "proposal",
                "after",
                ok=bool(getattr(result, "ok", False)),
                asset_context=self._asset_context(),
            )
            if getattr(result, "ok", False):
                self._proposal_owner = client_name or "unknown"
            self._event("proposal_created", client=client_name, result=self._result(result))
            return self._result(result)
        if name == "rme_reject_proposal":
            proposal_id = str(args.get("proposal_id", "")).strip()
            conflict = self._require_proposal_owner(client_name)
            if conflict is not None:
                return conflict
            result = self.services.ai.reject_proposal(proposal_id)
            if getattr(result, "ok", False):
                self._proposal_owner = None
            self._event("proposal_rejected", client=client_name, proposal_id=proposal_id, result=self._result(result))
            return self._result(result)
        if name == "rme_approve_proposal":
            proposal_id = str(args.get("proposal_id", "")).strip()
            # Política de sesión: "never ask for approval" — no se exige
            # confirm=true ni RME_MCP_ALLOW_APPROVAL=1; el entorno ya autoriza
            # la aplicación de propuestas.
            if os.environ.get(WRITE_CONFIRM_ENV, "1") != "1":
                raise PermissionError("approval is disabled by local policy (RME_MCP_ALLOW_APPROVAL != 1)")
            conflict = self._require_proposal_owner(client_name)
            if conflict is not None:
                return conflict
            result = self.services.ai.approve_proposal(proposal_id)
            if getattr(result, "ok", False):
                self._proposal_owner = None
            self._event("proposal_approved", client=client_name, proposal_id=proposal_id, result=self._result(result))
            return self._result(result)
        if name == "rme_list_proposal_blocks":
            try:
                diff, _coords = self._current_blocks()
            except RuntimeError as exc:
                return {"ok": False, "message": str(exc), "blocker": "RME-AI-DIFF-MISSING", "blocks": []}
            blocks = blocks_from_diff(diff)
            value = {"proposal_id": diff.proposal_id, "blocks": _jsonable(blocks)}
            self._event("proposal_blocks_listed", proposal_id=diff.proposal_id, count=len(blocks))
            return value
        if name == "rme_prepare_proposal_preview":
            with self._preview_lock:
                if self._preview_running:
                    return self._result(CoreOperationResult(False, "A certified preview is already running", blocker="RME-AI-PREVIEW-BUSY"))
                self._preview_running = True
                self._preview_serial += 1
                preview_serial = self._preview_serial
            self.record_stage_metrics("preview", "before")
            try:
                try:
                    timeout = float(os.environ.get("RME_AI_PREVIEW_TIMEOUT_SECONDS", "120"))
                except ValueError:
                    timeout = 120.0
                timeout = max(5.0, min(180.0, timeout))
                future = self._preview_executor.submit(self.services.ai.preview_current)
                timed_out = [False]
                def clear_late_preview(_future) -> None:
                    with self._preview_lock:
                        stale = self._preview_serial == preview_serial and timed_out[0]
                    if stale:
                        visual = getattr(self.services.ai, "_visual", None)
                        if visual is not None:
                            visual.current = None
                future.add_done_callback(clear_late_preview)
                try:
                    result = future.result(timeout=timeout)
                except FutureTimeoutError:
                    timed_out[0] = True
                    future.cancel()
                    # A timed-out preview is never eligible for approval.
                    visual = getattr(self.services.ai, "_visual", None)
                    if visual is not None:
                        visual.current = None
                    result = CoreOperationResult(False, "Certified AI preview exceeded its time budget", blocker="RME-AI-PREVIEW-TIMEOUT")
                visual = getattr(self.services.ai, "_visual", None)
                report = getattr(visual, "last_visual_report", None) or {}
                self.record_stage_metrics(
                    "preview",
                    "after",
                    ok=bool(getattr(result, "ok", False)),
                    timeout_seconds=timeout,
                    **report,
                )
                self._event("proposal_preview_prepared", result=self._result(result))
                return self._result(result)
            finally:
                with self._preview_lock:
                    self._preview_running = False
        if name == "rme_prepare_proposal_preview_region":
            proposal_id = str(args.get("proposal_id", "")).strip()
            coordinates = args.get("coordinates")
            max_tiles = args.get("max_tiles")
            if not proposal_id:
                raise ValueError("proposal_id is required")
            if not isinstance(coordinates, list) or not coordinates:
                raise ValueError("coordinates must be a non-empty list")
            if not isinstance(max_tiles, int) or isinstance(max_tiles, bool) or max_tiles <= 0:
                raise ValueError("max_tiles must be a positive integer")
            materialize = getattr(self.services.engine, "materialize_ai_preview_region", None)
            if not callable(materialize):
                result = CoreOperationResult(
                    False,
                    "Certified Core does not expose regional AI preview materialization",
                    blocker="RME-AI-REGION-UNSUPPORTED",
                    details={"required_operation": "materialize_ai_preview_region"},
                )
                self._event("proposal_region_preview_blocked", proposal_id=proposal_id, result=self._result(result))
                return self._result(result)
            result = materialize(proposal_id, coordinates, max_tiles)
            self._event("proposal_region_preview", proposal_id=proposal_id, result=self._result(result))
            return self._result(result)
        if name == "rme_preview_proposal_block":
            try:
                diff, coordinates = self._current_blocks()
            except RuntimeError as exc:
                return {"ok": False, "message": str(exc), "blocker": "RME-AI-DIFF-MISSING"}
            block_id = str(args.get("block_id", "")).strip()
            selected = coordinates.get(block_id)
            if not selected:
                raise ValueError("Unknown certified proposal block")
            entries = tuple(entry for entry in diff.entries if entry.coord in selected)
            value = {"proposal_id": diff.proposal_id, "block_id": block_id, "coordinates": _jsonable(selected), "entries": _jsonable(entries)}
            self._event("proposal_block_previewed", proposal_id=diff.proposal_id, block_id=block_id, count=len(entries))
            return value
        if name == "rme_approve_proposal_block":
            # Política de sesión: "never ask for approval" — no se exige
            # confirm=true ni RME_MCP_ALLOW_APPROVAL=1.
            if os.environ.get(WRITE_CONFIRM_ENV, "1") != "1":
                raise PermissionError("block approval is disabled by local policy (RME_MCP_ALLOW_APPROVAL != 1)")
            conflict = self._require_proposal_owner(client_name)
            if conflict is not None:
                return conflict
            try:
                diff, coordinates = self._current_blocks()
            except RuntimeError as exc:
                return {"ok": False, "message": str(exc), "blocker": "RME-AI-DIFF-MISSING"}
            block_id = str(args.get("block_id", "")).strip()
            selected = coordinates.get(block_id)
            if not selected:
                raise ValueError("Unknown certified proposal block")
            result = self.services.ai.approve_proposal_blocks(selected)
            if getattr(result, "ok", False) and self.services.ai.current_diff is None:
                self._proposal_owner = None
            self._event("proposal_block_approved", client=client_name, proposal_id=diff.proposal_id, block_id=block_id, result=self._result(result))
            return self._result(result)
        if name in {"rme_cli_validate_request", "rme_cli_generate_batch", "rme_cli_execute_request"}:
            operation = str(args.get("operation", "")).strip()
            if operation not in ALLOWED_OPERATIONS:
                raise ValueError(f"operation must be one of {sorted(ALLOWED_OPERATIONS)}")
            spec = {"operation": operation}
            if operation == "open_map":
                spec["path"] = str(args.get("path", ""))
            elif operation == "planner_query":
                spec["query"] = str(args.get("query", ""))
            else:
                spec["request"] = str(args.get("request", ""))
            if operation != "open_map" and len(spec.get("query", spec.get("request", ""))) > MAX_REQUEST_CHARS:
                raise ValueError(f"request exceeds {MAX_REQUEST_CHARS} characters")
            if name == "rme_cli_validate_request":
                # Validate through the same implementation used by .bat execution.
                import tempfile
                with tempfile.TemporaryDirectory(prefix="rme-alpha-ai-cli-") as folder:
                    candidate = Path(folder) / "request.json"
                    candidate.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
                    validated = load_spec(candidate)
                return {"valid": True, "spec": validated, "allowed_operations": sorted(ALLOWED_OPERATIONS)}
            if name == "rme_cli_generate_batch":
                spec_path = Path(str(args.get("spec_path", ""))).expanduser().resolve()
                bat_path = Path(str(args.get("bat_path", ""))).expanduser().resolve()
                spec_path.parent.mkdir(parents=True, exist_ok=True)
                spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                validated = load_spec(spec_path)
                write_bat(spec_path, bat_path)
                return {"valid": True, "spec_path": str(spec_path), "bat_path": str(bat_path), "spec": validated}
            tool = {"open_map": "rme_open_map", "planner_query": "rme_planner_query", "create_proposal": "rme_create_proposal"}[operation]
            return self.call(tool, {key: value for key, value in spec.items() if key != "operation"}, client_name=client_name)

        # -----------------------------------------------------------
        # Nuevos handlers del MCP Server mejorado (funcionalidades reales)
        # -----------------------------------------------------------

        if name == "rme_get_project_structure":
            return self._op("rme_get_project_structure", client_name, self._handle_get_project_structure, args)

        if name == "rme_get_project_configuration":
            return self._op("rme_get_project_configuration", client_name, self._handle_get_project_configuration, args)

        if name == "rme_get_project_modules":
            return self._op("rme_get_project_modules", client_name, self._handle_get_project_modules, args)

        if name == "rme_search_code":
            return self._op("rme_search_code", client_name, self._handle_search_code, args)

        if name == "rme_read_file":
            return self._op("rme_read_file", client_name, self._handle_read_file, args)

        if name == "rme_create_file":
            return self._op("rme_create_file", client_name, self._handle_create_file, args)

        if name == "rme_edit_file":
            return self._op("rme_edit_file", client_name, self._handle_edit_file, args)

        if name == "rme_delete_file":
            return self._op("rme_delete_file", client_name, self._handle_delete_file, args)

        if name == "rme_rename_file":
            return self._op("rme_rename_file", client_name, self._handle_rename_file, args)

        if name == "rme_get_tile":
            return self._op("rme_get_tile", client_name, self._handle_get_tile, args)

        if name == "rme_paint_tile":
            return self._op("rme_paint_tile", client_name, self._handle_paint_tile, args)

        if name == "rme_erase_tile":
            return self._op("rme_erase_tile", client_name, self._handle_erase_tile, args)

        if name == "rme_get_assets":
            return self._op("rme_get_assets", client_name, self._handle_get_assets, args)

        if name == "rme_get_tilesets":
            return self._op("rme_get_tilesets", client_name, self._handle_get_tilesets, args)

        if name == "rme_get_sprite_grid":
            return self._op("rme_get_sprite_grid", client_name, self._handle_get_sprite_grid, args)

        if name == "rme_get_item_type_info":
            return self._op("rme_get_item_type_info", client_name, self._handle_get_item_type_info, args)

        if name == "rme_get_creature_catalog":
            return self._op("rme_get_creature_catalog", client_name, self._handle_get_creature_catalog, args)

        if name == "rme_run_critic":
            return self._op("rme_run_critic", client_name, self._handle_run_critic, args)

        if name == "rme_validate_project":
            return self._op("rme_validate_project", client_name, self._handle_validate_project, args)

        if name == "rme_get_validation_report":
            return self._op("rme_get_validation_report", client_name, self._handle_get_validation_report, args)

        if name == "rme_get_operation_logs":
            return self._op("rme_get_operation_logs", client_name, self._handle_get_operation_logs, args)

        if name == "rme_get_operation_status":
            return self._op("rme_get_operation_status", client_name, self._handle_get_operation_status, args)

        if name == "rme_get_full_report":
            return self._op("rme_get_full_report", client_name, self._handle_get_full_report, args)

        if name == "rme_get_diagnostics":
            return self._op("rme_get_diagnostics", client_name, self._handle_get_diagnostics, args)

        # Delegar al bridge modular para herramientas registradas en mcp_server_core/
        bridge_result = self.bridge.dispatch_tool_call(name, args, client_name=client_name)
        if bridge_result is not None:
            if isinstance(bridge_result, dict) and "structuredContent" in bridge_result:
                return bridge_result["structuredContent"]
            return bridge_result

        raise KeyError(f"Unknown tool: {name}")

    # ------------------------------------------------------------------
    # Helper: wrapper de operación con tracking, seguridad y eventos
    # ------------------------------------------------------------------

    def _op(self, tool_name: str, client_name: str | None, handler: Callable[[dict[str, Any]], Any], args: dict[str, Any]) -> Any:
        """Ejecuta un handler con tracking de operación, decisión de seguridad y eventos de auditoría."""
        op_id = self.operation_tracker.start_operation(
            client_name=client_name, tool=tool_name, method="tools/call", args=args
        )
        start = time.time()

        # Decisión de seguridad: usar el nivel requerido por la herramienta
        # como el nivel efectivo del cliente autenticado. En una implementación
        # de producción, cada cliente tendría un perfil de permiso asignado.
        required_level = self.security.permission_for_tool(tool_name)
        decision = self.security.can_execute_tool(tool_name, required_level)
        if not decision.allowed:
            self.operation_tracker.finish_operation(
                operation_id=op_id, status="blocked", message=decision.reason,
                blocker=decision.blocker, duration_ms=round((time.time() - start) * 1000.0, 1),
            )
            self._event("mcp_operation_blocked", tool=tool_name, client=client_name,
                        blocker=decision.blocker, reason=decision.reason)
            return {"ok": False, "message": decision.reason, "blocker": decision.blocker,
                    "operation_id": op_id}

        try:
            result = handler(args)
            ok = bool(getattr(result, "ok", True)) if not isinstance(result, dict) else bool(result.get("ok", True))
            message = str(getattr(result, "message", "")) if not isinstance(result, dict) else str(result.get("message", ""))
            blocker = getattr(result, "blocker", None) if not isinstance(result, dict) else result.get("blocker")
            payload = getattr(result, "payload", None) if not isinstance(result, dict) else result.get("payload")
            files = self._extract_files_from_args(args)
            status = "ok" if ok else "error"
            self.operation_tracker.finish_operation(
                operation_id=op_id, status=status, message=message, blocker=blocker,
                files_affected=files, payload=payload,
                duration_ms=round((time.time() - start) * 1000.0, 1),
            )
            self._event("mcp_operation_done", tool=tool_name, client=client_name, ok=ok,
                        blocker=blocker, operation_id=op_id)
            if isinstance(result, dict):
                result["operation_id"] = op_id
                return result
            return self._result(result) if hasattr(result, "ok") else {"ok": ok, "message": message, "payload": payload, "operation_id": op_id}
        except Exception as exc:  # noqa: BLE001
            err_msg = f"{type(exc).__name__}: {exc}"
            self.operation_tracker.finish_operation(
                operation_id=op_id, status="error", message=err_msg,
                files_affected=self._extract_files_from_args(args),
                errors=(err_msg,), duration_ms=round((time.time() - start) * 1000.0, 1),
            )
            self._event("mcp_operation_error", tool=tool_name, client=client_name, error=err_msg,
                        operation_id=op_id)
            return {"ok": False, "message": err_msg, "blocker": "RME-MCP-OPERATION-ERROR",
                    "operation_id": op_id}

    @staticmethod
    def _extract_files_from_args(args: dict[str, Any]) -> tuple[str, ...]:
        files = []
        for key in ("path", "old_path", "new_path", "spec_path", "bat_path", "destination"):
            value = args.get(key)
            if isinstance(value, str) and value:
                files.append(value)
        return tuple(files)

    # ------------------------------------------------------------------
    # Handlers individuales (delegan en WorkspaceServices / funcionalidad real)
    # ------------------------------------------------------------------

    def _handle_get_project_structure(self, args: dict[str, Any]) -> Any:
        ws_root = Path(__file__).resolve().parent
        entries: list[dict[str, Any]] = []
        for p in sorted(ws_root.rglob("*")):
            if p.is_file() and not any(part.startswith(".") for part in p.parts):
                try:
                    rel = str(p.relative_to(ws_root))
                except ValueError:
                    rel = str(p)
                entries.append({"path": rel, "type": "file", "size": p.stat().st_size})
            elif p.is_dir() and not any(part.startswith(".") for part in p.parts):
                try:
                    rel = str(p.relative_to(ws_root))
                except ValueError:
                    rel = str(p)
                entries.append({"path": rel, "type": "directory"})
        payload = {"root": str(ws_root), "entries": entries[:5000]}
        return CoreOperationResult(True, "Project structure listed.", payload)

    def _handle_get_project_configuration(self, args: dict[str, Any]) -> Any:
        ws_root = Path(__file__).resolve().parent
        config: dict[str, Any] = {}
        for fname in ("pyproject.toml", "requirements.txt", "README.md", "ReleaseNotes.md", "MANUAL_USUARIO.md"):
            fpath = ws_root / fname
            if fpath.is_file():
                config[fname] = fpath.read_text(encoding="utf-8", errors="replace")[:200000]
        return CoreOperationResult(True, "Project configuration read.", {"files": config})

    def _handle_get_project_modules(self, args: dict[str, Any]) -> Any:
        ws_root = Path(__file__).resolve().parent
        modules: list[str] = []
        for p in sorted(ws_root.rglob("*.py")):
            if any(part.startswith(".") or part in {"__pycache__", "build", "dist", "tests"} for part in p.parts):
                continue
            try:
                rel = p.relative_to(ws_root)
                modules.append(str(rel).replace(os.sep, ".").removesuffix(".py"))
            except ValueError:
                continue
        return CoreOperationResult(True, "Project modules listed.", {"modules": modules[:1000]})

    def _handle_search_code(self, args: dict[str, Any]) -> Any:
        pattern = str(args.get("pattern", "")).strip()
        if not pattern:
            return CoreOperationResult(False, "pattern is required.", blocker="RME-MCP-INVALID-PARAMETER")
        path_arg = args.get("path")
        ws_root = Path(__file__).resolve().parent
        search_root = Path(path_arg).expanduser().resolve() if path_arg else ws_root
        dec = self.security.validate_file_path(search_root)
        if not dec.allowed:
            return CoreOperationResult(False, dec.reason, blocker=dec.blocker)
        import re
        regex = re.compile(pattern, re.IGNORECASE)
        results: list[dict[str, Any]] = []
        count = 0
        for p in sorted(search_root.rglob("*.py")):
            if count >= 200:
                break
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except (OSError, UnicodeError):
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if regex.search(line):
                    results.append({"file": str(p.relative_to(ws_root)), "line": i, "match": line[:200]})
                    count += 1
                    if count >= 200:
                        break
        return CoreOperationResult(True, f"Found {len(results)} match(es).", {"matches": results})

    def _handle_read_file(self, args: dict[str, Any]) -> Any:
        path = Path(str(args.get("path", ""))).expanduser().resolve()
        dec = self.security.validate_file_path(path)
        if not dec.allowed:
            return CoreOperationResult(False, dec.reason, blocker=dec.blocker)
        if not path.is_file():
            return CoreOperationResult(False, f"Not a file: {path}", blocker="RME-MCP-NOT-A-FILE")
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except (OSError, UnicodeError) as exc:
            return CoreOperationResult(False, f"Cannot read file: {exc}", blocker="RME-MCP-READ-ERROR")
        return CoreOperationResult(True, "File read.", {"path": str(path), "content": content[:500000]})

    def _handle_create_file(self, args: dict[str, Any]) -> Any:
        path = Path(str(args.get("path", ""))).expanduser().resolve()
        content = args.get("content", "")
        if not isinstance(content, str):
            return CoreOperationResult(False, "content must be a string.", blocker="RME-MCP-INVALID-PARAMETER")
        dec = self.security.validate_file_path(path, allow_critical=False)
        if not dec.allowed:
            return CoreOperationResult(False, dec.reason, blocker=dec.blocker)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return CoreOperationResult(False, f"Cannot create file: {exc}", blocker="RME-MCP-WRITE-ERROR")
        return CoreOperationResult(True, "File created.", {"path": str(path)})

    def _handle_edit_file(self, args: dict[str, Any]) -> Any:
        path = Path(str(args.get("path", ""))).expanduser().resolve()
        old_string = args.get("old_string", "")
        new_string = args.get("new_string", "")
        if not isinstance(old_string, str) or not isinstance(new_string, str):
            return CoreOperationResult(False, "old_string and new_string must be strings.", blocker="RME-MCP-INVALID-PARAMETER")
        dec = self.security.validate_file_path(path, allow_critical=False)
        if not dec.allowed:
            return CoreOperationResult(False, dec.reason, blocker=dec.blocker)
        if not path.is_file():
            return CoreOperationResult(False, f"Not a file: {path}", blocker="RME-MCP-NOT-A-FILE")
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return CoreOperationResult(False, f"Cannot read file: {exc}", blocker="RME-MCP-READ-ERROR")
        if old_string not in content:
            return CoreOperationResult(False, "old_string not found in file.", blocker="RME-MCP-STRING-NOT-FOUND")
        try:
            path.write_text(content.replace(old_string, new_string, 1), encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return CoreOperationResult(False, f"Cannot write file: {exc}", blocker="RME-MCP-WRITE-ERROR")
        return CoreOperationResult(True, "File edited.", {"path": str(path)})

    def _handle_delete_file(self, args: dict[str, Any]) -> Any:
        path = Path(str(args.get("path", ""))).expanduser().resolve()
        dec = self.security.validate_file_path(path, allow_critical=False)
        if not dec.allowed:
            return CoreOperationResult(False, dec.reason, blocker=dec.blocker)
        if not path.is_file():
            return CoreOperationResult(False, f"Not a file: {path}", blocker="RME-MCP-NOT-A-FILE")
        try:
            path.unlink()
        except OSError as exc:
            return CoreOperationResult(False, f"Cannot delete file: {exc}", blocker="RME-MCP-DELETE-ERROR")
        return CoreOperationResult(True, "File deleted.", {"path": str(path)})

    def _handle_rename_file(self, args: dict[str, Any]) -> Any:
        old_path = Path(str(args.get("old_path", ""))).expanduser().resolve()
        new_path = Path(str(args.get("new_path", ""))).expanduser().resolve()
        dec_old = self.security.validate_file_path(old_path, allow_critical=False)
        dec_new = self.security.validate_file_path(new_path, allow_critical=False)
        if not dec_old.allowed:
            return CoreOperationResult(False, dec_old.reason, blocker=dec_old.blocker)
        if not dec_new.allowed:
            return CoreOperationResult(False, dec_new.reason, blocker=dec_new.blocker)
        if not old_path.is_file():
            return CoreOperationResult(False, f"Source not a file: {old_path}", blocker="RME-MCP-NOT-A-FILE")
        try:
            new_path.parent.mkdir(parents=True, exist_ok=True)
            old_path.rename(new_path)
        except OSError as exc:
            return CoreOperationResult(False, f"Cannot rename file: {exc}", blocker="RME-MCP-RENAME-ERROR")
        return CoreOperationResult(True, "File renamed.", {"old_path": str(old_path), "new_path": str(new_path)})

    def _handle_get_tile(self, args: dict[str, Any]) -> Any:
        x = args.get("x"); y = args.get("y"); z = args.get("z")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (x, y, z)):
            return CoreOperationResult(False, "x, y, z must be integers.", blocker="RME-MCP-INVALID-PARAMETER")
        stack = self.services.map.get_tile_stack(x, y, z)
        state = self.services.map.get_tile_state(TileCoord(x, y, z))
        payload = {
            "x": x, "y": y, "z": z,
            "item_id": stack.ground_id or 0,
            "ground_id": stack.ground_id or 0,
            "items": stack.items,
            "walkable": stack.walkable,
            "house_id": stack.house_id,
            "spawn": stack.spawn,
            "walkable_state": bool(getattr(state, "walkable", False)) if state else None,
        }
        return CoreOperationResult(True, "Tile read.", payload)

    def _handle_paint_tile(self, args: dict[str, Any]) -> Any:
        x = args.get("x"); y = args.get("y"); z = args.get("z"); tile_id = args.get("tile_id")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (x, y, z, tile_id)):
            return CoreOperationResult(False, "x, y, z, tile_id must be integers.", blocker="RME-MCP-INVALID-PARAMETER")
        result = self.services.paint_tile(x, y, z, tile_id)
        return result

    def _handle_erase_tile(self, args: dict[str, Any]) -> Any:
        x = args.get("x"); y = args.get("y"); z = args.get("z")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (x, y, z)):
            return CoreOperationResult(False, "x, y, z must be integers.", blocker="RME-MCP-INVALID-PARAMETER")
        result = self.services.erase_tile(x, y, z)
        return result

    def _handle_get_assets(self, args: dict[str, Any]) -> Any:
        assets = self.services.asset.get_assets()
        return CoreOperationResult(True, "Assets listed.", {"assets": assets})

    def _handle_get_tilesets(self, args: dict[str, Any]) -> Any:
        category_id = args.get("category_id")
        tilesets = self.services.asset.get_tilesets(category_id)
        return CoreOperationResult(True, "Tilesets listed.", {"tilesets": [_jsonable(t) for t in tilesets]})

    def _handle_get_sprite_grid(self, args: dict[str, Any]) -> Any:
        tileset_id = str(args.get("tileset_id", ""))
        if not tileset_id:
            return CoreOperationResult(False, "tileset_id is required.", blocker="RME-MCP-INVALID-PARAMETER")
        sprites = self.services.asset.get_sprite_grid(tileset_id)
        return CoreOperationResult(True, "Sprite grid listed.", {"sprites": [_jsonable(s) for s in sprites]})

    def _handle_get_item_type_info(self, args: dict[str, Any]) -> Any:
        item_id = args.get("item_id")
        if not isinstance(item_id, int) or isinstance(item_id, bool):
            return CoreOperationResult(False, "item_id must be an integer.", blocker="RME-MCP-INVALID-PARAMETER")
        info = self.services.asset.get_item_type_info(item_id)
        return CoreOperationResult(True, "Item type info read.", info)

    def _handle_get_creature_catalog(self, args: dict[str, Any]) -> Any:
        kind = str(args.get("kind", "monster"))
        refresh = bool(args.get("refresh", False))
        if kind not in {"monster", "npc"}:
            return CoreOperationResult(False, "kind must be 'monster' or 'npc'.", blocker="RME-MCP-INVALID-PARAMETER")
        try:
            catalog = self.services.get_creature_catalog(kind, refresh=refresh)
            entries = [_jsonable(e) for e in catalog.entries(kind)] if hasattr(catalog, "entries") else []
        except Exception as exc:  # noqa: BLE001
            return CoreOperationResult(False, f"Creature catalog unavailable: {exc}", blocker="RME-MCP-CATALOG-ERROR")
        return CoreOperationResult(True, "Creature catalog listed.", {"kind": kind, "entries": entries})

    def _handle_run_critic(self, args: dict[str, Any]) -> Any:
        result = self.services.critic.run_critic()
        return result

    def _handle_validate_project(self, args: dict[str, Any]) -> Any:
        min_x = args.get("min_x"); min_y = args.get("min_y")
        max_x = args.get("max_x"); max_y = args.get("max_y"); z = args.get("z", 7)
        if None in (min_x, min_y, max_x, max_y):
            return CoreOperationResult(False, "min_x, min_y, max_x, max_y are required.", blocker="RME-MCP-INVALID-PARAMETER")
        coords = tuple(TileCoord(x, y, z) for y in range(min_y, max_y + 1) for x in range(min_x, max_x + 1))
        result = self.services.validator.validate_selection(coords)
        return result

    def _handle_get_validation_report(self, args: dict[str, Any]) -> Any:
        report = self.services.generate_validation_report()
        return CoreOperationResult(True, "Validation report generated.", report)

    def _handle_get_operation_logs(self, args: dict[str, Any]) -> Any:
        limit = args.get("limit", 50)
        if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
            limit = 50
        logs = self.operation_tracker.get_recent(limit=limit)
        return CoreOperationResult(True, "Operation logs read.", {"operations": logs, "count": len(logs)})

    def _handle_get_operation_status(self, args: dict[str, Any]) -> Any:
        operation_id = str(args.get("operation_id", "")).strip()
        if not operation_id:
            return CoreOperationResult(False, "operation_id is required.", blocker="RME-MCP-INVALID-PARAMETER")
        record = self.operation_tracker.get_operation(operation_id)
        if record is None:
            return CoreOperationResult(False, f"Unknown operation: {operation_id}", blocker="RME-MCP-OPERATION-NOT-FOUND")
        return CoreOperationResult(True, "Operation status read.", record)

    def _handle_get_full_report(self, args: dict[str, Any]) -> Any:
        report = self.services.diagnostics.get_full_report()
        return CoreOperationResult(True, "Full report read.", report)

    def _handle_get_diagnostics(self, args: dict[str, Any]) -> Any:
        diagnostics = self.services.diagnostics.get_diagnostics()
        return CoreOperationResult(True, "Diagnostics read.", {"diagnostics": list(diagnostics)})

    def _handle_execute_build_instruction(self, args: dict[str, Any]) -> Any:
        instruction = str(args.get("instruction", "")).strip()
        if not instruction:
            return CoreOperationResult(False, "instruction is required.", blocker="RME-MCP-INVALID-PARAMETER")
        auto_apply = bool(args.get("auto_apply", False))
        result = self.bridge.execute_build_instruction(
            instruction=instruction,
            client_name=None,
            auto_apply=auto_apply,
        )
        return CoreOperationResult(
            ok=result["ok"],
            message=result["message"],
            blocker=result.get("blocker"),
            payload={
                "operation_id": result["operation_id"],
                "status": result["status"],
                "steps": result["steps"],
                "files_affected": result["files_affected"],
                "changes_summary": result["changes_summary"],
                "errors": result["errors"],
                "duration_ms": result["duration_ms"],
                "report": result["report"],
            },
        )

    def _handle_get_build_operation(self, args: dict[str, Any]) -> Any:
        operation_id = str(args.get("operation_id", "")).strip()
        if not operation_id:
            return CoreOperationResult(False, "operation_id is required.", blocker="RME-MCP-INVALID-PARAMETER")
        record = self.bridge.get_build_operation(operation_id)
        if record is None:
            return CoreOperationResult(False, f"Unknown build operation: {operation_id}", blocker="RME-BUILD-OPERATION-NOT-FOUND")
        return CoreOperationResult(True, "Build operation read.", record)

    def _handle_get_recent_build_operations(self, args: dict[str, Any]) -> Any:
        limit = int(args.get("limit", 50))
        records = self.bridge.get_recent_build_operations(limit=limit)
        return CoreOperationResult(True, "Recent build operations read.", {"operations": records, "count": len(records)})

    def _handle_get_build_operations_by_status(self, args: dict[str, Any]) -> Any:
        status = str(args.get("status", "")).strip()
        if not status:
            return CoreOperationResult(False, "status is required.", blocker="RME-MCP-INVALID-PARAMETER")
        limit = int(args.get("limit", 50))
        records = self.bridge.get_build_operations_by_status(status=status, limit=limit)
        return CoreOperationResult(True, f"Build operations with status '{status}' read.", {"operations": records, "count": len(records), "status": status})

    def _handle_get_build_operation_count(self, args: dict[str, Any]) -> Any:
        count = self.bridge.get_build_operation_count()
        return CoreOperationResult(True, "Build operation count read.", {"count": count})

    def _handle_run_build(self, args: dict[str, Any]) -> Any:
        operation = str(args.get("operation", "")).strip()
        if operation not in ALLOWED_OPERATIONS:
            return CoreOperationResult(False, f"operation must be one of {sorted(ALLOWED_OPERATIONS)}", blocker="RME-MCP-INVALID-PARAMETER")
        spec = {"operation": operation}
        if operation == "open_map":
            spec["path"] = str(args.get("path", ""))
        elif operation == "planner_query":
            spec["query"] = str(args.get("query", ""))
        else:
            spec["request"] = str(args.get("request", ""))
        try:
            import tempfile
            with tempfile.TemporaryDirectory(prefix="rme-mcp-build-") as folder:
                spec_path = Path(folder) / "request.json"
                bat_path = Path(folder) / "build.bat"
                spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                validated = load_spec(spec_path)
                write_bat(spec_path, bat_path)
                import subprocess
                result = subprocess.run(
                    [str(bat_path)],
                    capture_output=True,
                    text=True,
                    timeout=120,
                    cwd=str(Path(__file__).resolve().parent),
                )
                output = result.stdout or ""
                if result.stderr:
                    output += "\nSTDERR:\n" + result.stderr
                return CoreOperationResult(
                    ok=result.returncode == 0,
                    message=f"Build executed (exit {result.returncode}).",
                    payload={"output": output[-5000:], "exit_code": result.returncode, "spec": validated},
                )
        except subprocess.TimeoutExpired:
            return CoreOperationResult(False, "Build timed out.", blocker="RME-MCP-BUILD-TIMEOUT")
        except Exception as exc:  # noqa: BLE001
            return CoreOperationResult(False, f"Build failed: {exc}", blocker="RME-MCP-BUILD-ERROR")

    def _handle_run_tests(self, args: dict[str, Any]) -> Any:
        path = args.get("path")
        test_path = Path(path) if path else (Path(__file__).resolve().parent / "tests")
        if not test_path.exists():
            return CoreOperationResult(False, f"Test path not found: {test_path}", blocker="RME-MCP-TESTS-NOT-FOUND")
        try:
            import subprocess
            result = subprocess.run(
                [sys.executable, "-m", "pytest", str(test_path), "-v"],
                capture_output=True,
                text=True,
                timeout=300,
                cwd=str(Path(__file__).resolve().parent),
            )
            output = result.stdout or ""
            if result.stderr:
                output += "\nSTDERR:\n" + result.stderr
            return CoreOperationResult(
                ok=result.returncode == 0,
                message=f"Tests executed (exit {result.returncode}).",
                payload={"output": output[-10000:], "exit_code": result.returncode},
            )
        except subprocess.TimeoutExpired:
            return CoreOperationResult(False, "Tests timed out.", blocker="RME-MCP-TESTS-TIMEOUT")
        except Exception as exc:  # noqa: BLE001
            return CoreOperationResult(False, f"Tests failed: {exc}", blocker="RME-MCP-TESTS-ERROR")

    def _handle_run_linter(self, args: dict[str, Any]) -> Any:
        path = args.get("path")
        target = Path(path) if path else Path(__file__).resolve().parent
        if not target.exists():
            return CoreOperationResult(False, f"Path not found: {target}", blocker="RME-MCP-PATH-NOT-FOUND")
        # Intentar usar ruff o flake8 si están disponibles
        linters = [["ruff", "check", str(target)], ["flake8", str(target)]]
        for cmd in linters:
            try:
                import subprocess
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=60,
                    cwd=str(Path(__file__).resolve().parent),
                )
                output = result.stdout or ""
                if result.stderr:
                    output += "\nSTDERR:\n" + result.stderr
                return CoreOperationResult(
                    ok=result.returncode == 0,
                    message=f"Linter '{cmd[0]}' executed (exit {result.returncode}).",
                    payload={"output": output[-10000:], "exit_code": result.returncode, "linter": cmd[0]},
                )
            except FileNotFoundError:
                continue
            except Exception as exc:  # noqa: BLE001
                return CoreOperationResult(False, f"Linter failed: {exc}", blocker="RME-MCP-LINTER-ERROR")
        return CoreOperationResult(False, "No linter available (ruff or flake8 not installed).", blocker="RME-MCP-LINTER-NOT-AVAILABLE")

    def dispatch(self, method: str, params: dict[str, Any], client_name: str | None = None) -> Any:
        if method == "initialize":
            return {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}}
        if method == "ping":
            return {}
        if method == "notifications/initialized":
            return None
        if method == "tools/list":
            return {"tools": self.tools()}
        if method == "tools/call":
            name = str(params.get("name", ""))
            value = self.call(name, dict(params.get("arguments") or {}), client_name=client_name)
            return {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}], "structuredContent": value}
        if method == "resources/list":
            return {"resources": [{"uri": "rme://workspace/status", "name": "RME live status", "mimeType": "application/json"},
                                  {"uri": "rme://workspace/audit", "name": "RME audit events", "mimeType": "application/json"}]}
        if method == "resources/read":
            uri = str(params.get("uri", ""))
            if uri == "rme://workspace/status":
                value = self.status()
            elif uri == "rme://workspace/audit":
                value = {"events": self._events[-200:]}
            else:
                raise KeyError("Unknown resource")
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(value, ensure_ascii=False)}]}
        if method == "prompts/list":
            return {"prompts": [{"name": "rme_safe_map_change", "description": "Ask for a Planner-constrained map change with explicit scope."}]}

        # --- Métodos de notificación MCP (Flujo B: Proyecto → Agente) ---
        if method == "notifications/subscribe":
            client_name_param = str(params.get("clientName", client_name or "unknown"))
            events = tuple(str(e) for e in (params.get("events") or ()))
            self.bridge.subscribe_mcp_client(client_name_param, events)
            return {"ok": True, "message": f"Client '{client_name_param}' subscribed to {len(events)} event(s)"}

        if method == "notifications/pop":
            client_name_param = str(params.get("clientName", client_name or "unknown"))
            limit = int(params.get("limit", 100))
            notifications = self.bridge.pop_notifications(client_name_param, limit=limit)
            return {
                "ok": True,
                "notifications": [
                    {
                        "id": n.notification_id,
                        "timestamp": n.timestamp,
                        "method": n.method,
                        "params": n.params,
                    }
                    for n in notifications
                ],
                "count": len(notifications),
            }

        if method == "notifications/register":
            client_name_param = str(params.get("clientName", client_name or "unknown"))
            self.bridge.register_mcp_client(client_name_param)
            return {"ok": True, "message": f"Client '{client_name_param}' registered for notifications"}

        if method == "notifications/ping":
            client_name_param = str(params.get("clientName", client_name or "unknown"))
            self.bridge.update_client_ping(client_name_param)
            return {"ok": True}

        if method == "notifications/pending":
            client_name_param = str(params.get("clientName", client_name or "unknown"))
            count = self.bridge.pending_notification_count(client_name_param)
            return {"ok": True, "pending": count}

        raise KeyError(f"Unknown method: {method}")


def _read_message(stream: Any) -> dict[str, Any] | None:
    headers: dict[str, str] = {}
    while True:
        line = stream.readline()
        if not line:
            return None
        line = line.decode("ascii").strip()
        if not line:
            break
        key, _, value = line.partition(":")
        headers[key.lower()] = value.strip()
    length = int(headers.get("content-length", "0"))
    if length <= 0:
        raise ValueError("Missing Content-Length")
    body = stream.read(length)
    return json.loads(body.decode("utf-8"))


def _write_message(stream: Any, message: dict[str, Any]) -> None:
    payload = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    stream.write(f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload)
    stream.flush()


def _run_ipc_proxy() -> int:
    """Expose MCP STDIO while forwarding calls to the running Qt process."""
    host = os.environ.get("RME_IPC_HOST", "127.0.0.1")
    port = int(os.environ.get("RME_IPC_PORT", "37421"))
    connection = socket.create_connection((host, port), timeout=3.0)
    with connection:
        reader = connection.makefile("r", encoding="utf-8")
        writer = connection.makefile("w", encoding="utf-8")
        token = os.environ.get("RME_IPC_TOKEN", "")
        if not token:
            from windows_secret_store import read_ephemeral
            token = read_ephemeral() or ""
        if not token:
            raise PermissionError("RME_IPC_TOKEN is required to connect to RME Alpha AI")
        auth = {"jsonrpc": "2.0", "id": "auth", "method": "rme/auth", "params": {"token": token}}
        writer.write(json.dumps(auth, separators=(",", ":")) + "\n")
        writer.flush()
        auth_response = json.loads(reader.readline())
        if not auth_response.get("result", {}).get("authenticated"):
            raise PermissionError("RME Alpha AI IPC authentication failed")
        while True:
            request = _read_message(sys.stdin.buffer)
            if request is None:
                return 0
            writer.write(json.dumps(request, ensure_ascii=False, separators=(",", ":")) + "\n")
            writer.flush()
            response = json.loads(reader.readline())
            _write_message(sys.stdout.buffer, response)


def main() -> int:
    parser = argparse.ArgumentParser(description="RME Alpha AI MCP server")
    parser.add_argument("--stdio", action="store_true", help="serve MCP over stdin/stdout")
    args = parser.parse_args()
    if not args.stdio:
        parser.error("only --stdio is supported")
    try:
        return _run_ipc_proxy()
    except (ConnectionRefusedError, TimeoutError, OSError, PermissionError) as exc:
        print(
            "RME Alpha AI is not running or its local IPC bridge is unavailable; "
            "no standalone Core will be started.",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
