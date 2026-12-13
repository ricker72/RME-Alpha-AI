"""Arranque rápido: proveedor compartido + metadata fuera del constructor."""
from __future__ import annotations

from workspace_core.editor import rme_material_loader as loader


def test_unknown_ids_accepts_injected_check():
    # Con has_id inyectado no se construye ningún provider.
    assert loader._unknown_appearance_ids((1, 2, 999999), has_id=lambda i: i != 999999) == (999999,)
    assert loader._unknown_appearance_ids((), has_id=lambda i: False) == ()


def test_unknown_ids_legacy_path_without_provider(monkeypatch):
    # Sin has_id y sin assets: best-effort acepta todo (comportamiento previo).
    import workspace_core.client_assets as assets

    monkeypatch.setattr(assets, "resolve_appearances_file", lambda *a, **k: None)
    assert loader._unknown_appearance_ids((1, 2, 3)) == ()


def test_catalog_load_builds_single_provider(monkeypatch, tmp_path):
    # Una carga de catálogo = un provider appearances como máximo.
    constructions: list = []

    import workspace_core.rendering.appearance_provider as provider_module

    real_cls = provider_module.AppearanceProvider

    def counting(path):
        constructions.append(str(path))
        return real_cls(path)

    monkeypatch.setattr(provider_module, "AppearanceProvider", counting)
    root = tmp_path / "mats"
    (root / "tilesets").mkdir(parents=True)
    (root / "materials.xml").write_text(
        "<materials><tileset name=\"T\"><items>"
        "<item id=\"1\"/><item id=\"2\"/><item id=\"3\"/>"
        "</items></tileset></materials>",
        encoding="utf-8",
    )
    (root / "brushs.xml").write_text("<materials/>", encoding="utf-8")
    (root / "borders.xml").write_text("<materials/>", encoding="utf-8")
    (root / "tilesets.xml").write_text("<materials/>", encoding="utf-8")
    (root / "tilesets" / "a.xml").write_text(
        "<materials><tileset name=\"T\"><items><item id=\"1\"/></items></tileset></materials>",
        encoding="utf-8",
    )
    loader._load_material_catalog.cache_clear()
    try:
        catalog = loader._load_material_catalog(str(root))
    finally:
        loader._load_material_catalog.cache_clear()
    assert catalog is not None
    assert len(constructions) <= 1, constructions


def test_disk_cache_roundtrip_and_staleness(tmp_path, monkeypatch):
    import workspace_core.rendering.appearance_provider as provider_module

    monkeypatch.setenv("RME_APPEARANCE_CACHE_DIR", str(tmp_path))
    provider_module.AppearanceProvider._shared_cache.clear()
    key = ("fake.dat", 123, 456)
    assert provider_module._read_disk_cache(key) is None  # miss inicial
    sample = {(1, 1): provider_module.Appearance(
        appearance_id=1, category=1, width=1, height=1, layers=1,
        pattern_x=1, pattern_y=1, pattern_z=1, animation_frames=1,
        sprite_ids=(7,), flags={"name": "x"})}
    provider_module._write_disk_cache(key, (sample, {1: 1}))
    back = provider_module._read_disk_cache(key)
    assert back is not None and back[0][(1, 1)].sprite_ids == (7,)
    # Clave distinta (mtime/size) → miss fail-closed, sin excepción.
    assert provider_module._read_disk_cache(("fake.dat", 124, 456)) is None
    # Contenido corrupto → miss, sin excepción.
    list(tmp_path.rglob("*.pkl"))[0].write_bytes(b"basura")
    assert provider_module._read_disk_cache(key) is None
    provider_module.AppearanceProvider._shared_cache.clear()


def test_shell_state_metadata_flag():
    import inspect

    from mainwindow import RmeWorkspaceMainWindow

    params = inspect.signature(RmeWorkspaceMainWindow._refresh_shell_state).parameters
    assert "include_metadata" in params
    assert params["include_metadata"].default is True
