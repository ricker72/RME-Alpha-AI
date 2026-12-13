from types import SimpleNamespace

from generation_integration import blocks_from_diff


def test_blocks_are_derived_from_real_diff_coordinates():
    entries = [
        SimpleNamespace(coord=SimpleNamespace(x=160, y=160, z=7)),
        SimpleNamespace(coord=SimpleNamespace(x=161, y=160, z=7)),
        SimpleNamespace(coord=SimpleNamespace(x=400, y=320, z=7)),
    ]
    blocks = blocks_from_diff(SimpleNamespace(entries=entries))
    assert len(blocks) == 2
    assert sum(block.affected_tiles for block in blocks) == 3
    assert all(block.block_id.startswith("review-") for block in blocks)
