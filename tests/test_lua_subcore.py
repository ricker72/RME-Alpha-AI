"""Lua subcore: sandbox, API reads, atomic writes, manager."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

import pytest

from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack
from workspace_core.lua.api import LuaApi
from workspace_core.lua.engine import LuaEngine
from workspace_core.lua.manager import LuaManager

lupa = pytest.importorskip("lupa")


class _FakeMap:
    def __init__(self, stacks) -> None:
        self._stacks = dict(stacks)

    def get_tile_stack(self, x, y, z):
        return self._stacks[(x, y, z)]

    def get_floor_tile_coords(self, z):
        return tuple(TileCoord(x, y, zz) for (x, y, zz) in self._stacks if zz == z)

    def get_map_bounds(self):
        return (0, 0, 64, 64)

    def get_map_metadata(self):
        return SimpleNamespace(width=64, height=64)

    def capture_edit_snapshot(self, coords):
        return CoreOperationResult(True, "snapshot", {"coords": tuple(coords)})

    def replace_tile_stack(self, stack):
        self._stacks[(stack.coord.x, stack.coord.y, stack.coord.z)] = stack
        return CoreOperationResult(True, "replaced")

    def restore_edit_snapshot(self, payload):
        return CoreOperationResult(True, "restored")

    def commit_edit_transaction(self, payload, label):
        return CoreOperationResult(True, label)


def _services(stacks):
    return SimpleNamespace(
        map=_FakeMap(stacks),
        engine=SimpleNamespace(asset_provider=None),
        editor=SimpleNamespace(
            active_document=None,
            selection_controller=SimpleNamespace(
                get_selection_state=lambda: SimpleNamespace(selected_tiles=()),
                set_selection=lambda coords, floor: SimpleNamespace(selected_tiles=tuple(coords)),
            ),
        ),
    )


def test_sandbox_strips_dangerous_globals():
    engine = LuaEngine()
    result = engine.execute_string("assert(os == nil and io == nil and require == nil)")
    assert result.ok, result.errors


def test_print_captured_and_errors_reported():
    engine = LuaEngine()
    result = engine.execute_string("print('hola', 42)")
    assert result.ok and result.output == ["hola 42"]
    bad = engine.execute_string("esto no es lua (((( ")
    assert not bad.ok and bad.errors


def test_api_reads_map_and_tile():
    stacks = {(10, 10, 7): TileStack(TileCoord(10, 10, 7), ground_id=499, items=({"id": 501},))}
    api = LuaApi(_services(stacks))
    result = LuaEngine().execute_string(
        "t = app.getTile(10, 10, 7)\n"
        "assert(t:ground() == 499)\n"
        "assert(t:items()[0] == 501)\n"
        "assert(app.map:width() == 64)\n",
        api=api.build(),
    )
    assert result.ok, result.errors
    assert api.ops == []


def test_writes_apply_atomically_and_errors_discard():
    stacks = {(10, 10, 7): TileStack(TileCoord(10, 10, 7), ground_id=499, items=())}
    services = _services(stacks)
    manager = LuaManager(services, SimpleNamespace())
    result, report = manager.run_source(
        "app.getTile(10, 10, 7):addItem(1987)\n"
        "app.getTile(10, 10, 7):setGround(500)"
    )
    assert result.ok, result.errors
    assert report.ok and report.ops_applied == 2
    stack = services.map.get_tile_stack(10, 10, 7)
    assert stack.ground_id == 500
    assert [item["id"] for item in stack.items] == [1987]

    result, report = manager.run_source(
        "app.getTile(10, 10, 7):addItem(1988)\nerror('boom')"
    )
    assert not result.ok
    assert report is None
    stack = services.map.get_tile_stack(10, 10, 7)
    assert [item["id"] for item in stack.items] == [1987]


def test_out_of_bounds_ops_skipped():
    stacks = {(10, 10, 7): TileStack(TileCoord(10, 10, 7), ground_id=499, items=())}
    services = _services(stacks)
    manager = LuaManager(services, SimpleNamespace())
    result, report = manager.run_source("app.getTile(9999, 9999, 7):addItem(1987)")
    assert result.ok, result.errors
    assert report.ok is False and "out of bounds" in report.message


def test_manager_discovery_and_enable(tmp_path, monkeypatch):
    monkeypatch.setenv("RME_LUA_SCRIPTS", str(tmp_path))
    (tmp_path / "a.lua").write_text("print('a')", encoding="utf-8")
    (tmp_path / "b.txt").write_text("nope", encoding="utf-8")
    manager = LuaManager(SimpleNamespace(), SimpleNamespace())
    records = manager.discover_scripts()
    assert "a.lua" in [record.name for record in records]
    assert "hello_map.lua" in [record.name for record in records]  # example seed
    record = next(record for record in records if record.name == "a.lua")
    manager.set_script_enabled(record.path, False)
    assert [r for r in manager.discover_scripts() if r.name == "a.lua"][0].enabled is False
    result, _report = manager.run_file(record.path)
    assert not result.ok and "disabled" in result.errors[0]
    manager.set_script_enabled(record.path, True)
    result, report = manager.run_file(record.path)
    assert result.ok and result.output == ["a"]
    assert report.message == "No map changes recorded"


def test_lint_clean_and_flags_problems():
    from panels.lua_studio_hud import lint_lua_source

    assert lint_lua_source("local t = app.getTile(1, 2, 7)\nprint(t:ground())\n") == []
    issues = lint_lua_source("if x then\n  print((1 + 2)\n")
    assert any("bracket" in issue or "block" in issue for issue in issues)
    assert any("unterminated" in issue for issue in lint_lua_source('local s = "abc\n'))


def test_format_normalizes_indent_only():
    from panels.lua_studio_hud import format_lua_source

    out = format_lua_source("function f()\nlocal x=1\nif x then\nprint(x)\nend\nend")
    assert out.split("\n") == [
        "function f()", "    local x=1", "    if x then",
        "        print(x)", "    end", "end",
    ]
    # Content beyond leading whitespace is untouched.
    assert "print(x)" in format_lua_source("print(x)  -- keep")


def test_scan_functions_and_complete_words():
    from panels.lua_studio_hud import LUA_COMPLETE_WORDS, scan_lua_functions

    assert scan_lua_functions("local function foo()\nend\nfunction Bar:baz()\nend") == [
        ("foo", 1), ("Bar:baz", 3),
    ]
    assert {"addItem", "setGround", "getTile", "print", "function"} <= set(LUA_COMPLETE_WORDS)


def test_properties_dialog_fits_tabs():
    from PySide6.QtWidgets import QApplication

    from panels.properties_panel import TilePropertiesDialog
    from workspace_core.interfaces import TileCoord, TileStack

    QApplication.instance() or QApplication([])
    stack = TileStack(TileCoord(1, 2, 7), ground_id=499, items=({"id": 17561},))
    asset = SimpleNamespace(
        get_item_type_info=lambda item_id: {
            "item_id": item_id, "name": "closed door", "readable": False,
            "writeable": False, "allow_dist_read": False, "max_text_length": 0,
            "flag_source": "test",
        }
    )
    map_service = SimpleNamespace(get_tile_stack=lambda x, y, z: stack)
    services = SimpleNamespace(map=map_service, asset=asset)
    dialog = TilePropertiesDialog(services, TileCoord(1, 2, 7))
    try:
        tabs = dialog.findChildren(__import__("PySide6.QtWidgets", fromlist=["QTabWidget"]).QTabWidget)
        assert len(tabs) == 1 and tabs[0].count() == 3
        assert dialog.door_id is not None
        assert dialog.minimumHeight() <= 520
    finally:
        dialog.close()
