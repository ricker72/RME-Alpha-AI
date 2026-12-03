"""Asset profiles — 15.24 primario + packs secundarios conmutables."""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest

from workspace_core.startup import (
    AssetValidator,
    StartupConfig,
    StartupConfigStore,
    register_asset_profile,
    remove_asset_profile,
    switch_active_profile,
)

NEW_PACK = Path(r"C:\Users\samatha\OneDrive\Desktop\assets")


def _store(tmp_path):
    return StartupConfigStore(tmp_path / "startup_assets.json")


def test_config_profiles_roundtrip(tmp_path):
    store = _store(tmp_path)
    config = StartupConfig(asset_folder=Path("/primary"), asset_profiles=("/extra", "/extra", "", "  "))
    store.save(config)
    loaded = store.load()
    assert loaded.asset_folder == Path("/primary")
    assert loaded.asset_profiles == ("/extra",)
    # Esquema viejo sin la clave: default vacío.
    legacy = _store(tmp_path / "legacy")
    legacy.path.parent.mkdir(parents=True, exist_ok=True)
    legacy.path.write_text('{"asset_folder": "/x"}', encoding="utf-8")
    assert legacy.load().asset_profiles == ()


def test_register_remove_profile(tmp_path):
    store = _store(tmp_path)
    store.save(StartupConfig(asset_folder=Path("primary")))
    register_asset_profile(store, "extra-a")
    register_asset_profile(store, "extra-a")
    register_asset_profile(store, "primary")
    assert store.load().asset_profiles == ("extra-a",)
    remove_asset_profile(store, "extra-a")
    assert store.load().asset_profiles == ()
    register_asset_profile(store, "extra-b")
    remove_asset_profile(store, "primary")
    assert store.load().asset_profiles == ("extra-b",)


def _valid_result(folder):
    result = AssetValidator().validate(folder)
    assert result.ok, result.diagnostics.lines()
    return result


@pytest.mark.skipif(sys.platform != "win32", reason="Rutas de assets de Windows del desarrollador")
def test_switch_keeps_previous_as_secondary(tmp_path):
    if not NEW_PACK.is_dir():
        pytest.skip("pack secundario ausente")
    store = _store(tmp_path)
    store.save(StartupConfig(asset_folder=Path("primary-1524"), asset_profiles=("old-extra",)))
    config = switch_active_profile(store, _valid_result(NEW_PACK))
    assert Path(config.asset_folder) == NEW_PACK
    assert config.asset_profiles == ("primary-1524", "old-extra")
    assert config.user_confirmed_assets is True


def test_switch_rejects_invalid_result(tmp_path):
    store = _store(tmp_path)

    class _BadResult:
        ok = False

    with pytest.raises(ValueError):
        switch_active_profile(store, _BadResult())


def test_profile_roots_active_first(monkeypatch, tmp_path):
    from workspace_core import client_assets
    from workspace_core.startup import StartupConfig

    monkeypatch.setattr(client_assets, "_preferences", lambda: (None, None))
    monkeypatch.setattr(
        "workspace_core.startup.StartupConfigStore.load", lambda self: StartupConfig()
    )
    primary = tmp_path / "primary"
    extra_ok = tmp_path / "extra-ok"
    primary.mkdir()
    extra_ok.mkdir()
    monkeypatch.setenv("RME_AGENT_ASSET_PATH", str(primary))
    monkeypatch.setenv(
        "RME_AGENT_ASSET_PATH_EXTRA",
        os.pathsep.join([str(extra_ok), str(tmp_path / "missing"), str(primary)]),
    )
    roots = client_assets.asset_profile_roots()
    assert roots[0] == primary
    assert roots[1] == extra_ok
    assert len(roots) == 2


@pytest.mark.skipif(sys.platform != "win32", reason="Rutas de assets de Windows del desarrollador")
def test_describe_new_pack():
    if not NEW_PACK.is_dir():
        pytest.skip("pack secundario ausente")
    from workspace_core.client_assets import describe_asset_profile

    info = describe_asset_profile(NEW_PACK)
    assert info["ok"] is True
    assert info["appearances"].startswith("appearances-")
    assert info["sprite_sheets"] > 5000
    assert info["categories"][1] > 43000


@pytest.mark.skipif(sys.platform != "win32", reason="Rutas de assets de Windows del desarrollador")
def test_new_pack_parses_clean():
    if not NEW_PACK.is_dir():
        pytest.skip("pack secundario ausente")
    from workspace_core.rendering.appearance_provider import AppearanceProvider

    dat = next(NEW_PACK.glob("appearances-*.dat"))
    provider = AppearanceProvider(dat)
    assert provider.stats()["appearances"] > 45000
    bad = 0
    for appearance in provider.all(1):
        base = max(1, appearance.pattern_x) * max(1, appearance.pattern_y)
        base *= max(1, appearance.pattern_z) * max(1, appearance.layers)
        if len(appearance.sprite_ids) != base * max(1, appearance.animation_frames):
            bad += 1
    assert bad == 0


def test_profiles_dialog_smoke(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    import panels.asset_profiles_dialog as dialog_module
    from panels.asset_profiles_dialog import AssetProfilesDialog
    from workspace_core.startup import StartupConfigStore

    QApplication.instance() or QApplication([])
    primary = tmp_path / "primary"
    extra = tmp_path / "extra"
    primary.mkdir()
    extra.mkdir()
    store = StartupConfigStore(tmp_path / "startup_assets.json")
    store.save(StartupConfig(asset_folder=primary, asset_profiles=(str(extra),)))

    def _fake_roots():
        config = store.load()
        roots = []
        if config.asset_folder is not None and Path(config.asset_folder).is_dir():
            roots.append(Path(config.asset_folder))
        for entry in config.asset_profiles:
            folder = Path(entry)
            if folder.is_dir() and folder not in roots:
                roots.append(folder)
        return tuple(roots)

    monkeypatch.setattr(dialog_module, "asset_profile_roots", _fake_roots)
    monkeypatch.setattr(
        dialog_module,
        "describe_asset_profile",
        lambda folder: {"folder": str(folder), "label": Path(folder).name, "ok": True,
                        "appearances": "appearances-x.dat", "sprite_sheets": 10,
                        "categories": {1: 100}},
    )

    class _OkResult:
        ok = True

    monkeypatch.setattr(dialog_module.AssetValidator, "validate", lambda self, folder: _OkResult())

    store = StartupConfigStore(tmp_path / "startup_assets.json")
    store.save(StartupConfig(asset_folder=primary, asset_profiles=(str(extra),)))
    dialog = AssetProfilesDialog(store=store)
    try:
        assert dialog.profile_list.count() == 2
        assert "PRIMARY" in dialog.profile_list.item(0).text()
        emitted = []
        dialog.profile_chosen.connect(emitted.append)
        dialog.profile_list.setCurrentRow(1)
        dialog._activate_selected()
        assert emitted == [str(extra)]
        dialog.profile_list.setCurrentRow(1)
        dialog._remove_selected()
        assert dialog.profile_list.count() == 1
        assert store.load().asset_profiles == ()
    finally:
        dialog.close()
