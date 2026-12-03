from workspace_core.construction_layers import compile_construction_layers


def test_construction_layers_are_ordered():
    result = compile_construction_layers(
        {"layers": ["ground", "walls", "doodads", "gameplay_metadata"]},
        {"ground": {"family": "ground:rock"}, "wall": {"family": "wall:stone"}},
    )
    assert result["status"] == "PASS"


def test_out_of_order_layers_block():
    result = compile_construction_layers({"layers": ["doodads", "ground"]}, {"ground": {}})
    assert result["status"] == "BLOCKED"
