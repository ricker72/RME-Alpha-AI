"""Hybrid planner/decoder: any appearances-*.dat + version-matched materials."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from workspace_core.asset_versions import clear_version_caches, version_brush_inventory
from workspace_core.hybrid_assets import brush_is_visible


def _brush(brush_id, tileset, item_ids, brush_type="doodad"):
    return SimpleNamespace(
        id=brush_id, name=brush_id, tileset=tileset, category="doodad",
        brush_type=brush_type, material_type=brush_type, item_ids=tuple(item_ids),
        ground_ids=(), border_ids=(), wall_ids=(), doodad_ids=tuple(item_ids),
        icon_item_id=item_ids[0] if item_ids else None, enabled=True,
        diagnostics=(), source_file="test.xml", parameters={},
    )


def test_version_definitions_hide_pack_absent_brushes(monkeypatch):
    from workspace_core.editor.brush_database import BrushDatabase

    catalog = SimpleNamespace(
        brushes=[
            _brush("t:old", "doodad:x", (100,)),
            _brush("t:new", "doodad:y", (200,)),
        ],
        pages=(), tilesets=(), diagnostics=(), material_files_loaded=1,
        raw_fallback_count=0,
    )
    monkeypatch.setattr(
        "workspace_core.editor.rme_material_loader.RmeMaterialLoader.load",
        lambda self: catalog,
    )
    monkeypatch.setattr(
        "workspace_core.hybrid_assets.shared_appearance_check",
        lambda: (lambda item_id: int(item_id) == 100),
    )
    # BrushDatabase imports shared_appearance_check at init; patch the source.
    import workspace_core.hybrid_assets as hybrid

    monkeypatch.setattr(hybrid, "shared_appearance_check",
                        lambda: (lambda item_id: int(item_id) == 100))
    services = SimpleNamespace(engine=SimpleNamespace(asset_provider=None))
    database = BrushDatabase(services)
    visible = database.version_brush_definitions()
    assert [brush.id for brush in visible] == ["t:old"]
    assert len(database.all_brush_definitions()) == 2  # unfiltered view intact
    status = database.hybrid_status()
    assert status["filtered"] is True
    assert status["visible_brushes"] == 1 and status["hidden_brushes"] == 1


def test_planner_resolves_against_version_view(monkeypatch):
    from workspace_core.material_plan_resolver import resolve_material_families

    brushes = [_brush("grass-mix", "terrain:a", (100,), brush_type="ground")]
    result = resolve_material_families({"ground": "grass"}, brushes)
    assert result["status"] == "PASS"
    hidden = [b for b in brushes if not brush_is_visible(b, lambda i: False)]
    assert hidden
    visible = [b for b in brushes if brush_is_visible(b, lambda i: True)]
    assert resolve_material_families({"ground": "grass"}, visible)["status"] == "PASS"
    assert resolve_material_families({"ground": "grass"}, [])["status"] == "BLOCKED"


def test_inventory_unknown_version_reports_hybrid_line(monkeypatch, tmp_path):
    import workspace_core.asset_versions as versions

    monkeypatch.setattr(
        versions, "load_version_table",
        lambda: ({"appearances_sha256": "0" * 64, "version": "15.30",
                  "label": "15.30", "source": "curated"},),
    )
    monkeypatch.setattr(
        versions, "active_asset_version",
        lambda: {"ok": True, "version": None, "hybrid_hint": "15.25.0a00a0",
                 "label": "tibia-15.25 (15.25.0a00a0 hybrid)",
                 "objects": 40000, "outfits": 1000},
    )
    monkeypatch.setattr(
        "workspace_core.hybrid_assets.shared_appearance_check",
        lambda: (lambda item_id: True),
    )
    clear_version_caches()
    summary = version_brush_inventory("15.25.0a00a0")
    assert "Hybrid pack (15.25.0a00a0)" in summary
    assert "cite only pack-present ids" in summary
    clear_version_caches()


def test_inventory_curated_versions_unchanged():
    clear_version_caches()
    assert version_brush_inventory(None) == ""
    assert version_brush_inventory("bogus") == ""
    assert version_brush_inventory("15.24.95dcf3") == ""


def test_decode_client_pack_blocked_without_dat(tmp_path):
    from workspace_core.ai_decoder import decode_client_pack

    result = decode_client_pack(tmp_path)
    assert result["status"] == "BLOCKED"
    assert "appearances" in result["reason"]


def test_decode_client_pack_reads_cache_layout(tmp_path, monkeypatch):
    import workspace_core.ai_decoder as decoder

    root = tmp_path / "tibia-13.40.93b0a1"
    cache = root / "cache"
    cache.mkdir(parents=True)
    (cache / "appearances-x.dat").write_bytes(b"payload")
    monkeypatch.setattr(
        decoder, "decode_appearances",
        lambda path: {"status": "PASS", "appearance_count": 7},
    )
    result = decoder.decode_client_pack(root)
    assert result["status"] == "PASS"
    assert result["asset_dir"] == str(cache)
    assert result["dudantas_hint"] == "13.40.93b0a1"
    assert result["appearance_count"] == 7


def test_inventory_client_assets_resolves_nested_catalog(tmp_path):
    from workspace_core.client_asset_decoder import inventory_client_assets

    root = tmp_path / "client"
    assets = root / "assets"
    assets.mkdir(parents=True)
    (assets / "appearances-a.dat").write_bytes(b"a")
    (assets / "catalog-content.json").write_text("[]", encoding="utf-8")
    report = inventory_client_assets(root)
    assert report["asset_dir"] == str(assets)
    assert report["catalog"] is not None
    assert len(report["appearances"]) == 1
    assert report["planner_contract"]["appearance_flags_are_authoritative"] is True
