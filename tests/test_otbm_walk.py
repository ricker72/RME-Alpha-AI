"""OTBM walker mínimo + corpus de grounds + brushes vacíos."""
from __future__ import annotations

import json
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scripts.build.otbm_walk import parse

FE, FF, FD = 0xFE, 0xFF, 0xFD


def _escaped(raw: bytes) -> bytes:
    out = bytearray()
    for byte in raw:
        if byte in (FE, FF, FD):
            out.append(FD)
        out.append(byte)
    return bytes(out)


def _node(node_type: int, payload: bytes, children: bytes = b"") -> bytes:
    return bytes([FE, node_type]) + _escaped(payload) + children + bytes([FF])


def _u16(value: int) -> bytes:
    return struct.pack("<H", value)


def _u32(value: int) -> bytes:
    return struct.pack("<I", value)


def _synthetic_otbm() -> bytes:
    tile_plain = _node(5, bytes([3, 7, 3]) + _u32(0),  # x+3,y+7, TILE_FLAGS=0
                       _node(6, _u16(100))          # ground 100
                       + _node(6, _u16(0xFE22) + bytes([15, 2])) +  # escaped id + COUNT=2
                       _node(6, _u16(200)))
    tile_house = _node(14, bytes([1, 1]) + _u32(7),  # housetile + house id 7
                       _node(6, _u16(300)))
    area = _node(4, _u16(100) + _u16(200) + bytes([7]), tile_plain + tile_house)
    towns = _node(12, b"", _node(13, _u32(1) + _u16(4) + b"Town" + _u16(10) + _u16(20) + bytes([7])))
    waypoints = _node(15, b"", _node(16, _u16(3) + b"Way" + _u16(30) + _u16(40) + bytes([7])))
    root = _node(0, _u32(1) + _u16(100) + _u16(100) + _u32(0) + _u32(0),
                 _node(2, b"") + area + towns + waypoints)
    return b"\x00\x00\x00\x00" + root


def test_walker_tiles_grounds_items_and_escaping(tmp_path):
    path = tmp_path / "mini.otbm"
    path.write_bytes(_synthetic_otbm())
    seen = []
    version = parse(str(path), lambda x, y, z, g, items: seen.append((x, y, z, g, tuple(items))))
    assert version == 0
    assert (103, 207, 7, 100, (0xFE22, 200)) in seen
    assert (101, 201, 7, 300, ()) in seen
    assert len(seen) == 2


def test_walker_unknown_attribute_reports_context(tmp_path):
    bad = b"\x00\x00\x00\x00" + _node(
        0, _u32(1) + _u16(1) + _u16(1) + _u32(0) + _u32(0),
        _node(2, b"", _node(4, _u16(0) + _u16(0) + bytes([7]),
                            _node(5, bytes([0, 0]), _node(6, _u16(100) + bytes([99]))))),
    )
    path = tmp_path / "bad.otbm"
    path.write_bytes(bad)
    try:
        parse(str(path), lambda *args: None)
    except ValueError as exc:
        assert "unknown attribute tag 99" in str(exc)
    else:
        raise AssertionError("expected ValueError for tag 99")


def test_ground_corpus_artifact():
    payload = json.loads((Path("resources/ground_corpus.json")).read_text(encoding="utf-8"))
    assert payload["tiles"] > 400000
    assert len(payload["maps"]) == 15
    grounds = payload["grounds"]
    assert grounds.get("4458", 0) > 2000
    assert len(grounds) > 3000
    assert payload["items"]


@pytest.mark.client_assets
def test_corpus_ids_resolve_in_client():
    import os
    import pytest
    from workspace_core.rendering.appearance_provider import AppearanceProvider

    configured = os.environ.get("RME_TEST_REAL_CLIENT_APPEARANCES", "").strip()
    if not configured:
        pytest.skip(
            "integración de cliente omitida: define RME_TEST_REAL_CLIENT_APPEARANCES "
            "con una apariencia oficial compatible para ejecutarla"
        )
    dat = Path(configured).expanduser()
    if not dat.is_file():
        pytest.fail(f"RME_TEST_REAL_CLIENT_APPEARANCES no existe: {dat}")
    payload = json.loads((Path("resources/ground_corpus.json")).read_text(encoding="utf-8"))
    provider = AppearanceProvider(dat)
    missing = [
        item_id
        for item_id in list(payload["grounds"]) + list(payload["items"])
        if provider.get(int(item_id), 1) is None
    ]
    assert missing == []


def test_empty_paint_brush_is_flagged():
    from pathlib import Path as _Path

    from workspace_core.editor.rme_material_loader import _brush_from_element

    element = ET.fromstring('<brush name="ghost ground" type="ground"/>')
    brush = _brush_from_element(element, _Path("probe.xml"), "ghost ground", "ground", "t", "c")
    assert any("paints nothing" in message for message in brush.diagnostics)
    icon_only = ET.fromstring('<brush name="icony" type="ground" lookid="100"/>')
    brush = _brush_from_element(icon_only, _Path("probe.xml"), "icony", "ground", "t", "c")
    assert not any("paints nothing" in message for message in brush.diagnostics)


def test_real_catalog_flags_icy_mountain():
    from workspace_core.editor.rme_material_loader import RmeMaterialLoader

    catalog = RmeMaterialLoader().load()
    flagged = [
        brush.name for brush in catalog.brushes
        if any("paints nothing" in message for message in brush.diagnostics)
    ]
    assert "icy mountain" in flagged
