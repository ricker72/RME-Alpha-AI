from dataclasses import dataclass

from workspace_core.material_plan_resolver import resolve_material_families


@dataclass
class Brush:
    id: str
    name: str
    tileset: str
    brush_type: str = "ground"
    enabled: bool = True
    source_file: str = "materials.xml"


def test_materials_resolve_to_certified_brush_families():
    result = resolve_material_families({"ground": "rock", "wall": "stone"}, [
        Brush("ground:rock", "Rock Ground", "Cave"),
        Brush("wall:stone", "Stone Wall", "Dungeon", "wall"),
    ])
    assert result["status"] == "PASS"
    assert result["resolved"]["ground"]["family"] == "ground:rock"


def test_missing_material_role_blocks_resolution():
    assert resolve_material_families({"ground": "lava"}, [])["status"] == "BLOCKED"
