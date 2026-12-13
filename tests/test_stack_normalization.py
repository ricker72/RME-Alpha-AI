"""Regresión de normalización de stacks propuestos por el planner certificado.

Cubre el fallo del reporte de usuario "se genera la idea pero no se pinta":
el materializador certificaba stacks verbatim del OTBM generado y el gate
visual bloqueaba el commit completo (22 defectos -> rollback atómico).
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtGui import QImage  # noqa: E402

from workspace_core.adapter import WORKSPACE_ROOT, resolve_certified_core_root  # noqa: E402
from workspace_core.asset_versions import active_material_root  # noqa: E402
from workspace_core.client_assets import resolve_appearances_file  # noqa: E402
from workspace_core.editor.stack_normalizer import (  # noqa: E402
    normalize_changes,
    normalize_tile_stack,
)
from workspace_core.interfaces import TileCoord, TileState, TileStack  # noqa: E402

_CORE_ROOT = str(resolve_certified_core_root(WORKSPACE_ROOT))
if _CORE_ROOT not in sys.path:
    sys.path.insert(0, _CORE_ROOT)
# Test-only shim: the workspace ships a minimal stub package also named `core`
# (with its own world_generator), and other test modules may have imported it
# first. Production instead raises a collision error, but here the certified
# package must win, so every stale workspace `core*` module is evicted.
for _name in [key for key in list(sys.modules) if key == "core" or key.startswith("core.")]:
    _loaded = sys.modules[_name]
    _file = str(getattr(_loaded, "__file__", "") or "")
    if _file and "agente_rme" not in _file:
        del sys.modules[_name]
from core.editor.item_type_flags import RMEItemTypeCatalog  # noqa: E402

CATALOG = RMEItemTypeCatalog.load(
    _CORE_ROOT,
    appearances_path=resolve_appearances_file(),
    material_root=active_material_root(WORKSPACE_ROOT),
)


def _find_examples() -> tuple[int, int, int]:
    """Devuelve (ground_certificado, item_no_ground, otro_no_ground)."""
    ground = non_ground_a = non_ground_b = None
    for item_id in range(100, 20000):
        entry = CATALOG.get(item_id)
        if getattr(entry, "flag_source", "unknown") == "unknown":
            continue
        is_ground = bool(getattr(entry, "is_ground", False))
        if ground is None and is_ground:
            ground = item_id
        elif not is_ground and not getattr(entry, "is_border", False) and not getattr(entry, "is_wall", False):
            if non_ground_a is None:
                non_ground_a = item_id
            elif non_ground_b is None:
                non_ground_b = item_id
                break
    assert ground is not None and non_ground_a is not None and non_ground_b is not None
    return ground, non_ground_a, non_ground_b


GROUND, NON_GROUND_A, NON_GROUND_B = _find_examples()


def test_sort_items_reuses_certified_order():
    ordered = tuple(CATALOG.sort_items([NON_GROUND_A, NON_GROUND_B]))
    stack = TileStack(coord=TileCoord(1, 2, 7), ground_id=GROUND, items=(NON_GROUND_A, NON_GROUND_B))
    normalized, diagnostics = normalize_tile_stack(stack, CATALOG)
    assert normalized.items == ordered
    assert "reordered_items" in diagnostics or ordered == (NON_GROUND_A, NON_GROUND_B)
    assert normalized.ground_id == GROUND


def test_non_ground_in_ground_slot_promotes_real_ground():
    stack = TileStack(
        coord=TileCoord(3, 4, 7),
        ground_id=NON_GROUND_A,
        items=(GROUND, NON_GROUND_B),
    )
    normalized, diagnostics = normalize_tile_stack(stack, CATALOG)
    assert normalized.ground_id == GROUND
    assert NON_GROUND_A in normalized.items
    assert GROUND not in normalized.items
    assert any(d.startswith("relayered_ground") for d in diagnostics)


def test_non_ground_without_ground_alternative_stays():
    stack = TileStack(coord=TileCoord(5, 6, 7), ground_id=NON_GROUND_A, items=())
    normalized, diagnostics = normalize_tile_stack(stack, CATALOG)
    assert normalized == stack
    assert any(d.startswith("left_blocked") for d in diagnostics)


def test_valid_stack_is_idempotent():
    ordered = tuple(CATALOG.sort_items([NON_GROUND_B, NON_GROUND_A]))
    stack = TileStack(coord=TileCoord(7, 8, 7), ground_id=GROUND, items=ordered)
    normalized, diagnostics = normalize_tile_stack(stack, CATALOG)
    assert normalized == stack
    assert diagnostics == ()


def test_empty_alpha_is_warning_not_error():
    loop = _loop()
    tile = TileState(coord=TileCoord(9, 9, 7), ground_sprite=None, item_count=0, walkable=True, ground_id=GROUND)
    transparent = QImage(32, 32, QImage.Format_ARGB32)
    transparent.fill(0)

    class _FakePixmap:
        def isNull(self):
            return False

        def toImage(self):
            return transparent

    class _RenderResult:
        pixmap = _FakePixmap()
        diagnostics = ()

    defects = loop._inspect_tile(tile, _RenderResult(), (0, 0, 7))
    codes = {d.code: d.severity for d in defects}
    assert codes.get("EMPTY_ALPHA") == "warning"


def test_dict_items_are_sorted_without_inventing_ids():
    item_a = {"item_id": NON_GROUND_A}
    item_b = {"item_id": NON_GROUND_B}
    stack = TileStack(coord=TileCoord(11, 12, 7), ground_id=GROUND, items=(item_a, item_b))
    normalized, diagnostics = normalize_tile_stack(stack, CATALOG)
    expected = tuple(CATALOG.sort_items([NON_GROUND_A, NON_GROUND_B]))
    assert [item["item_id"] for item in normalized.items] == list(expected)
    assert normalized.items[0] is (item_a if expected[0] == NON_GROUND_A else item_b)
    assert normalized.ground_id == GROUND


def test_dict_items_ground_promotion_stays_fail_closed():
    stack = TileStack(
        coord=TileCoord(13, 14, 7),
        ground_id=NON_GROUND_A,
        items=({"item_id": GROUND},),
    )
    normalized, diagnostics = normalize_tile_stack(stack, CATALOG)
    assert normalized == stack
    assert any(d.startswith("left_blocked") for d in diagnostics)


def test_level_fallback_ground_relayers_stairs_like_stack():
    stack = TileStack(coord=TileCoord(15, 16, 7), ground_id=NON_GROUND_A, items=())
    normalized, diagnostics = normalize_tile_stack(stack, CATALOG, fallback_ground=GROUND)
    assert normalized.ground_id == GROUND
    assert normalized.items == (NON_GROUND_A,)
    assert any("(level fallback)" in d for d in diagnostics)


def test_fallback_requires_certified_real_ground():
    stack = TileStack(coord=TileCoord(17, 18, 7), ground_id=NON_GROUND_A, items=())
    normalized, diagnostics = normalize_tile_stack(stack, CATALOG, fallback_ground=NON_GROUND_B)
    assert normalized == stack
    assert any(d.startswith("left_blocked") for d in diagnostics)


def test_normalize_changes_counts_and_rewrites():
    bad_ground = {"x": 1, "y": 2, "z": 7, "after": TileStack(coord=TileCoord(1, 2, 7), ground_id=NON_GROUND_A, items=(GROUND,))}
    stairs = {"x": 3, "y": 4, "z": 7, "after": TileStack(coord=TileCoord(3, 4, 7), ground_id=NON_GROUND_A, items=())}
    other_level = {"x": 5, "y": 6, "z": 8, "after": TileStack(coord=TileCoord(5, 6, 8), ground_id=NON_GROUND_A, items=())}
    ok = {"x": 7, "y": 8, "z": 7, "after": TileStack(coord=TileCoord(7, 8, 7), ground_id=GROUND, items=())}
    changes, summary = normalize_changes([bad_ground, stairs, other_level, ok], CATALOG)
    assert changes[0]["after"].ground_id == GROUND
    assert changes[1]["after"].ground_id == GROUND
    assert changes[1]["after"].items == (NON_GROUND_A,)
    assert changes[2]["after"] == other_level["after"]
    assert summary["relayered_ground"] == 2
    assert summary["left_blocked"] == 1
    assert summary["reordered_items"] == 0


def _loop():
    from workspace_core.editor.viewport_visual_feedback import ViewportVisualFeedbackLoop

    class _FakeMap:
        def get_map_chunk(self, *args, **kwargs):  # pragma: no cover - not used here
            raise AssertionError("get_map_chunk no debe llamarse en _inspect_tile")

    return ViewportVisualFeedbackLoop(_FakeMap())
