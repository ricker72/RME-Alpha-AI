"""AI Studio version awareness: planner rebind + per-version brush inventory.

Upstream facts: the certified planner brief reads a frozen knowledge DB
(rme_brushes) while materialization uses the agent's material_root snapshot.
Without a rebind on profile switch, AI Studio generates against the previous
pack; without an inventory, models cannot discover 15.30/15.33 content.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from workspace_core.asset_versions import (
    ai_version_context,
    clear_version_caches,
    version_brush_inventory,
)


def test_inventory_1530_names_new_palettes():
    clear_version_caches()
    summary = version_brush_inventory("15.30")
    assert "15.30" in summary
    for name in (
        "New - Helmets", "New - Amulets", "New - Weapons",
        "New - Soul Cores", "New - Creature Products", "New - Other Items",
    ):
        assert name in summary, name
    assert "1415 ids 52977-54755" in summary
    assert "53229" in summary  # examples ride along for citation


def test_inventory_1533_lists_latest_ids():
    clear_version_caches()
    summary = version_brush_inventory("15.33")
    assert "15.33" in summary
    assert "55095" in summary
    assert "55117" in summary


def test_inventory_empty_without_version_or_content():
    clear_version_caches()
    assert version_brush_inventory(None) == ""
    assert version_brush_inventory("bogus") == ""
    assert version_brush_inventory("15.24.95dcf3") == ""


def test_inventory_caches_and_resets():
    clear_version_caches()
    first = version_brush_inventory("15.30")
    assert version_brush_inventory("15.30") == first
    clear_version_caches()
    assert version_brush_inventory("15.30") == first


def test_ai_context_embeds_inventory(monkeypatch):
    import workspace_core.asset_versions as versions

    clear_version_caches()
    monkeypatch.setattr(
        versions, "active_asset_version",
        lambda: {"ok": True, "version": "15.30", "label": "15.30 Summer 2026",
                 "objects": 1, "outfits": 1},
    )
    context = ai_version_context()
    assert context.startswith("[Active client: 15.30 Summer 2026")
    assert "Use only item ids present in this pack." in context
    assert "New - Weapons" in context
    clear_version_caches()


def test_refresh_rebinds_planner_material_root():
    from workspace_core.adapter import BaseWorkspaceEngine

    planner = SimpleNamespace(_query_cache={"q": [1]}, _memory_cache={"m": 1})
    agent = SimpleNamespace(material_root=Path("old-tree"), planner=planner)
    provider = SimpleNamespace(
        refresh=lambda: None,
        manifest=lambda: {},
        appearances_path=Path("appearances-test.dat"),
    )
    fake = SimpleNamespace(
        asset_provider=provider,
        _item_type_catalog=object(),
        _agent_service=agent,
        _versioned_material_root=lambda: Path("resources/data-15.30"),
        _diagnostics=[],
    )
    fake._rebind_planner_material_root = (
        lambda: BaseWorkspaceEngine._rebind_planner_material_root(fake)
    )
    BaseWorkspaceEngine.refresh_asset_profile(fake)
    assert agent.material_root == Path("resources/data-15.30").resolve()
    assert planner._query_cache == {}
    assert planner._memory_cache is None
    assert fake._item_type_catalog is None
    assert any("AI planner rebound" in line for line in fake._diagnostics)


def test_refresh_without_agent_skips_silently():
    from workspace_core.adapter import BaseWorkspaceEngine

    provider = SimpleNamespace(
        refresh=lambda: None,
        manifest=lambda: {"ok": True},
        appearances_path=Path("appearances-test.dat"),
    )
    fake = SimpleNamespace(
        asset_provider=provider,
        _item_type_catalog=None,
        _diagnostics=[],
    )
    fake._rebind_planner_material_root = (
        lambda: BaseWorkspaceEngine._rebind_planner_material_root(fake)
    )
    assert BaseWorkspaceEngine.refresh_asset_profile(fake) == {"ok": True}
