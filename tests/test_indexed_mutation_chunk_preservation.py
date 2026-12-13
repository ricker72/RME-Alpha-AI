from pathlib import Path

import pytest

from workspace_core.client_assets import resolve_appearances_file
from workspace_core.adapter import CertifiedCoreAdapter
from workspace_core.interfaces import TileCoord, TileStack


def test_indexed_chunk_read_does_not_overwrite_pending_mutation():
    world = Path("extracted_world/world/maps_extracted/blue_valley.otbm")
    if not world.is_file() or resolve_appearances_file() is None:
        pytest.skip("requires the bundled indexed OTBM and an official appearances pack")

    engine = CertifiedCoreAdapter()
    assert engine.open_otbm(str(world)).ok
    coord = TileCoord(32189, 32291, 6)
    snapshot = engine.capture_edit_snapshot((coord,))
    assert snapshot.ok
    changed = engine.replace_tile_stack(TileStack(coord, ground_id=870))
    assert changed.ok

    chunk = engine.get_map_chunk(32160, 32256, 6, 64, 64)

    assert chunk.tiles
    assert engine.get_tile_stack(coord.x, coord.y, coord.z).ground_id == 870
    assert any(tile.coord == coord and tile.ground_id == 870 for tile in chunk.tiles)
