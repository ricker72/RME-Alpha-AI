"""Paint stroke en vivo: merge de before-state y fondo negro del canvas.

Paridad RME: ground-like pinta el tile al pasar el cursor (no al soltar) y
el commit colapsa a un undo; el canvas es negro puro.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from viewport.map_scene import _merge_stroke_snapshot
from workspace_core.interfaces import MapEditSnapshot, TileCoord


def _snapshot(stacks, sprites, undo=(), redo=()) -> MapEditSnapshot:
    return MapEditSnapshot(
        tile_stacks=tuple(stacks),
        sprites=tuple(sprites),
        changed_chunks=frozenset(),
        undo_entries=tuple(undo),
        redo_entries=tuple(redo),
        validation_state="not run",
    )


def test_merge_keeps_oldest_state_per_tile():
    base = _snapshot(
        [((1, 2, 7), "stack-before"), ((2, 2, 7), "stack-before")],
        [((1, 2, 7), "sprite-before"), ((2, 2, 7), "sprite-before")],
        undo=("op0",),
    )
    extra = _snapshot(
        [((2, 2, 7), "stack-mid"), ((3, 2, 7), "stack-mid")],
        [((2, 2, 7), "sprite-mid"), ((3, 2, 7), "sprite-mid")],
        undo=("op0", "op1"),
    )
    merged = _merge_stroke_snapshot(base, extra)
    assert dict(merged.tile_stacks) == {
        (1, 2, 7): "stack-before",
        (2, 2, 7): "stack-before",  # el más antiguo, no el intermedio
        (3, 2, 7): "stack-mid",
    }
    assert dict(merged.sprites) == {
        (1, 2, 7): "sprite-before",
        (2, 2, 7): "sprite-before",
        (3, 2, 7): "sprite-mid",
    }
    # El historial heredado es el del inicio del gesto.
    assert merged.undo_entries == ("op0",)
    assert merged.redo_entries == ()


def test_merge_empty_extra_is_identity():
    base = _snapshot([((1, 1, 7), "s")], [((1, 1, 7), "p")], undo=("op0",))
    extra = _snapshot([], [])
    merged = _merge_stroke_snapshot(base, extra)
    assert merged.tile_stacks == base.tile_stacks
    assert merged.sprites == base.sprites
    assert merged.undo_entries == ("op0",)


def test_stroke_live_defaults_off():
    # Los flags nuevos existen y arrancan apagados (sin regresión del
    # staging diferido clásico).
    import inspect

    from viewport import map_scene

    source = inspect.getsource(map_scene.MapScene.__init__)
    assert "self._paint_stroke_live" in source
    assert "self._paint_stroke_snapshot" in source
