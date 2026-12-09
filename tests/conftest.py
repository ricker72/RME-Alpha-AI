"""Test-suite bootstrap: clean Qt teardown and client-pack gating.

Two environment problems are handled here:

1. Qt teardown.  Several widgets start background ``QThread``s that are
   normally stopped through ``QApplication.aboutToQuit``; pytest never emits
   that signal, so the wrappers are destroyed while still running and Qt
   aborts the interpreter (CI reports exit 134, Windows 0xC0000409).  The
   session-finish hook below gives those threads a chance to stop before Qt
   tears the process down.

2. Client pack completeness.  A handful of tests assert against real client
   art (sprite sheets, curated 15.30 material ids).  The repository ships the
   ``appearances-*.dat`` and ``catalog-content.json`` needed to *identify* a
   pack, but not the multi-hundred-megabyte ``sprites-*.bmp.lzma`` files, so
   those tests cannot pass on a clean CI checkout (they were previously hidden
   behind ``|| true``).  They are skipped only when no sprite sheet referenced
   by the catalog exists on disk; a developer machine with a full client still
   runs them.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


# Tests that need a complete client install (sprite sheets + curated ids).
CLIENT_PACK_TESTS = frozenset(
    {
        "tests/test_ai_version_inventory.py::test_ai_context_embeds_inventory",
        "tests/test_creature_only_tiles.py::test_bare_creature_renders_pixmap",
        "tests/test_creature_only_tiles.py::test_dict_path_preserves_creature_and_spawn",
        "tests/test_creature_registry.py::test_creature_renders_true_looktype",
        "tests/test_creature_spawn_visibility.py::test_house_tint_respects_houses_layer",
        "tests/test_creature_spawn_visibility.py::test_monsters_and_npcs_toggle_independently",
        "tests/test_creature_spawn_visibility.py::test_special_tint_marks_protection_zone",
        "tests/test_creature_spawn_visibility.py::test_unknown_creature_falls_back_to_197",
        "tests/test_import_export_parity.py::test_export_tilesets_xml_round_trip",
        "tests/test_map_id_audit.py::test_item_ints_render_commands",
        "tests/test_material_appearance_guard.py::test_brush_from_element_flags_unknown_id",
        "tests/test_matrix_audit.py::test_benchmark_smoke",
        "tests/test_npc_maker.py::test_catalogs_vendored",
        "tests/test_npc_maker.py::test_outfits_filtered_to_client_art",
        "tests/test_otbm_walk.py::test_corpus_ids_resolve_in_client",
        "tests/test_outfit_render_parity.py::test_colored_outfit_combines_without_mask",
        "tests/test_outfit_render_parity.py::test_mask_never_drawn_standalone",
        "tests/test_outfit_render_parity.py::test_mount_survives_apply_and_color_ui",
        "tests/test_outfit_render_parity.py::test_mounted_preview_composites_mount_and_rider",
        "tests/test_outfit_render_parity.py::test_unmounted_pose_ignores_floor",
        "tests/test_palette_animation_lights.py::test_icon_frames_animated_item",
        "tests/test_palette_animation_lights.py::test_icon_frames_static_and_unknown",
        "tests/test_palette_animation_lights.py::test_light_not_baked_per_tile_anymore",
        "tests/test_palette_animation_lights.py::test_light_strength_absent_without_lights",
        "tests/test_raw_door_rotate.py::test_raw_covers_shallow_water_borders",
        "tests/test_raw_door_rotate.py::test_rotate_targets_from_items_xml",
        "tests/test_tile_diagnostic_hud.py::test_examine_with_coord_runs_tile_section",
    }
)


def _has_client_sprites() -> bool:
    """True when the active asset root has at least one real sprite sheet."""
    try:
        from workspace_core.client_assets import resolve_asset_root

        root = resolve_asset_root()
        if root is None:
            return False
        root = Path(root)
        catalog = root / "catalog-content.json"
        if not catalog.is_file():
            return False
        entries = json.loads(catalog.read_text(encoding="utf-8"))
    except Exception:
        return False
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("type") != "sprite":
            continue
        name = entry.get("file")
        if not isinstance(name, str) or not name:
            continue
        if (root / name).is_file():
            return True
    return False


def pytest_collection_modifyitems(config, items):
    if _has_client_sprites():
        return
    import pytest

    skip = pytest.mark.skip(
        reason="requires a complete client install (sprite sheets not present)"
    )
    for item in items:
        if item.nodeid.replace("\\", "/") in CLIENT_PACK_TESTS:
            item.add_marker(skip)


def pytest_sessionfinish(session, exitstatus):
    import gc

    try:
        from PySide6.QtCore import QThread

        for obj in gc.get_objects():
            try:
                if isinstance(obj, QThread) and obj.isRunning():
                    obj.quit()
                    obj.wait(3000)
            except RuntimeError:
                continue
    except Exception:
        pass
