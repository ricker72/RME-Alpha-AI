"""
workspace_core/interfaces.py
===================
Contratos (Protocols/ABC) que describen la superficie pública del Core
certificado del Agente RME. Este archivo NO contiene lógica del Core:
solo define QUÉ métodos espera el Workspace, para poder programar contra
una interfaz estable sin tocar ni una línea del Core real.

Terminología (ajustar nombres/métodos reales cuando se conecte el Core):
  EP  -> Exploration / Environment Provider   (lectura del estado del mapa,
                                                 metadatos de tiles, contexto)
  WGL -> World Generation Layer                (generación/mutación de mundo,
                                                 aplicar terrenos, tilesets)
  PH  -> Path Handler                          (pathing, validación de
                                                 movimiento, colocación)

Si el Core certificado expone nombres distintos, el único archivo que hay
que tocar es workspace_core/adapter.py (el "pegamento"), nunca estas interfaces ni,
por supuesto, el Core en sí.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Protocol, Iterable, Optional, Any, Literal


# ---------------------------------------------------------------------------
# Tipos de datos de intercambio (DTOs) entre Workspace <-> Core
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TileCoord:
    x: int
    y: int
    z: int  # floor / piso


@dataclass(frozen=True)
class TerrainCategory:
    id: str
    label: str
    icon_hint: Optional[str] = None


@dataclass(frozen=True)
class TilesetEntry:
    id: str
    label: str
    category_id: str


@dataclass(frozen=True)
class SpriteEntry:
    id: str
    label: str
    tileset_id: str
    sprite_ref: Any = None  # referencia opaca que el Core sabe resolver


@dataclass(frozen=True)
class TileState:
    coord: TileCoord
    ground_sprite: Optional[Any]
    item_count: int
    walkable: bool
    ground_id: Optional[int] = None
    items: tuple[Any, ...] = ()
    flags: int = 0
    house_id: Optional[int] = None
    spawn: Optional[Any] = None
    creature: Optional[Any] = None
    # True when the certified map/editor state marks this tile as changed
    # since the document baseline was loaded or last saved.
    modified: bool = False
    # Lossless, certified tile metadata exposed to renderers and inspectors.
    # A tuple keeps the value immutable and safe for snapshots/clipboard use.
    metadata: tuple[tuple[str, Any], ...] = ()


@dataclass(frozen=True)
class MapChunk:
    x: int
    y: int
    z: int
    width: int
    height: int
    tiles: tuple[TileState, ...] = ()


@dataclass(frozen=True)
class CoreStatus:
    mode: Literal["Certified", "Null"]
    ready: bool
    validation_state: str = "unknown"
    ai_state: str = "idle"
    export_state: str = "idle"
    map_size: tuple[int, int] = (0, 0)
    chunks_loaded: int = 0
    blocker: Optional[str] = None


@dataclass(frozen=True)
class CoreOperationResult:
    ok: bool
    message: str = ""
    payload: Any = None
    blocker: Optional[str] = None


@dataclass(frozen=True)
class ActionHistoryEntry:
    index: int
    label: str
    operation: str
    tile_count: int
    state: Literal["applied", "redo"]


@dataclass(frozen=True)
class AiProposal:
    id: str
    prompt: str
    plan: Any
    status: Literal["proposed", "approved", "rejected"] = "proposed"
    diagnostics: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class BrushData:
    tile_id: Optional[int] = None
    sprite_ref: Any = None
    brush_type: str = "paint"
    tileset_id: Optional[str] = None
    z: int = 7
    size: int = 1
    randomize: bool = False
    variation: Optional[str] = None
    placement_mode: str = "ground"
    validation_flags: tuple[str, ...] = ()
    material_id: Optional[str] = None
    brush_definition: Any = None


@dataclass(frozen=True)
class MapMetadata:
    width: int
    height: int
    floor_min: int
    floor_max: int
    current_floor: int
    towns: tuple[Any, ...] = ()
    houses: tuple[Any, ...] = ()
    spawns: tuple[Any, ...] = ()
    waypoints: tuple[Any, ...] = ()
    validation_state: str = "unknown"
    source_path: Optional[str] = None


@dataclass(frozen=True)
class TileStack:
    coord: TileCoord
    ground_id: Optional[int] = None
    items: tuple[Any, ...] = ()
    creature: Optional[Any] = None
    spawn: Optional[Any] = None
    house_id: Optional[int] = None
    zone: Optional[str] = None
    flags: int = 0
    walkable: bool = True
    protection_zone: bool = False


@dataclass(frozen=True)
class MapEditSnapshot:
    """Lossless in-memory checkpoint for one bounded editor gesture."""

    tile_stacks: tuple[tuple[tuple[int, int, int], Optional[TileStack]], ...]
    sprites: tuple[tuple[tuple[int, int, int], Optional[SpriteEntry]], ...]
    changed_chunks: frozenset[tuple[int, int, int]]
    undo_entries: tuple[Any, ...]
    redo_entries: tuple[Any, ...]
    validation_state: str


@dataclass(frozen=True)
class SelectionProperties:
    tiles: tuple[TileStack, ...]


@dataclass(frozen=True)
class LayerState:
    name: str
    visible: bool = True
    interactive: bool = True


# ---------------------------------------------------------------------------
# EP — Exploration / Environment Provider
# ---------------------------------------------------------------------------

class IExplorationProvider(Protocol):
    """Lectura de estado del mundo/mapa: lo que alimenta el viewport y la
    barra de estado (equivalente conceptual a las consultas de MapCanvas
    sobre el Map en RME original)."""

    def get_terrain_categories(self) -> Iterable[TerrainCategory]:
        ...

    def get_tilesets(self, category_id: str) -> Iterable[TilesetEntry]:
        ...

    def get_sprites(self, tileset_id: str) -> Iterable[SpriteEntry]:
        ...

    def get_sprite_grid(self, tileset_id: str) -> Iterable[SpriteEntry]:
        ...

    def get_tile_state(self, coord: TileCoord) -> Optional[TileState]:
        ...

    def get_map_chunk(self, x: int, y: int, z: int, width: int, height: int) -> MapChunk:
        ...

    def get_map_bounds(self) -> tuple[int, int, int, int]:
        """Retorna (min_x, min_y, max_x, max_y) del mapa cargado."""
        ...

    def get_tile_stack(self, x: int, y: int, z: int) -> TileStack:
        ...

# ---------------------------------------------------------------------------
# WGL — World Generation Layer
# ---------------------------------------------------------------------------

class IWorldGenerationLayer(Protocol):
    """Mutación del mundo: aplicar un sprite/terrain a un tile, borrar,
    generar áreas. Equivalente conceptual a las Actions/Change de RME."""

    def apply_sprite(self, coord: TileCoord, sprite: SpriteEntry) -> bool:
        ...

    def clear_tile(self, coord: TileCoord) -> bool:
        ...

    def apply_brush_area(self, coords: Iterable[TileCoord],
                          sprite: SpriteEntry, brush_size: int) -> bool:
        ...

    def erase_tiles(self, coords: Iterable[TileCoord]) -> bool:
        ...


# ---------------------------------------------------------------------------
# PH — Path Handler
# ---------------------------------------------------------------------------

class IPathHandler(Protocol):
    """Validación de colocación/pathing: si un tile es transitable, si una
    colocación es legal, coste de movimiento, etc."""

    def is_placement_valid(self, coord: TileCoord,
                            sprite: SpriteEntry) -> bool:
        ...

    def is_walkable(self, coord: TileCoord) -> bool:
        ...

    def find_path(self, start: TileCoord, end: TileCoord) -> list[TileCoord]:
        ...


# ---------------------------------------------------------------------------
# Fachada agregada que el Workspace consume
# ---------------------------------------------------------------------------

class ICoreEngine(ABC):
    """Punto único de entrada al Core certificado. El Workspace SOLO conoce
    esta interfaz; nunca importa el Core directamente."""

    ep: IExplorationProvider
    wgl: IWorldGenerationLayer
    ph: IPathHandler

    @abstractmethod
    def is_ready(self) -> bool:
        """True si el Core certificado está cargado y operativo."""
        ...

    @abstractmethod
    def engine_info(self) -> str:
        """Texto corto para mostrar en la barra de estado / about,
        ej: 'Agente RME Core v2.3 (EP/WGL/PH certificado)'."""
        ...

    @abstractmethod
    def get_status(self) -> CoreStatus:
        ...

    @abstractmethod
    def load_project(self, path: str | None = None) -> CoreOperationResult:
        ...

    @abstractmethod
    def open_otbm(self, path: str) -> CoreOperationResult:
        ...

    @abstractmethod
    def get_map_metadata(self) -> MapMetadata:
        ...

    @abstractmethod
    def save_project(self, path: str | None = None) -> CoreOperationResult:
        ...

    @abstractmethod
    def export_otbm(self, destination: str) -> CoreOperationResult:
        ...

    @abstractmethod
    def get_assets(self) -> dict[str, Any]:
        ...

    @abstractmethod
    def get_tilesets(self, category_id: str | None = None) -> Iterable[TilesetEntry]:
        ...

    @abstractmethod
    def get_sprite_grid(self, tileset_id: str) -> Iterable[SpriteEntry]:
        ...

    @abstractmethod
    def get_map_chunk(self, x: int, y: int, z: int, width: int, height: int) -> MapChunk:
        ...

    @abstractmethod
    def get_map_bounds(self) -> tuple[int, int, int, int]:
        ...

    @abstractmethod
    def get_visible_bounds(self) -> tuple[int, int, int, int]:
        ...

    @abstractmethod
    def get_current_floor(self) -> int:
        ...

    @abstractmethod
    def get_tile_stack(self, x: int, y: int, z: int) -> TileStack:
        ...

    @abstractmethod
    def get_floor_tile_coords(self, z: int) -> tuple[TileCoord, ...]:
        ...

    @abstractmethod
    def get_minimap_color(self, tile_id: int) -> int:
        ...

    @abstractmethod
    def get_item_type_info(self, item_id: int) -> dict[str, Any]:
        """Return exact Canary/OpenTibia item capabilities for editor UI."""
        ...

    @abstractmethod
    def replace_tile_stack(self, stack: TileStack) -> CoreOperationResult:
        """Replace one complete editable tile stack without losing metadata."""
        ...

    @abstractmethod
    def paint_tiles(self, coords: Iterable[TileCoord], sprite: SpriteEntry) -> CoreOperationResult:
        ...

    @abstractmethod
    def paint_brush(self, coords: Iterable[TileCoord], brush: BrushData) -> CoreOperationResult:
        ...

    @abstractmethod
    def capture_edit_snapshot(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        ...

    @abstractmethod
    def restore_edit_snapshot(self, snapshot: MapEditSnapshot) -> CoreOperationResult:
        ...

    @abstractmethod
    def commit_edit_transaction(
        self, snapshot: MapEditSnapshot, label: str = "Atomic edit"
    ) -> CoreOperationResult:
        ...

    @abstractmethod
    def get_action_history(self) -> tuple[ActionHistoryEntry, ...]:
        ...

    @abstractmethod
    def erase_tiles(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        ...

    @abstractmethod
    def fill_area(self, bounds: tuple[int, int, int, int], z: int, brush: BrushData) -> CoreOperationResult:
        ...

    @abstractmethod
    def replace_tile(self, coord: TileCoord, brush: BrushData) -> CoreOperationResult:
        ...

    @abstractmethod
    def undo(self) -> CoreOperationResult:
        ...

    @abstractmethod
    def redo(self) -> CoreOperationResult:
        ...

    @abstractmethod
    def change_floor(self, z: int) -> CoreOperationResult:
        ...

    @abstractmethod
    def run_blueprint(self, blueprint_id: str, params: dict[str, Any] | None = None) -> CoreOperationResult:
        ...

    @abstractmethod
    def generate_region(self, prompt: str) -> CoreOperationResult:
        ...

    @abstractmethod
    def validate_selection(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        ...

    @abstractmethod
    def validate_tile_placement(self, x: int, y: int, z: int, brush: BrushData) -> CoreOperationResult:
        ...

    @abstractmethod
    def validate_world_region(self, bounds: tuple[int, int, int, int]) -> CoreOperationResult:
        ...

    @abstractmethod
    def get_validation_state(self) -> str:
        ...

    @abstractmethod
    def get_selection_properties(self, coords: Iterable[TileCoord]) -> SelectionProperties:
        ...

    @abstractmethod
    def move_selection(self, coords: Iterable[TileCoord], dx: int, dy: int, dz: int = 0) -> CoreOperationResult:
        ...

    @abstractmethod
    def copy_selection(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        ...

    @abstractmethod
    def paste_selection(self, target: TileCoord) -> CoreOperationResult:
        ...

    @abstractmethod
    def paste_tile_states(self, states: Iterable[TileState]) -> CoreOperationResult:
        ...

    @abstractmethod
    def transform_tile_states(
        self,
        source_coords: Iterable[TileCoord],
        states: Iterable[TileState],
    ) -> CoreOperationResult:
        ...

    @abstractmethod
    def delete_selection(self, coords: Iterable[TileCoord], mode: str) -> CoreOperationResult:
        ...

    @abstractmethod
    def get_layers(self) -> tuple[LayerState, ...]:
        ...

    @abstractmethod
    def set_layer_visible(self, layer: str, visible: bool) -> CoreOperationResult:
        ...

    @abstractmethod
    def export_lua(self, destination: str) -> CoreOperationResult:
        ...

    @abstractmethod
    def get_diagnostics(self) -> tuple[str, ...]:
        ...

    @abstractmethod
    def run_critic(self) -> CoreOperationResult:
        ...

    @abstractmethod
    def query_knowledge(self, query: str) -> CoreOperationResult:
        ...

    @abstractmethod
    def propose_ai_changes(self, prompt: str) -> CoreOperationResult:
        ...

    @abstractmethod
    def approve_ai(self, proposal_id: str) -> CoreOperationResult:
        ...

    @abstractmethod
    def reject_ai(self, proposal_id: str) -> CoreOperationResult:
        ...

    @abstractmethod
    def get_statistics(self) -> dict[str, Any]:
        ...
