"""Hybrid client support — dudantas matrix + appearances-driven filtering."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from workspace_core import hybrid_assets
from workspace_core.hybrid_assets import (
    brush_is_visible,
    dudantas_support_matrix,
    filter_brushes,
    hybrid_summary,
    infer_dudantas_tag,
    scan_client_folder,
    visible_tilesets,
)
from workspace_core.client_assets import (
    find_client_appearances,
    resolve_client_asset_dir,
)


EXPECTED_VERSIONS = {
    "15.25", "15.13", "15.11", "15.00", "14.12",
    "14.05", "13.40", "13.32", "13.21", "13.20",
}


def test_dudantas_matrix_has_ten_versions_without_hashes():
    rows = dudantas_support_matrix()
    assert len(rows) == 10
    assert {row["version"] for row in rows} == EXPECTED_VERSIONS
    for row in rows:
        assert row["source"] == "dudantas"
        assert row["material_tag"] == row["version"]
        assert "sha" not in json.dumps(row).lower()
        assert row["tag"].startswith(row["version"])


def test_infer_dudantas_tag_full_and_bare():
    assert infer_dudantas_tag("tibia-15.25.0a00a0")["version"] == "15.25"
    assert infer_dudantas_tag("client 13.40.93b0a1")["tag"] == "13.40.93b0a1"
    assert infer_dudantas_tag("mis assets 13.20")["version"] == "13.20"
    assert infer_dudantas_tag("carpeta normal") is None


def test_client_discovery_prefers_assets_over_cache(tmp_path):
    root = tmp_path / "client"
    (root / "assets").mkdir(parents=True)
    (root / "cache").mkdir(parents=True)
    (root / "assets" / "appearances-a.dat").write_bytes(b"a")
    (root / "cache" / "appearances-b.dat").write_bytes(b"b")
    matches = find_client_appearances(root)
    assert [path.name for path in matches] == ["appearances-a.dat", "appearances-b.dat"]
    # Conflicting dirs: assets wins for the resolved asset dir.
    assert resolve_client_asset_dir(root).name == "assets"


def test_client_discovery_single_cache_pack(tmp_path):
    root = tmp_path / "tibia-15.25.0a00a0"
    cache = root / "cache"
    cache.mkdir(parents=True)
    (cache / "appearances-1.dat").write_bytes(b"x")
    assert resolve_client_asset_dir(root) == cache
    inventory = scan_client_folder(root)
    assert inventory.asset_dir == str(cache)
    assert [name.replace("\\", "/") for name in inventory.appearances] == (
        ["cache/appearances-1.dat"]
    )
    assert inventory.dudantas_hint == "15.25.0a00a0"


def test_brush_visibility_is_permissive():
    brush = SimpleNamespace(
        brush_type="doodad", item_ids=(100, 200), ground_ids=(),
        wall_ids=(), doodad_ids=(), icon_item_id=100,
    )
    assert brush_is_visible(brush, lambda item_id: item_id == 200) is True
    assert brush_is_visible(brush, lambda item_id: False) is False
    # Brushes without item ids (house/zone/creature tools) always stay.
    tool = SimpleNamespace(
        brush_type="house", item_ids=(), ground_ids=(),
        wall_ids=(), doodad_ids=(), icon_item_id=None,
    )
    assert brush_is_visible(tool, lambda item_id: False) is True
    # No client configured: best-effort keeps everything.
    assert brush_is_visible(brush, None) is True


def test_filter_and_tilesets_hide_empties():
    visible_brush = SimpleNamespace(id="t:a", tileset="items:x", brush_type="doodad",
                                    item_ids=(1,), ground_ids=(), wall_ids=(),
                                    doodad_ids=(), icon_item_id=1)
    hidden_brush = SimpleNamespace(id="t:b", tileset="items:y", brush_type="doodad",
                                   item_ids=(2,), ground_ids=(), wall_ids=(),
                                   doodad_ids=(), icon_item_id=2)
    kept, dropped = filter_brushes(
        [visible_brush, hidden_brush], has_id=lambda item_id: item_id == 1
    )
    assert kept == [visible_brush] and dropped == [hidden_brush]
    tilesets = [
        SimpleNamespace(id="items:x", name="X"),
        SimpleNamespace(id="items:y", name="Y"),
    ]
    assert [t.id for t in visible_tilesets(tilesets, kept)] == ["items:x"]
    summary = hybrid_summary(2, 1, 2, 1, label="test pack")
    assert "1/2 brushes" in summary and "no ids invented" in summary


def test_validator_accepts_complete_otclient_folder(tmp_path, monkeypatch):
    import workspace_core.startup as startup

    root = tmp_path / "tibia-13.40.93b0a1"
    cache = root / "cache"
    cache.mkdir(parents=True)
    (cache / "appearances-xyz.dat").write_bytes(b"payload")
    (cache / "catalog-content.json").write_text(
        json.dumps([{"type": "sprite", "file": "sprites-1.bmp.lzma"}]),
        encoding="utf-8",
    )
    (cache / "sprites-1.bmp.lzma").write_bytes(b"sprites")

    class _FakeProvider:
        def __init__(self, path):
            self._path = path

        def stats(self):
            assert Path(self._path).is_file()
            return {"appearances": 42424}

    monkeypatch.setattr(startup, "AppearanceProvider", _FakeProvider)
    result = startup.AssetValidator().validate(root)
    assert result.ok, result.diagnostics.lines()
    assert Path(str(result.config.asset_folder)) == cache
    assert "CLIENT_ROOT_RESOLVED" in result.diagnostics.events


def test_supported_versions_appends_dudantas_hybrid_rows(monkeypatch, tmp_path):
    import workspace_core.asset_versions as versions

    primary = tmp_path / "primary"
    primary.mkdir()
    monkeypatch.setattr(
        versions, "detect_asset_version",
        lambda folder: {"folder": str(folder), "ok": True, "version": None,
                        "label": Path(folder).name, "source": None,
                        "appearances_sha256": "ab" * 32,
                        "objects": 5, "sprite_sheets": 2},
    )
    import workspace_core.client_assets as client_assets

    monkeypatch.setattr(client_assets, "_preferences", lambda: (None, None))
    monkeypatch.setattr(
        "workspace_core.startup.StartupConfigStore.load",
        lambda self: __import__(
            "workspace_core.startup", fromlist=["StartupConfig"]).StartupConfig(),
    )
    monkeypatch.setenv("RME_AGENT_ASSET_PATH", str(primary))
    monkeypatch.delenv("RME_AGENT_ASSET_PATH_EXTRA", raising=False)
    rows = versions.supported_versions()
    hybrid = [row for row in rows if row.get("state") == "hybrid"]
    assert len(hybrid) == 10
    assert {row["source"] for row in hybrid} == {"dudantas"}
    assert {row["version"] for row in hybrid} == EXPECTED_VERSIONS


def test_hybrid_module_has_no_invented_hashes():
    import re

    text = Path(hybrid_assets.__file__).read_text(encoding="utf-8")
    assert re.search(r"\b[0-9a-f]{64}\b", text) is None
    assert len(text) > 1000
