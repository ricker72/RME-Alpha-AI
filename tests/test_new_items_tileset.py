"""Tileset 'New Items' por versión: solo IDs nuevos del pack, con sprite.

Nuevo = en el pack de la versión pero no en el de la anterior
(15.30 vs 15.24; 15.33 vs 15.30); ver resources/data-<tag>/tilesets/.
"""
from __future__ import annotations

import pytest
import sys
from pathlib import Path

from panels.rme_palette_dock import NEW_ITEMS_TILESET_ID
from workspace_core.editor.rme_material_loader import RmeMaterialLoader

RESOURCES = Path(__file__).resolve().parents[1] / "resources"


def _new_items_ids(tag: str) -> set[int]:
    root = RESOURCES / f"data-{tag}"
    assert (root / "tilesets" / "new_items.xml").is_file(), tag
    catalog = RmeMaterialLoader(str(root)).load()
    tilesets = [t for t in catalog.tilesets
                if t.id == NEW_ITEMS_TILESET_ID and t.category == "raw"]
    assert len(tilesets) == 1, tag
    return {i for b in catalog.brushes if b.tileset == NEW_ITEMS_TILESET_ID
            for i in (b.item_ids or ()) if i}


def test_new_items_tileset_id_constant():
    assert NEW_ITEMS_TILESET_ID == "raw:new-items"


def test_new_items_helpers():
    from panels.rme_palette_dock import is_new_items_tileset
    from types import SimpleNamespace as NS

    assert is_new_items_tileset(NS(id="raw:new-items"))
    assert is_new_items_tileset(NS(id="items:new-weapons"))
    assert not is_new_items_tileset(NS(id="items:weapons-sword"))
    assert not is_new_items_tileset(NS(id="terrain:grounds"))


def test_new_items_categories_1530():
    """Wiki Updates/15.30 -> un Tileset New - <categoría> en Item Palette."""
    from workspace_core.editor.rme_material_loader import RmeMaterialLoader

    catalog = RmeMaterialLoader(str(RESOURCES / "data-15.30")).load()
    expected = {
        "New - Helmets": ("items:new-helmets", 5, {53229, 53233}),
        "New - Amulets": ("items:new-amulets", 15, {54510, 53197}),
        "New - Weapons": ("items:new-weapons", 23, {53211, 53855}),
        "New - Soul Cores": ("items:new-soul-cores", 21, {54587, 54632}),
        "New - Creature Products": ("items:new-creature-products", 16, {53778, 54355}),
        "New - Other Items": ("items:new-other-items", 41, {53692, 54651}),
    }
    by_name = {t.name: t for t in catalog.tilesets if t.category == "items"}
    for name, (tileset_id, count, spot) in expected.items():
        tileset = by_name.get(name)
        assert tileset is not None and tileset.id == tileset_id, name
        ids = {i for b in catalog.brushes if b.tileset == tileset_id
               for i in (b.item_ids or ()) if i}
        assert len(ids) == count, name
        assert spot <= ids, name


def test_new_items_1530():
    ids = _new_items_ids("15.30")
    assert len(ids) == 1415
    assert min(ids) == 52977 and max(ids) == 54755
    from workspace_core.material_sync.items_sync import parse_canary_items

    doc = parse_canary_items(RESOURCES / "data-15.30" / "items.xml")
    # La mayoría es contenido nuevo sin nombre en pack y vendor
    # (preview + id); el resto muestra preview + id + nombre.
    named = {i for i in ids if (doc.entries[i].attrs.get("name") or "").strip()}
    assert len(named) == 166


def test_new_items_1533():
    ids = _new_items_ids("15.33")
    assert ids == {55095, 55117}
    from workspace_core.material_sync.items_sync import parse_canary_items

    doc = parse_canary_items(RESOURCES / "data-15.33" / "items.xml")
    # Sin nombre en appearances: solo preview + id.
    assert all(not (doc.entries[i].attrs.get("name") or "").strip() for i in ids)


@pytest.mark.skipif(sys.platform != "win32", reason="Rutas de assets de Windows del desarrollador")
def test_new_items_have_sprites():
    """Sin cuadros negros: todo ID del Tileset trae sprites en su pack."""
    import pytest

    from workspace_core.rendering.appearance_provider import AppearanceProvider

    folders = {
        "15.30": Path(r"C:\Users\samatha\OneDrive\Desktop\assets"),
        "15.33": Path(r"C:\Users\samatha\AppData\Local\Tibia\packages\Tibia\assets"),
    }
    checked = 0
    for tag, folder in folders.items():
        matches = list(folder.glob("appearances-*.dat")) if folder.is_dir() else []
        if not matches:
            continue
        by_id = {int(a.appearance_id): a
                 for a in AppearanceProvider(matches[0]).all(1)}
        ids = _new_items_ids(tag)
        assert ids <= set(by_id)
        assert all(getattr(by_id[i], "sprite_ids", None) for i in ids), tag
        checked += 1
    if not checked:
        pytest.skip("sin packs oficiales locales")
