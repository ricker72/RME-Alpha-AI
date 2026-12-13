"""Multi-doc en el core certificado: mundos + undo aislados por documento.

Paridad RME: cada mapa abierto tiene su mundo y su historial. El engine
solo mantiene UN documento live; el resto vive aparcado en el DocumentStore.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from workspace_core.adapter import BaseWorkspaceEngine
from workspace_core.interfaces import SpriteEntry, TileCoord


def _engine() -> BaseWorkspaceEngine:
    return BaseWorkspaceEngine()


def _sprite(tile_id: int) -> SpriteEntry:
    return SpriteEntry(str(tile_id), f"Tile {tile_id}", "test")


def test_new_document_parks_live_world():
    engine = _engine()
    doc_a = engine.new_document()
    assert engine.active_document_id() == doc_a
    assert engine.paint_tiles((TileCoord(1, 2, 7),), _sprite(100)).ok
    doc_b = engine.new_document()
    assert engine.active_document_id() == doc_b
    # El live quedó en blanco; el mundo A está aparcado.
    assert engine.get_tile_stack(1, 2, 7).ground_id is None
    assert sorted(entry["doc_id"] for entry in engine.list_documents()) == sorted([doc_a, doc_b])


def test_documents_isolate_tiles_and_undo():
    engine = _engine()
    doc_a = engine.new_document()
    assert engine.paint_tiles((TileCoord(1, 1, 7),), _sprite(100)).ok
    doc_b = engine.new_document()
    assert engine.active_document_id() == doc_b
    # Pintar en el documento nuevo (B).
    assert engine.paint_tiles((TileCoord(2, 2, 7),), _sprite(200)).ok
    # Cada uno ve solo lo suyo.
    assert engine.get_tile_stack(2, 2, 7).ground_id == 200
    assert engine.switch_document(doc_a).ok
    assert engine.get_tile_stack(1, 1, 7).ground_id == 100
    assert engine.get_tile_stack(2, 2, 7).ground_id is None
    # Undo en A no toca B: deshace el paint de A.
    assert engine.undo().ok
    assert engine.get_tile_stack(1, 1, 7).ground_id is None
    assert engine.switch_document(doc_b).ok
    assert engine.get_tile_stack(2, 2, 7).ground_id == 200
    assert engine.undo().ok
    assert engine.get_tile_stack(2, 2, 7).ground_id is None


def test_switch_unknown_document_fails_closed():
    engine = _engine()
    result = engine.switch_document("doc-999")
    assert not result.ok


def test_close_parked_document_discards_world():
    engine = _engine()
    doc_a = engine.new_document()
    assert engine.paint_tiles((TileCoord(3, 3, 7),), _sprite(300)).ok
    doc_b = engine.new_document()
    assert engine.active_document_id() == doc_b
    assert engine.close_document_id(doc_a).ok
    assert not engine.switch_document(doc_a).ok
    assert [entry["doc_id"] for entry in engine.list_documents()] == [doc_b]


def test_close_active_document_blanks_engine():
    engine = _engine()
    doc_a = engine.new_document()
    assert engine.paint_tiles((TileCoord(4, 4, 7),), _sprite(400)).ok
    live = engine.new_document()
    assert engine.active_document_id() == live
    assert engine.close_document_id(live).ok
    assert engine.active_document_id() is None
    assert engine.get_tile_stack(4, 4, 7).ground_id is None
    # El aparcado sigue disponible.
    assert engine.switch_document(doc_a).ok
    assert engine.get_tile_stack(4, 4, 7).ground_id == 400
