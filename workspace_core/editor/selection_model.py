"""Selection model — parity con source/selection.cpp/h + copybuffer.cpp/h.

Reutiliza SelectionSnapshot/CopyBuffer existentes; este modulo documenta
el contrato RME (bounds + copy/paste) sin inventar serializacion.
"""
from __future__ import annotations

from workspace_core.editor.copy_buffer import CopyBuffer
from workspace_core.editor.selection_controller import SelectionSnapshot

UPSTREAM = "source/selection.h, source/copybuffer.h"


def copy_snapshot_to_buffer(snapshot: SelectionSnapshot, buffer: CopyBuffer) -> int:
    buffer.store(snapshot)
    return buffer.count


def clear_buffer(buffer: CopyBuffer) -> None:
    buffer.clear()
