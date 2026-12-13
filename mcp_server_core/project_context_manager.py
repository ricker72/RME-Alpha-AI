"""mcp_server_core/project_context_manager.py

Project Context Manager: mantiene el contexto del proyecto visible para el
servidor MCP (mapa cargado, selección activa, metadatos del mundo, activos
disponibles, estado de validación).

Se comunica con el proyecto únicamente a través del ICoreProjectAdapter.
"""

from __future__ import annotations

import threading
from typing import Any, Optional

from mcp_server_core.interfaces import (
    ICoreProjectAdapter,
    ProjectContext,
    MapMetadata,
)


class ProjectContextManager:
    """Gestiona el contexto del proyecto para el servidor MCP."""

    def __init__(self, adapter: ICoreProjectAdapter) -> None:
        self.adapter = adapter
        self._lock = threading.RLock()
        self._context: Optional[ProjectContext] = None
        self._refreshed_at: Optional[float] = None

    def get_context(self) -> ProjectContext:
        """Devuelve el contexto actual, refrescándolo si es necesario."""
        with self._lock:
            if self._context is None or self._refreshed_at is None:
                return self.refresh_context()
            return self._context

    def refresh_context(self) -> ProjectContext:
        """Refresca el contexto desde el proyecto real vía adapter."""
        status = self.adapter.get_status()
        metadata_dict = status.world_metadata or {}

        metadata = MapMetadata(
            width=int(metadata_dict.get("width", 0) or 0),
            height=int(metadata_dict.get("height", 0) or 0),
            floor_min=int(metadata_dict.get("floor_min", 0) or 0),
            floor_max=int(metadata_dict.get("floor_max", 15) or 15),
            current_floor=int(metadata_dict.get("current_floor", 7) or 7),
            source_path=metadata_dict.get("source_path"),
            validation_state=str(metadata_dict.get("validation_state", "unknown")),
        )

        assets = self.adapter.get_assets()
        assets_available = bool(getattr(assets, "available", False)) if hasattr(assets, "available") else bool(assets)

        creature_catalogs: tuple[str, ...] = ()
        try:
            monster_catalog = self.adapter.get_creature_catalog("monster")
            if monster_catalog:
                creature_catalogs += ("monster",)
        except Exception:
            pass
        try:
            npc_catalog = self.adapter.get_creature_catalog("npc")
            if npc_catalog:
                creature_catalogs += ("npc",)
        except Exception:
            pass

        context = ProjectContext(
            map_loaded=bool(status.map_loaded),
            metadata=metadata,
            current_floor=metadata.current_floor,
            selection_count=0,
            assets_available=assets_available,
            creature_catalogs=creature_catalogs,
        )

        with self._lock:
            self._context = context
            self._refreshed_at = __import__("time").time()
        return context

    def get_map_metadata(self) -> Optional[MapMetadata]:
        context = self.get_context()
        return context.metadata

    def get_selection_count(self) -> int:
        context = self.get_context()
        return context.selection_count

    def is_map_loaded(self) -> bool:
        context = self.get_context()
        return context.map_loaded


__all__ = ["ProjectContextManager"]
