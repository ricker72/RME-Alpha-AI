"""Find Monster by name (RME OnSearchForMonster parity)."""
from __future__ import annotations

from types import SimpleNamespace

from workspace_core.editor.controller import EditorController
from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack


class _FakeMap:
    def __init__(self, stacks) -> None:
        self._stacks = dict(stacks)

    def get_current_floor(self) -> int:
        return 7

    def get_visible_bounds(self):
        return (0, 0, 64, 64)

    def get_floor_tile_coords(self, z: int):
        return tuple(TileCoord(x, y, zz) for (x, y, zz) in self._stacks if zz == z)

    def get_tile_stack(self, x: int, y: int, z: int) -> TileStack:
        return self._stacks[(x, y, z)]


def _controller(stacks):
    services = SimpleNamespace(
        map=_FakeMap(stacks),
        engine=SimpleNamespace(asset_provider=None),
    )
    return EditorController(services)


def test_find_monsters_matches_case_insensitive():
    stacks = {
        (0, 0, 7): TileStack(TileCoord(0, 0, 7), creature={"name": "Rat", "kind": "monster"}),
        (1, 0, 7): TileStack(TileCoord(1, 0, 7), creature={"name": "Quentin", "kind": "npc"}),
        (2, 0, 7): TileStack(TileCoord(2, 0, 7), creature={"name": "RAT", "kind": "monster"}),
    }
    result = _controller(stacks).find_monsters_by_name("  rat ")
    assert result.ok, result.message
    assert {(c.x, c.y) for c in result.payload} == {(0, 0), (2, 0)}


def test_find_monsters_reports_missing_name():
    stacks = {(0, 0, 7): TileStack(TileCoord(0, 0, 7), creature={"name": "Rat", "kind": "monster"})}
    controller = _controller(stacks)
    assert controller.find_monsters_by_name("Dragon").ok is False
    assert controller.find_monsters_by_name("   ").ok is False


def test_find_monsters_respects_result_cap(monkeypatch):
    stacks = {
        (x, 0, 7): TileStack(TileCoord(x, 0, 7), creature={"name": "Rat", "kind": "monster"})
        for x in range(10)
    }
    controller = _controller(stacks)
    monkeypatch.setattr(EditorController, "MAX_FIND_MONSTER_RESULTS", 3)
    result = controller.find_monsters_by_name("rat")
    assert result.ok is True
    assert len(result.payload) == 3
    assert "limit" in result.message
