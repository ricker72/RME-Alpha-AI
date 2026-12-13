import pytest

from workspace_core.semantic_planner_compiler import compile_for_materialization


def _plan():
    return {"intent": {"type": "dungeon"}, "area_analysis": {"status": "PASS"},
            "blueprint": {"rooms": [{"role": "entry"}], "layers": ["ground", "walls"]}, "materials": {"ground": "rock", "wall": "stone"},
            "gameplay": {"routes": ["entry->hall"]}, "validation": {"required": ["reachable"]}}


def test_compiler_requires_all_phases():
    compiled = compile_for_materialization(_plan())
    assert compiled.materialization_ready
    assert compiled.phase_status["materialization"] == "READY"


def test_compiler_blocks_concrete_material_ids():
    value = _plan()
    value["materials"] = {"ground_id": 123}
    with pytest.raises(ValueError):
        compile_for_materialization(value)
