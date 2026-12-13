"""mcp_server_core/project_adapter/rme_adapter.py

Project Adapter Layer: único puente entre el MCP Server Core y el proyecto
RME Alpha AI.

Implementa ICoreProjectAdapter delegando en WorkspaceServices (fachada pública
ya existente en workspace_core/services.py) y en ICoreEngine (workspace_core/interfaces.py).

Regla de oro: este módulo NO importa workspace_core.adapter ni el Core
certificado directamente. Solo usa WorkspaceServices, que es la fachada estable
del proyecto.
"""

from __future__ import annotations

from typing import Any, Optional, Iterable

from mcp_server_core.interfaces import (
    ICoreProjectAdapter,
    CommandResult,
    ProjectStatus,
    TileInfo,
    AssetInfo,
    CriticResult,
    ValidationReport,
    MapMetadata,
    PERMISSION_READ,
    PERMISSION_WRITE,
    PERMISSION_EXECUTE,
    PERMISSION_ADMIN,
)

# Import diferido de WorkspaceServices para no forzar dependencia en tiempo de
# importación si el proyecto no está disponible (ej. tests unitarios aislados).
_WORKSPACE_SERVICES_IMPORTED = False


def _import_workspace_services():
    global _WORKSPACE_SERVICES_IMPORTED
    if not _WORKSPACE_SERVICES_IMPORTED:
        from workspace_core.services import WorkspaceServices  # noqa: WPS433
        _WORKSPACE_SERVICES_IMPORTED = True
    from workspace_core.services import WorkspaceServices
    return WorkspaceServices


class RmeProjectAdapter(ICoreProjectAdapter):
    """Adaptador de proyecto para RME Alpha AI.

    Recibe una instancia de WorkspaceServices y expone la interfaz estable
    ICoreProjectAdapter al MCP Server Core.
    """

    def __init__(self, services: Any) -> None:
        self.services = services
        self.engine = getattr(services, "engine", None)

    # ------------------------------------------------------------------
    # Estado
    # ------------------------------------------------------------------

    def get_status(self) -> ProjectStatus:
        try:
            core_status = self.services.diagnostics.get_status()
        except Exception:  # noqa: BLE001
            core_status = None

        world = {}
        try:
            world = self.services.get_world_metadata()
        except Exception:  # noqa: BLE001
            world = {}

        return ProjectStatus(
            product="RME Alpha AI",
            server_version="0.2.0",
            core_ready=bool(getattr(core_status, "ready", False)) if core_status else False,
            map_loaded=bool(world.get("source_path")) if isinstance(world, dict) else False,
            world_metadata=world if isinstance(world, dict) else {},
            ai_state=getattr(core_status, "ai_state", "idle") if core_status else "idle",
            validation_state=getattr(core_status, "validation_state", "unknown") if core_status else "unknown",
            blocker=getattr(core_status, "blocker", None) if core_status else None,
        )

    # ------------------------------------------------------------------
    # Mapa y tiles
    # ------------------------------------------------------------------

    def open_map(self, path: str) -> CommandResult:
        try:
            result = self.services.load_otbm_file(path)
            return _to_command_result(result)
        except Exception as exc:  # noqa: BLE001
            return CommandResult(ok=False, message=f"Cannot open map: {exc}", blocker="RME-MCP-OPEN-MAP-ERROR")

    def read_tile(self, x: int, y: int, z: int) -> TileInfo:
        stack = self.services.map.get_tile_stack(x, y, z)
        state = self.services.map.get_tile_state(stack.coord) if hasattr(stack, "coord") else None
        return TileInfo(
            x=x,
            y=y,
            z=z,
            ground_id=stack.ground_id,
            item_id=int(stack.ground_id or 0),
            items=stack.items,
            walkable=bool(stack.walkable),
            house_id=stack.house_id,
            spawn=stack.spawn,
        )

    def paint_tile(self, x: int, y: int, z: int, tile_id: int) -> CommandResult:
        try:
            result = self.services.paint_tile(x, y, z, tile_id)
            return _to_command_result(result)
        except Exception as exc:  # noqa: BLE001
            return CommandResult(ok=False, message=f"Cannot paint tile: {exc}", blocker="RME-MCP-PAINT-ERROR")

    def erase_tile(self, x: int, y: int, z: int) -> CommandResult:
        try:
            result = self.services.erase_tile(x, y, z)
            return _to_command_result(result)
        except Exception as exc:  # noqa: BLE001
            return CommandResult(ok=False, message=f"Cannot erase tile: {exc}", blocker="RME-MCP-ERASE-ERROR")

    # ------------------------------------------------------------------
    # Assets y catálogos
    # ------------------------------------------------------------------

    def get_assets(self) -> AssetInfo:
        try:
            manifest = self.services.asset.get_assets()
        except Exception:  # noqa: BLE001
            manifest = {}
        return AssetInfo(
            asset_root=str(manifest.get("asset_root", "")),
            catalog_entries=int(manifest.get("catalog_entries", 0) or 0),
            sprite_sheets=int(manifest.get("sprite_sheets", 0) or 0),
            official_appearances=bool(manifest.get("official_appearances", False)),
            available=bool(manifest.get("available", False)),
        )

    def get_tilesets(self, category_id: Optional[str] = None) -> list[dict[str, Any]]:
        try:
            tilesets = self.services.asset.get_tilesets(category_id)
            return [_tile_dict(t) for t in tilesets]
        except Exception:  # noqa: BLE001
            return []

    def get_sprite_grid(self, tileset_id: str) -> list[dict[str, Any]]:
        try:
            sprites = self.services.asset.get_sprite_grid(tileset_id)
            return [_sprite_dict(s) for s in sprites]
        except Exception:  # noqa: BLE001
            return []

    def get_item_type_info(self, item_id: int) -> dict[str, Any]:
        try:
            return dict(self.services.asset.get_item_type_info(item_id))
        except Exception:  # noqa: BLE001
            return {}

    def get_creature_catalog(self, kind: str) -> list[dict[str, Any]]:
        try:
            catalog = self.services.get_creature_catalog(kind, refresh=False)
            entries = getattr(catalog, "entries", lambda k: ())(kind)
            return [_creature_dict(e) for e in entries]
        except Exception:  # noqa: BLE001
            return []

    # ------------------------------------------------------------------
    # Validación y critic
    # ------------------------------------------------------------------

    def run_critic(self) -> CriticResult:
        try:
            result = self.services.critic.run_critic()
            return CriticResult(
                score=float(getattr(result, "score", 0.0) or 0.0),
                diagnostics=tuple(getattr(result, "diagnostics", ()) or ()),
                message=str(getattr(result, "message", "")),
            )
        except Exception as exc:  # noqa: BLE001
            return CriticResult(score=0.0, diagnostics=(), message=f"Critic unavailable: {exc}")

    def validate_selection(self, coords: Iterable[tuple[int, int, int]]) -> CommandResult:
        from workspace_core.interfaces import TileCoord

        tile_coords = tuple(TileCoord(x, y, z) for x, y, z in coords)
        try:
            result = self.services.validator.validate_selection(tile_coords)
            return _to_command_result(result)
        except Exception as exc:  # noqa: BLE001
            return CommandResult(ok=False, message=f"Validation failed: {exc}", blocker="RME-MCP-VALIDATION-ERROR")

    def generate_validation_report(self) -> ValidationReport:
        try:
            report = self.services.generate_validation_report()
            return ValidationReport(
                blockers=tuple(report.get("blockers", ()) or ()),
                warnings=tuple(report.get("warnings", ()) or ()),
                info=tuple(report.get("info", ()) or ()),
            )
        except Exception:  # noqa: BLE001
            return ValidationReport()

    # ------------------------------------------------------------------
    # Informes y diagnósticos
    # ------------------------------------------------------------------

    def get_full_report(self) -> dict[str, Any]:
        try:
            return self.services.diagnostics.get_full_report()
        except Exception:  # noqa: BLE001
            return {}

    def get_diagnostics(self) -> tuple[str, ...]:
        try:
            return self.services.diagnostics.get_diagnostics()
        except Exception:  # noqa: BLE001
            return ()

    # ------------------------------------------------------------------
    # Blueprint y exportación
    # ------------------------------------------------------------------

    def execute_blueprint(self, plan: dict[str, Any]) -> CommandResult:
        try:
            result = self.services.execute_blueprint(plan)
            return _to_command_result(result)
        except Exception as exc:  # noqa: BLE001
            return CommandResult(ok=False, message=f"Blueprint execution failed: {exc}", blocker="RME-MCP-BLUEPRINT-ERROR")

    def export_otbm(self, destination: str) -> CommandResult:
        try:
            result = self.services.export_otbm(destination)
            return _to_command_result(result)
        except Exception as exc:  # noqa: BLE001
            return CommandResult(ok=False, message=f"Export failed: {exc}", blocker="RME-MCP-EXPORT-ERROR")

    # ------------------------------------------------------------------
    # Logs y operaciones
    # ------------------------------------------------------------------

    def get_operation_logs(self, limit: int) -> list[dict[str, Any]]:
        # El Operation Tracker vive en el servidor, no en el adapter.
        # Aquí devolvemos una lista vacía; el servidor completa con sus propios logs.
        return []

    def get_operation_status(self, operation_id: str) -> Optional[dict[str, Any]]:
        # El Operation Tracker vive en el servidor, no en el adapter.
        return None


# ------------------------------------------------------------------
# Helpers de conversión
# ------------------------------------------------------------------

def _to_command_result(result: Any) -> CommandResult:
    """Convierte un CoreOperationResult o dict en CommandResult."""
    if isinstance(result, CommandResult):
        return result
    if hasattr(result, "ok"):
        return CommandResult(
            ok=bool(result.ok),
            message=str(getattr(result, "message", "")),
            blocker=getattr(result, "blocker", None),
            payload=getattr(result, "payload", None),
        )
    if isinstance(result, dict):
        return CommandResult(
            ok=bool(result.get("ok", True)),
            message=str(result.get("message", "")),
            blocker=result.get("blocker"),
            payload=result.get("payload"),
        )
    return CommandResult(ok=True, message=str(result), payload=result)


def _tile_dict(t: Any) -> dict[str, Any]:
    if hasattr(t, "to_dict"):
        return t.to_dict()
    if isinstance(t, dict):
        return dict(t)
    return {"id": getattr(t, "id", str(t)), "label": getattr(t, "label", "")}


def _sprite_dict(s: Any) -> dict[str, Any]:
    return _tile_dict(s)


def _creature_dict(e: Any) -> dict[str, Any]:
    if hasattr(e, "to_dict"):
        return e.to_dict()
    if isinstance(e, dict):
        return dict(e)
    return {
        "name": getattr(e, "name", str(e)),
        "resolved": getattr(e, "resolved", False),
    }


__all__ = ["RmeProjectAdapter"]
