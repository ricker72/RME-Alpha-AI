"""Map Cleanup + Remove Corpses (RME Tools parity)."""
from __future__ import annotations

from types import SimpleNamespace

from workspace_core.editor.controller import EditorController
from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack


class _FakeMap:
    def __init__(self, stacks: dict[tuple[int, int, int], TileStack]) -> None:
        self._stacks = dict(stacks)
        self.modified_cleared = False

    def get_current_floor(self) -> int:
        return 7

    def get_visible_bounds(self):
        return (0, 0, 64, 64)

    def erase_tiles(self, coords):
        for coord in coords:
            self._stacks.pop((coord.x, coord.y, coord.z), None)
        return CoreOperationResult(True, f"Erased {len(tuple(coords))} tile(s)")

    def clear_modified_state(self):
        self.modified_cleared = True
        return CoreOperationResult(True, "Modified state cleared")

    def get_floor_tile_coords(self, z: int):
        return tuple(
            TileCoord(x, y, zz) for (x, y, zz) in self._stacks if zz == z
        )

    def get_tile_stack(self, x: int, y: int, z: int) -> TileStack:
        return self._stacks[(x, y, z)]

    def capture_edit_snapshot(self, coords):
        return CoreOperationResult(True, "snapshot", {"coords": tuple(coords)})

    def replace_tile_stack(self, stack: TileStack):
        key = (stack.coord.x, stack.coord.y, stack.coord.z)
        self._stacks[key] = stack
        return CoreOperationResult(True, "replaced")

    def commit_edit_transaction(self, payload, label: str):
        return CoreOperationResult(True, label)


def _services(stacks):
    return SimpleNamespace(
        map=_FakeMap(stacks),
        engine=SimpleNamespace(asset_provider=None),
        metadata=_FakeMetadata(),
    )


class _FakeMetadata:
    def __init__(self) -> None:
        self.towns: list[dict] = []
        self.houses: list[dict] = []

    def list_records(self, kind: str):
        return list(self.towns if kind == "towns" else self.houses)

    def delete_record(self, kind: str, record_id: int):
        store = self.towns if kind == "towns" else self.houses
        for index, record in enumerate(store):
            if int(record.get("id", 0) or 0) == int(record_id):
                store.pop(index)
                return CoreOperationResult(True, "deleted")
        return CoreOperationResult(False, "unknown id")


def _controller(stacks):
    return EditorController(_services(stacks))


def test_clean_invalid_items_drops_unknown_ids(monkeypatch):
    import workspace_core.hybrid_assets as hybrid

    monkeypatch.setattr(hybrid, "shared_appearance_check", lambda: (lambda i: int(i) != 9999))
    stacks = {
        (0, 0, 7): TileStack(TileCoord(0, 0, 7), ground_id=499, items=({"id": 499}, {"id": 9999})),
        (1, 0, 7): TileStack(TileCoord(1, 0, 7), ground_id=499, items=({"id": 499},)),
    }
    controller = _controller(stacks)
    result = controller.clean_invalid_items()
    assert result.ok, result.message
    assert "1 invalid" in result.message
    remaining = controller.services.map.get_tile_stack(0, 0, 7)
    assert [item["id"] for item in remaining.items] == [499]
    assert remaining.ground_id == 499


def test_clean_invalid_items_reports_clean_map(monkeypatch):
    import workspace_core.hybrid_assets as hybrid

    monkeypatch.setattr(hybrid, "shared_appearance_check", lambda: (lambda i: True))
    stacks = {(0, 0, 7): TileStack(TileCoord(0, 0, 7), ground_id=499, items=({"id": 499},))}
    controller = _controller(stacks)
    result = controller.clean_invalid_items()
    assert result.ok is False


def test_remove_corpses_skips_complex_items():
    stacks = {
        (0, 0, 7): TileStack(TileCoord(0, 0, 7), ground_id=499, items=()),
    }
    controller = _controller(stacks)
    corpse_ids = controller.brush_database.corpse_item_ids()
    assert corpse_ids, "Corpses tileset must resolve ids"
    victim = sorted(corpse_ids)[0]
    stacks[(1, 0, 7)] = TileStack(TileCoord(1, 0, 7), ground_id=499, items=({"id": victim},))
    stacks[(2, 0, 7)] = TileStack(
        TileCoord(2, 0, 7), ground_id=499,
        items=({"id": victim, "action_id": 1000},),
    )
    controller.services.map._stacks.update(
        {(1, 0, 7): stacks[(1, 0, 7)], (2, 0, 7): stacks[(2, 0, 7)]}
    )
    result = controller.remove_corpses_on_map()
    assert result.ok, result.message
    assert controller.services.map.get_tile_stack(1, 0, 7).items == ()
    assert len(controller.services.map.get_tile_stack(2, 0, 7).items) == 1


def test_remove_corpses_reports_empty_map():
    stacks = {(0, 0, 7): TileStack(TileCoord(0, 0, 7), ground_id=499, items=({"id": 499},))}
    controller = _controller(stacks)
    assert 499 not in controller.brush_database.corpse_item_ids()
    result = controller.remove_corpses_on_map()
    assert result.ok is False


def test_remove_unreachable_tiles_deletes_isolated_blockers():
    stacks = {
        (0, 0, 7): TileStack(TileCoord(0, 0, 7), ground_id=499, items=(), walkable=True),
        (500, 500, 7): TileStack(TileCoord(500, 500, 7), ground_id=499, items=(), walkable=False),
    }
    services = _services(stacks)
    controller = EditorController(services)
    result = controller.remove_unreachable_tiles()
    assert result.ok, result.message
    assert (500, 500, 7) not in services.map._stacks
    assert (0, 0, 7) in services.map._stacks


def test_remove_unreachable_tiles_reports_connected_map():
    stacks = {(0, 0, 7): TileStack(TileCoord(0, 0, 7), ground_id=499, items=(), walkable=True)}
    controller = _controller(stacks)
    result = controller.remove_unreachable_tiles()
    assert result.ok is False


def test_clear_invalid_houses_deletes_record_and_unassigns_tiles():
    stacks = {
        (0, 0, 7): TileStack(TileCoord(0, 0, 7), ground_id=499, items=(), house_id=10),
        (1, 0, 7): TileStack(TileCoord(1, 0, 7), ground_id=499, items=(), house_id=11),
    }
    services = _services(stacks)
    services.metadata.towns = [{"id": 1, "town_id": 1, "name": "Town"}]
    services.metadata.houses = [
        {"id": 100, "house_id": 10, "town_id": 1, "name": "Good"},
        {"id": 101, "house_id": 11, "town_id": 99, "name": "Orphan"},
    ]
    controller = EditorController(services)
    result = controller.clear_invalid_houses()
    assert result.ok, result.message
    assert [house["house_id"] for house in services.metadata.houses] == [10]
    assert services.map.get_tile_stack(1, 0, 7).house_id is None
    assert services.map.get_tile_stack(0, 0, 7).house_id == 10


def test_clear_invalid_houses_reports_clean_map():
    stacks = {(0, 0, 7): TileStack(TileCoord(0, 0, 7), ground_id=499, items=(), house_id=10)}
    services = _services(stacks)
    services.metadata.towns = [{"id": 1, "town_id": 1, "name": "Town"}]
    services.metadata.houses = [{"id": 100, "house_id": 10, "town_id": 1, "name": "Good"}]
    controller = EditorController(services)
    result = controller.clear_invalid_houses()
    assert result.ok is False


def test_clear_modified_state():
    stacks = {(0, 0, 7): TileStack(TileCoord(0, 0, 7), ground_id=499, items=())}
    services = _services(stacks)
    controller = EditorController(services)
    result = controller.clear_modified_state()
    assert result.ok, result.message
    assert services.map.modified_cleared is True
