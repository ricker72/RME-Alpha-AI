from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from workspace_core.interfaces import MapChunk, MapMetadata


@dataclass
class MapDocument:
    """Loaded map document state owned by the editor layer.

    The document is metadata and adapter access state only. It does not parse
    OTBM bytes and does not bypass WorkspaceServices.
    """

    metadata: MapMetadata
    source_path: str | None = None
    floor_min: int = 0
    floor_max: int = 15
    chunk_index: dict[str, Any] = field(default_factory=dict)
    dirty_chunks: set[tuple[int, int, int]] = field(default_factory=set)
    validation_state: str = "unknown"
    modified: bool = False
    display_name: str | None = None

    @classmethod
    def from_metadata(cls, metadata: MapMetadata, chunk_index: dict[str, Any] | None = None) -> "MapDocument":
        return cls(
            metadata=metadata,
            source_path=metadata.source_path,
            floor_min=metadata.floor_min,
            floor_max=metadata.floor_max,
            chunk_index=chunk_index or {},
            validation_state=metadata.validation_state,
        )

    @property
    def name(self) -> str:
        if self.display_name:
            return self.display_name
        if not self.source_path:
            return "Untitled.otbm"
        return Path(self.source_path).name

    @property
    def size(self) -> tuple[int, int]:
        return (self.metadata.width, self.metadata.height)

    def mark_dirty_chunk(self, x: int, y: int, z: int) -> None:
        self.dirty_chunks.add((x, y, z))

    def mark_dirty(self) -> None:
        self.modified = True

    def mark_clean(self, source_path: str | None = None) -> None:
        if source_path is not None:
            self.source_path = source_path
        self.dirty_chunks.clear()
        self.modified = False

    def get_chunk(self, services: Any, x: int, y: int, z: int, width: int, height: int) -> MapChunk:
        return services.map.get_map_chunk(x, y, z, width, height)
