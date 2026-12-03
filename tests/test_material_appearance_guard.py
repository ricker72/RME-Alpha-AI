"""Guardia de IDs oficiales en materiales — paridad LegacyX RawBrush serverId.

LegacyX resolvió "objetos que no se muestran" con el contrato "solo IDs
oficiales" (BrushRegistry.FindServerIdByClientId; RawBrush off-by-one
459+6915). En RME Alpha AI el namespace es appearances-*.dat (cliente
11.00): este test fija que el loader marque brushes con item ids sin
appearance en vez de pintarlos invisibles en silencio, y que los casos
reales ya corregidos (rafzan statue 200237->17957, stack of books sin
31401) queden limpios.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root
from workspace_core.editor.rme_material_loader import _brush_from_element, _unknown_appearance_ids
from workspace_core.rendering.appearance_provider import AppearanceProvider


def _assets_path():
    try:
        return resolve_appearances_file(resolve_asset_root())
    except Exception:
        return None


def test_has_no_diagnostic_side_effect():
    provider = AppearanceProvider.__new__(AppearanceProvider)
    provider._loaded = True
    provider._appearances = {(1, 5): object()}
    provider._diagnostics = []
    assert provider.has(5, 1) is True
    assert provider.has(6, 1) is False
    assert provider.diagnostics() == ()


def test_unknown_appearance_ids_unit(monkeypatch):
    seen = {(1, 10), (1, 20)}

    class FakeProvider:
        def __init__(self, path):
            pass

        def has(self, item_id, category=1):
            return (int(category), int(item_id)) in seen

    monkeypatch.setattr(
        "workspace_core.rendering.appearance_provider.AppearanceProvider", FakeProvider
    )
    if _assets_path() is None:
        assert _unknown_appearance_ids((10, 30)) == ()
    else:
        # Deduplica y conserva el orden de aparición.
        assert _unknown_appearance_ids((10, 20, 30, 30)) == (30,)


def test_brush_from_element_flags_unknown_id(synthetic_client_assets):
    if _assets_path() is None:
        pytest.skip("sin appearances-*.dat: el guardia es best-effort")
    element = ET.fromstring(
        '<brush name="probe" type="doodad" server_lookid="17957">'
        '<alternate><item id="17957" chance="10"/></alternate>'
        '<alternate><item id="200237" chance="10"/></alternate>'
        "</brush>"
    )
    brush = _brush_from_element(
        element, Path("probe.xml"), "probe", "doodad", "doodad:t", "doodad"
    )
    assert any("200237" in message for message in brush.diagnostics)
    assert not any("17957" in message for message in brush.diagnostics)


def test_real_catalog_stale_ids_visible_and_fixed_clean(synthetic_client_assets):
    if _assets_path() is None:
        pytest.skip("sin appearances-*.dat: el guardia es best-effort")
    from workspace_core.editor.rme_material_loader import RmeMaterialLoader

    # Datos: los ids rancios corregidos no deben seguir en el XML.
    material_root = Path(__file__).resolve().parents[1] / "resources" / "data-15.30"
    doodads = (material_root / "brushs" / "doodads.xml").read_text(
        encoding="utf-8", errors="ignore"
    )
    assert 'id="200237"' not in doodads
    assert 'id="31401"' not in doodads

    catalog = RmeMaterialLoader(material_root).load()
    by_name = {brush.name.lower(): brush for brush in catalog.brushes}
    # Caso corregido: ya no debe reportar ids desconocidos.
    brush = by_name.get("rafzan statue")
    assert brush is not None, "brush ausente: rafzan statue"
    assert not [m for m in brush.diagnostics if m.startswith("unknown appearance id")], (
        brush.diagnostics,
    )
    # Polos legacy 88/89 (sin reemplazo verificado en el .dat): el guardia
    # debe marcarlos en vez de dejarlos pintar invisibles.
    pole_flags = [
        message
        for brush in catalog.brushes
        for message in brush.diagnostics
        if message.startswith("unknown appearance id")
    ]
    assert any(" 88 " in f" {m} " or m.startswith("unknown appearance id 88 ") for m in pole_flags), pole_flags
    assert any(" 89 " in f" {m} " or m.startswith("unknown appearance id 89 ") for m in pole_flags), pole_flags
