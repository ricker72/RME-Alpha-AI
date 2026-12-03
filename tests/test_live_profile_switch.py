"""Live profile switch sin reinicio: provider, engine, editor, services."""
from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest


def _varint(value: int) -> bytes:
    output = bytearray()
    while True:
        chunk = value & 0x7F
        value >>= 7
        if value:
            output.append(chunk | 0x80)
        else:
            output.append(chunk)
            return bytes(output)


def _field_varint(number: int, value: int) -> bytes:
    return _varint((number << 3) | 0) + _varint(value)


def _field_bytes(number: int, payload: bytes) -> bytes:
    return _varint((number << 3) | 2) + _varint(len(payload)) + payload


def _appearance_payload(appearance_id: int, sprite_ids: tuple[int, ...]) -> bytes:
    info = _field_varint(1, 1) + _field_varint(4, 1)
    for sprite_id in sprite_ids:
        info += _field_varint(5, sprite_id)
    group = _field_bytes(3, info)
    return _field_varint(1, appearance_id) + _field_bytes(2, group)


def _make_pack(folder: Path, appearances: dict[int, tuple[int, ...]]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    payload = b"".join(
        _field_bytes(1, _appearance_payload(appearance_id, sprite_ids))
        for appearance_id, sprite_ids in appearances.items()
    )
    dat = folder / "appearances-test.dat"
    dat.write_bytes(payload)
    (folder / "catalog-content.json").write_text(
        json.dumps(
            [
                {
                    "type": "sprite",
                    "file": "sheet-sprite-0.bmp",
                    "spritetype": 0,
                    "firstspriteid": 0,
                    "lastspriteid": 99,
                }
            ]
        ),
        encoding="utf-8",
    )
    (folder / "sheet-sprite-0.bmp").write_bytes(b"")
    return dat


@pytest.fixture()
def pack_a(tmp_path):
    folder = tmp_path / "pack-a"
    _make_pack(folder, {100: (7,)})
    return folder


@pytest.fixture()
def pack_b(tmp_path):
    folder = tmp_path / "pack-b"
    _make_pack(folder, {100: (7,), 55095: (9,)})
    return folder


class _SwitchEngine:
    """Null engine + catalog hook so WorkspaceServices builds headless."""

    def __new__(cls):
        from workspace_core.adapter import NullCoreEngine

        class _Engine(NullCoreEngine):
            def get_item_type_catalog(self):
                return None

        return _Engine()


def _restore_env(monkeypatch):
    monkeypatch.setenv("RME_AGENT_ASSET_PATH", os.environ.get("RME_AGENT_ASSET_PATH", ""))
    monkeypatch.setenv("RME_AGENT_APPEARANCES_PATH", os.environ.get("RME_AGENT_APPEARANCES_PATH", ""))


def test_provider_refresh_rebinds_pack(monkeypatch, pack_a, pack_b):
    from workspace_core import client_assets
    from workspace_core.adapter import AssetProvider

    monkeypatch.setattr(client_assets, "_preferences", lambda: (None, None))
    provider = AssetProvider(pack_a)
    assert provider.appearances_path.name == "appearances-test.dat"
    assert provider._appearance_provider.stats()["appearances"] == 1

    monkeypatch.setenv("RME_AGENT_ASSET_PATH", str(pack_b))
    monkeypatch.delenv("RME_AGENT_APPEARANCES_PATH", raising=False)
    provider.refresh()
    assert provider.asset_root == pack_b
    assert provider._appearance_provider.stats()["appearances"] == 2
    assert "appearances-test.dat" in provider.manifest()["appearances"]


def test_null_engine_refresh_reloads_catalog(monkeypatch, pack_a, pack_b):
    from workspace_core import client_assets
    from workspace_core.adapter import AssetProvider, NullCoreEngine

    monkeypatch.setattr(client_assets, "_preferences", lambda: (None, None))
    engine = NullCoreEngine(AssetProvider(pack_a))
    assert engine.get_item_type_info(100)["item_id"] == 100
    monkeypatch.setenv("RME_AGENT_ASSET_PATH", str(pack_b))
    monkeypatch.delenv("RME_AGENT_APPEARANCES_PATH", raising=False)
    manifest = engine.refresh_asset_profile()
    assert manifest["asset_root"] == str(pack_b)
    assert engine.get_item_type_info(55095)["item_id"] == 55095


def test_editor_refresh_rebuilds_catalog(monkeypatch, tmp_path):
    import workspace_core.services as services_module
    from workspace_core.services import WorkspaceServices
    from workspace_core.adapter import NullCoreEngine

    monkeypatch.setenv("RME_AGENT_ASSET_PATH", str(tmp_path))
    monkeypatch.delenv("RME_AGENT_APPEARANCES_PATH", raising=False)
    services = WorkspaceServices(_SwitchEngine())
    editor = services.editor
    old_database = editor.brush_database
    old_rule = old_database._rule_engine
    summary = editor.refresh_material_catalog()
    assert editor.brush_database is not old_database
    assert editor.brush_database._rule_engine is not old_rule
    assert editor.border_solver is not None
    assert editor.doodad_brush_engine is not None
    assert editor.structural_brush_engine is not None
    assert editor.tileset_manager is not None
    assert summary["brushes"] >= 0
    assert services_module.WorkspaceServices is not None


def test_switch_asset_profile_end_to_end(monkeypatch, tmp_path, pack_a, pack_b):
    from workspace_core import client_assets
    from workspace_core.adapter import NullCoreEngine
    from workspace_core.services import WorkspaceServices
    from workspace_core.startup import StartupConfigStore

    monkeypatch.setattr(client_assets, "_preferences", lambda: (None, None))

    store_path = tmp_path / "startup_assets.json"
    store = StartupConfigStore(store_path)
    from workspace_core.startup import StartupConfig

    store.save(StartupConfig(asset_folder=pack_a))
    monkeypatch.setenv("RME_AGENT_ASSET_PATH", str(pack_a))
    monkeypatch.delenv("RME_AGENT_APPEARANCES_PATH", raising=False)
    services = WorkspaceServices(_SwitchEngine())
    result = services.switch_asset_profile(pack_b, store=store)
    assert result.ok, result.message
    assert "no restart" in result.message
    assert result.payload["version"] is None  # synthetic hash, honestly unidentified
    saved = store.load()
    assert Path(saved.asset_folder) == pack_b
    assert str(pack_a) in saved.asset_profiles
    assert os.environ.get("RME_AGENT_ASSET_PATH") == str(pack_b)
    assert services.engine.asset_provider.asset_root == pack_b


def test_switch_rejects_invalid_folder(tmp_path):
    from workspace_core.adapter import NullCoreEngine
    from workspace_core.services import WorkspaceServices
    from workspace_core.startup import StartupConfigStore

    services = WorkspaceServices(_SwitchEngine())
    result = services.switch_asset_profile(
        tmp_path / "missing", store=StartupConfigStore(tmp_path / "s.json")
    )
    assert not result.ok


@pytest.mark.skipif(sys.platform != "win32", reason="Rutas de assets de Windows del desarrollador")
def test_two_version_renderers_coexist(monkeypatch):
    from workspace_core import client_assets
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    monkeypatch.setattr(client_assets, "_preferences", lambda: (None, None))
    old_pack = Path(r"C:\Users\samatha\OneDrive\Desktop\15.24 localhost\assets")
    new_pack = Path(r"C:\Users\samatha\OneDrive\Desktop\assets")
    if not old_pack.is_dir() or next(new_pack.glob("appearances-*.dat"), None) is None:
        pytest.skip("packs reales ausentes")

    monkeypatch.setenv("RME_AGENT_ASSET_PATH", str(old_pack))
    monkeypatch.delenv("RME_AGENT_APPEARANCES_PATH", raising=False)
    renderer_old = create_tile_renderer(None)
    assert "ee339aff" in renderer_old.appearance_provider.appearances_path.name
    # 52977 solo existe en el pack 15.30 (diff medido), no en 15.24.
    assert renderer_old.appearance_resolver.resolve(52977) is None
    renderer_new = create_tile_renderer(new_pack)
    appearance = renderer_new.appearance_resolver.resolve(52977)
    assert appearance is not None

    import os as _os

    _os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from workspace_core.interfaces import TileCoord, TileStack
    from workspace_core.rendering.render_context import RenderContext

    stack = TileStack(coord=TileCoord(1, 2, 7), items=({"id": 52977},))
    commands = renderer_new.draw_commands(stack, RenderContext(elapsed_ms=0))
    assert [command.appearance_id for command in commands] == [52977]
    assert renderer_new.render(stack, RenderContext(elapsed_ms=0)).pixmap is not None
