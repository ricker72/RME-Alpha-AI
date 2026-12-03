"""Version detector + support widgets (Preferences)."""
from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest

from workspace_core.asset_versions import (
    detect_asset_version,
    load_version_table,
    lookup_version,
    supported_versions,
)

PACK_1524 = Path(r"C:\Users\samatha\OneDrive\Desktop\15.24 localhost\assets")
PACK_1530 = Path(r"C:\Users\samatha\OneDrive\Desktop\assets")
PACK_1533 = Path(r"C:\Users\samatha\AppData\Local\Tibia\packages\Tibia\assets")


def test_version_table_has_three_packs():
    table = load_version_table()
    by_version = {entry["version"]: entry for entry in table}
    assert by_version["15.24.95dcf3"]["appearances_sha256"].startswith("ee339aff")
    assert by_version["15.30"]["appearances_sha256"].startswith("dc4f4c01")
    assert by_version["15.33.6ef2e8"]["appearances_sha256"].startswith("e8a12a67")
    # Pack 15.33.b21348 (huella histórica) y pack live actual, ambos
    # verificados contra la instalación Tibia de esta máquina.
    assert by_version["15.33.b21348"]["appearances_sha256"].startswith("501594e8")


def test_lookup_exact_and_unknown():
    assert lookup_version("EE339AFF" + "0" * 56) is None
    match = lookup_version("dc4f4c01e3701c77877c67895168e4399837046122d6d17e3e608a12a2fed075")
    assert match is not None and match["version"] == "15.30"


def _expected_live_version() -> str:
    """Versión esperada del pack live según la propia instalación Tibia.

    CipSoft reemplaza appearances-*.dat en cada update; la expectativa se
    lee de packages/Tibia/package.json.version (hoy "15.33.4b397e"), no se
    hardcodea el hash anterior.
    """
    try:
        text = (PACK_1533.parent / "package.json.version").read_text(encoding="utf-8").strip()
    except OSError:
        return "15.33.8f27df"
    return text or "15.33.8f27df"


@pytest.mark.skipif(sys.platform != "win32", reason="Rutas de assets de Windows del desarrollador")
def test_detect_three_packs():
    expectations = {
        PACK_1524: "15.24.95dcf3",
        PACK_1530: "15.30",
        PACK_1533: _expected_live_version(),
    }
    for folder, version in expectations.items():
        if not folder.is_dir():
            pytest.skip(f"pack ausente: {folder}")
        info = detect_asset_version(folder)
        assert info["ok"] is True, info
        assert info["version"] == version, info
        assert info["objects"] > 42000
        assert info["sprite_sheets"] > 1000


@pytest.mark.skipif(sys.platform != "win32", reason="Rutas de assets de Windows del desarrollador")
def test_live_pack_is_registered_and_badge_names_version():
    if not PACK_1533.is_dir():
        pytest.skip("pack live ausente")
    entry = lookup_version(
        "fedd91264b6f107851d1ca1086978de66212a98115bfca37c38774adb5f01d69"
    )
    assert entry is not None
    assert entry["version"] == _expected_live_version()
    info = detect_asset_version(PACK_1533)
    assert info["version"] == _expected_live_version()
    assert info["source"] == "user-client"
    assert info["sprite_sheets"] == 5084
    assert info["objects"] > 42000
    from panels.version_widgets import badge_text

    text, highlighted = badge_text(info, lambda key: f"<{key}>")
    assert highlighted and _expected_live_version() in text
    assert "unidentified" not in text.lower()


def _stub_appearance_provider(monkeypatch):
    import workspace_core.rendering.appearance_provider as provider_module

    class _StubProvider:
        def __init__(self, _path):
            pass

        def stats(self):
            return {"appearances": 120, "categories": {1: 120}}

    monkeypatch.setattr(provider_module, "AppearanceProvider", _StubProvider)


@pytest.mark.parametrize("manifest", ("json", "flat"))
def test_uncurated_dat_uses_client_manifest_version(monkeypatch, tmp_path, manifest):
    import workspace_core.asset_versions as versions

    pack = tmp_path / "assets"
    pack.mkdir()
    dat = pack / "appearances-deadbeefdeadbeef.dat"
    dat.write_bytes(b"stub")
    (pack / "catalog-content.json").write_text(
        json.dumps([
            {"type": "appearances", "file": dat.name},
            {"type": "sprite", "file": "sprites-a.bmp.lzma",
             "firstspriteid": 0, "lastspriteid": 10, "spritetype": 0},
        ]),
        encoding="utf-8",
    )
    if manifest == "json":
        (tmp_path / "package.json").write_text(
            json.dumps({"version": "15.33.9future"}), encoding="utf-8"
        )
    else:
        (tmp_path / "package.json.version").write_text(
            "15.33.9future", encoding="utf-8"
        )
    monkeypatch.setattr(versions, "lookup_version", lambda _digest: None)
    _stub_appearance_provider(monkeypatch)

    info = versions.detect_asset_version(pack)
    assert info["ok"] is True
    assert info["version"] == "15.33.9future"
    assert info["source"] == "client-package"
    assert info["sprite_sheets"] == 1


def test_catalog_for_another_dat_does_not_claim_version(monkeypatch, tmp_path):
    import workspace_core.asset_versions as versions

    pack = tmp_path / "assets"
    pack.mkdir()
    dat = pack / "appearances-deadbeefdeadbeef.dat"
    dat.write_bytes(b"stub")
    (pack / "catalog-content.json").write_text(
        json.dumps([
            {"type": "appearances", "file": "appearances-other.dat"},
            {"type": "sprite", "file": "sprites-a.bmp.lzma",
             "firstspriteid": 0, "lastspriteid": 10, "spritetype": 0},
        ]),
        encoding="utf-8",
    )
    (tmp_path / "package.json.version").write_text("15.33.9future", encoding="utf-8")
    monkeypatch.setattr(versions, "lookup_version", lambda _digest: None)
    _stub_appearance_provider(monkeypatch)

    info = versions.detect_asset_version(pack)
    assert info["ok"] is True
    assert info["version"] is None
    assert info["source"] is None


def test_detect_unknown_folder(tmp_path):
    info = __import__("workspace_core.asset_versions", fromlist=["detect_asset_version"]).detect_asset_version(tmp_path)
    assert info["ok"] is False
    assert info["version"] is None


def test_supported_versions_states(monkeypatch, tmp_path):
    import workspace_core.asset_versions as versions_module

    primary = tmp_path / "primary"
    extra = tmp_path / "extra"
    primary.mkdir()
    extra.mkdir()
    monkeypatch.setattr(versions_module, "detect_asset_version", lambda folder: {
        "folder": str(folder), "ok": True, "version": None, "label": Path(folder).name,
        "source": None, "objects": 10, "sprite_sheets": 5,
    })
    import workspace_core.client_assets as client_assets

    monkeypatch.setattr(client_assets, "_preferences", lambda: (None, None))
    monkeypatch.setattr(
        "workspace_core.startup.StartupConfigStore.load",
        lambda self: __import__("workspace_core.startup", fromlist=["StartupConfig"]).StartupConfig(),
    )
    monkeypatch.setenv("RME_AGENT_ASSET_PATH", str(primary))
    monkeypatch.setenv("RME_AGENT_ASSET_PATH_EXTRA", str(extra))
    rows = supported_versions()
    states = {(row["folder"], row["state"]) for row in rows}
    assert (str(primary), "active") in states
    assert (str(extra), "registered") in states
    assert any(row["state"] == "missing" and row["version"] == "15.30" for row in rows)


@pytest.mark.skipif(sys.platform != "win32", reason="Rutas de assets de Windows del desarrollador")
def test_persist_carries_profiles(tmp_path):
    from workspace_core.startup import (
        AssetValidator,
        StartupConfig,
        StartupConfigStore,
        persist_valid_config,
    )

    if not PACK_1524.is_dir():
        pytest.skip("pack primario ausente")
    store = StartupConfigStore(tmp_path / "startup_assets.json")
    store.save(StartupConfig(asset_folder=PACK_1524, asset_profiles=("C:/extra-pack",)))
    result = AssetValidator().validate(PACK_1524)
    assert result.ok
    persist_valid_config(store, result)
    assert store.load().asset_profiles == ("C:/extra-pack",)


def test_i18n_version_keys():
    import i18n

    for code in ("es", "en", "pt"):
        for key in (
            "client_version", "version_support", "version_col_version",
            "version_col_content", "version_col_state", "version_state_active",
            "version_state_registered", "version_state_missing", "version_unknown",
            "version_invalid", "version_none",
        ):
            assert key in i18n._TEXT[code], (code, key)


def test_version_widgets_smoke():
    from PySide6.QtWidgets import QApplication

    from panels.version_widgets import LIME_BADGE_QSS, badge_text, build_support_table

    QApplication.instance() or QApplication([])
    assert "#7CFC00" in LIME_BADGE_QSS
    text, highlighted = badge_text(
        {"folder": "/x", "ok": True, "version": "15.30", "objects": 43514},
        lambda key: f"<{key}>",
    )
    assert highlighted and "15.30" in text and "43514" in text
    text, highlighted = badge_text(
        {"folder": "/x", "ok": True, "version": None, "appearances_sha256": "ab" * 32},
        lambda key: f"<{key}>",
    )
    assert not highlighted and "abab" in text
    table = build_support_table(
        [
            {"version": "15.30", "label": "Summer", "state": "active", "objects": 1, "sprite_sheets": 2},
            {"version": "15.99", "label": "", "state": "missing", "objects": 0, "sprite_sheets": 0},
        ],
        lambda key: f"<{key}>",
    )
    assert table.rowCount() == 2 and table.columnCount() == 3
    assert table.item(0, 0).text() == "15.30"
    assert "1 objs" in table.item(0, 1).text()
    assert table.item(1, 1).text() == "—"
