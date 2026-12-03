from __future__ import annotations

from dataclasses import dataclass, field

from workspace_core.interfaces import TileCoord


@dataclass
class DirtyChunkManager:
    chunk_size: int = 64
    dirty_chunks: set[tuple[int, int, int]] = field(default_factory=set)

    def mark_coords(self, coords: tuple[TileCoord, ...]) -> set[tuple[int, int, int]]:
        for coord in coords:
            self.dirty_chunks.add(
                (coord.x // self.chunk_size, coord.y // self.chunk_size, coord.z)
            )
        return set(self.dirty_chunks)

    def consume(self) -> tuple[tuple[int, int, int], ...]:
        chunks = tuple(sorted(self.dirty_chunks))
        self.dirty_chunks.clear()
        return chunks

    def clear(self) -> None:
        self.dirty_chunks.clear()
