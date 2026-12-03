"""Paridad border etapa 13 — resolve por mascara de vecinos sobre catalogo."""
from __future__ import annotations

from workspace_core.editor.border_solver import MASK_BITS
from workspace_core.editor.brush_tables import BrushTables


def test_resolve_border_mascara_cero_vacio():
    tables = BrushTables()
    assert tables.resolve_border("ground", 0) == ()
    assert tables.resolve_border("invented-type", MASK_BITS["north"]) == ()


def test_resolve_border_solo_ids_del_catalogo():
    tables = BrushTables()
    grounds = tables.definitions_for("ground")
    with_borders = [definition for definition in grounds if getattr(definition, "border_ids", ())]
    if not with_borders:
        assert tables.resolve_border("ground", 0xFF) == ()
        return
    full = tables.resolve_border("ground", 0xFF)
    assert full
    declared = {
        int(border_id)
        for definition in with_borders
        for border_id in (getattr(definition, "border_ids", ()) or ())
    }
    assert set(full) <= declared
    north = tables.resolve_border("ground", MASK_BITS["north"])
    assert set(north) <= declared
    assert set(north) <= set(full)
