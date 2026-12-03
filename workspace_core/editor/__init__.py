"""RME-style editor coordination layer for the PMX Workspace.

The modules in this package intentionally sit above WorkspaceServices and
never import Certified Core modules directly.
"""

from workspace_core.editor.brush_database import BrushDatabase, BrushRecord
from workspace_core.editor.brush_preview_controller import BrushPreviewController, BrushPreviewState
from workspace_core.editor.clipboard_engine import (
    ClipboardBuffer,
    ClipboardEngine,
    ClipboardEntry,
    ClipboardMetadata,
    ClipboardSnapshot,
    PastePreview,
    TileStateSnapshot,
)
from workspace_core.editor.command_manager import CommandManager
from workspace_core.editor.certified_map_mutation_bridge import (
    CertifiedMapMutationBridge,
    MutationBridgeReport,
)
from workspace_core.editor.controller import EditorController
from workspace_core.editor.copy_buffer import CopyBuffer
from workspace_core.editor.delete_controller import (
    DeleteController,
    DeleteDiagnostics,
    DeleteMode,
    DeletePreview,
    DeleteRequest,
    DeleteResult,
)
from workspace_core.editor.dirty_chunk_manager import DirtyChunkManager
from workspace_core.editor.document_lifecycle import DocumentCommandState, DocumentLifecycle
from workspace_core.editor.map_document import MapDocument
from workspace_core.editor.move_controller import MoveController, MovePreview, MoveState
from workspace_core.editor.palette_manager import PaletteManager, PaletteState
from workspace_core.editor.palette_models import (
    BrushEntry,
    ItemEntry,
    PaletteCategory,
    PaletteEntry,
    SpriteGridEntry,
    TilesetDefinition,
)
from workspace_core.editor.selection_controller import (
    SelectionBounds,
    SelectionController,
    SelectionMode,
    SelectionShape,
    SelectionSnapshot,
    SelectionState,
)
from workspace_core.editor.session import EditorSession
from workspace_core.editor.tileset_manager import TilesetGroup, TilesetManager
from workspace_core.editor.tool_manager import ToolManager
from workspace_core.editor.transform_controller import (
    TransformAnchor,
    TransformController,
    TransformDiagnostics,
    TransformMode,
    TransformPreview,
    TransformRequest,
    TransformResult,
)
from workspace_core.editor.viewport_controller import ViewportController, ViewportState

__all__ = [
    "BrushDatabase",
    "BrushRecord",
    "BrushPreviewController",
    "BrushPreviewState",
    "ClipboardBuffer",
    "ClipboardEngine",
    "ClipboardEntry",
    "ClipboardMetadata",
    "ClipboardSnapshot",
    "CommandManager",
    "CertifiedMapMutationBridge",
    "MutationBridgeReport",
    "CopyBuffer",
    "DeleteController",
    "DeleteDiagnostics",
    "DeleteMode",
    "DeletePreview",
    "DeleteRequest",
    "DeleteResult",
    "DirtyChunkManager",
    "DocumentCommandState",
    "DocumentLifecycle",
    "EditorController",
    "EditorSession",
    "MapDocument",
    "MoveController",
    "MovePreview",
    "MoveState",
    "PaletteManager",
    "PaletteState",
    "PastePreview",
    "BrushEntry",
    "ItemEntry",
    "PaletteCategory",
    "PaletteEntry",
    "SelectionBounds",
    "SelectionController",
    "SelectionMode",
    "SelectionShape",
    "SelectionSnapshot",
    "SelectionState",
    "SpriteGridEntry",
    "TilesetDefinition",
    "TilesetGroup",
    "TilesetManager",
    "TileStateSnapshot",
    "ToolManager",
    "TransformAnchor",
    "TransformController",
    "TransformDiagnostics",
    "TransformMode",
    "TransformPreview",
    "TransformRequest",
    "TransformResult",
    "ViewportController",
    "ViewportState",
]
