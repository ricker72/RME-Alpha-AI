"""Paridad Sistema/Data etapa 6 — application/action/selection/lua/templates/utils."""
from __future__ import annotations

from workspace_core.app_info import (
    APPLICATION_NAME, CLIENT_VERSION, LIVE_NET_VERSION, version_id, version_string,
)
from workspace_core.editor.action_history import ActionQueue, EditorAction
from workspace_core.editor.copy_buffer import CopyBuffer
from workspace_core.editor.selection_controller import SelectionBounds, SelectionSnapshot
from workspace_core.editor.selection_model import clear_buffer, copy_snapshot_to_buffer
from workspace_core.script_data import describe as script_describe, is_lua_type_file
from workspace_core.editor.map_templates import describe as templates_describe, is_known_template
from workspace_core.core_utils import ConVector, MtRand, ObjectPool
from workspace_core.interfaces import TileCoord


def test_app_info_matches_definitions_header():
    # Verbatim de source/definitions.h
    assert APPLICATION_NAME == "Canary's Map Editor"
    assert version_string() == "4.0.0"
    assert LIVE_NET_VERSION == 5
    assert CLIENT_VERSION == 1100
    assert version_id() == 40000000 + 0 + 0


def test_action_queue_undo_redo():
    queue = ActionQueue()
    assert queue.undo().ok is False
    queue.commit(EditorAction("paint"))
    queue.commit(EditorAction("erase"))
    assert queue.depth() == 2
    assert queue.undo().ok is True
    assert queue.depth() == 1
    assert queue.redo().ok is True
    assert queue.depth() == 2


def test_selection_copybuffer_contract():
    coords = (TileCoord(1, 2, 7), TileCoord(2, 2, 7))
    snapshot = SelectionSnapshot(
        coords=coords, tiles=(None, None),
        bounds=SelectionBounds(1, 2, 2, 2, 7),
    )
    buffer = CopyBuffer()
    assert copy_snapshot_to_buffer(snapshot, buffer) == 2
    assert buffer.has_data is True
    clear_buffer(buffer)
    assert buffer.has_data is False


def test_lua_protobuf_and_templates_documented():
    assert is_lua_type_file("monster.lua") is True
    assert is_lua_type_file("map.otbm") is False
    assert "lua_parser.h" in script_describe()["lua_upstream"]
    assert is_known_template("classic") is True
    assert is_known_template("invented") is False
    assert "templates.h" in templates_describe()["upstream"]


def test_core_utils_deterministic():
    first = MtRand(42).randint(0, 1000000)
    second = MtRand(42).randint(0, 1000000)
    assert first == second
    pool = ObjectPool(factory=lambda: {"tile": True})
    obj = pool.acquire()
    pool.release(obj)
    assert pool.free_count() == 1
    assert pool.acquire() is obj
    vector = ConVector([1, 2])
    vector.append(3)
    assert list(vector) == [1, 2, 3]
