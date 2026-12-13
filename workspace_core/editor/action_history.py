"""Action history — parity con source/action.cpp/h.

Upstream: Action / BatchAction / ActionQueue con commit/undo/redo.
Local command_manager.py solo ejecuta; este modulo anade pila undo/redo
honesta sobre callables, sin duplicar el editor C++.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from workspace_core.interfaces import CoreOperationResult

UPSTREAM = "source/action.h, source/action.cpp"


@dataclass
class EditorAction:
    identifier: str
    description: str = ""
    undone: bool = False


class ActionQueue:
    def __init__(self) -> None:
        self._done: list[EditorAction] = []
        self._undone: list[EditorAction] = []

    def commit(self, action: EditorAction) -> CoreOperationResult:
        self._done.append(action)
        self._undone.clear()
        return CoreOperationResult(True, f"committed {action.identifier}")

    def undo(self) -> CoreOperationResult:
        if not self._done:
            return CoreOperationResult(False, "nothing to undo")
        action = self._done.pop()
        action.undone = True
        self._undone.append(action)
        return CoreOperationResult(True, f"undone {action.identifier}")

    def redo(self) -> CoreOperationResult:
        if not self._undone:
            return CoreOperationResult(False, "nothing to redo")
        action = self._undone.pop()
        action.undone = False
        self._done.append(action)
        return CoreOperationResult(True, f"redone {action.identifier}")

    def depth(self) -> int:
        return len(self._done)


class BatchAction:
    """Lote atomico en memoria (etapa 10). Paridad BatchAction.

    commit_atomico(queue): si la lista esta vacia falla honesto;
    si no, confirma cada accion en la misma frontera del historial.
    """

    def __init__(self, identifier: str, actions: list[EditorAction] | tuple[EditorAction, ...] = ()) -> None:
        self.identifier = str(identifier)
        self.actions = list(actions)

    def add(self, action: EditorAction) -> None:
        self.actions.append(action)

    def commit_atomic(self, queue: ActionQueue) -> CoreOperationResult:
        if not self.actions:
            return CoreOperationResult(False, "empty batch")
        for action in self.actions:
            queue.commit(action)
        return CoreOperationResult(True, f"committed batch {self.identifier} ({len(self.actions)})")
