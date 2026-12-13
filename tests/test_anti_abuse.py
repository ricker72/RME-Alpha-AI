"""Anti-abuse shields: guarded XML, zone import ranges, Live outbox cap.

Shared-file threat model: spawn sidecars, creature catalogs, zones exports
and mock maps can arrive from other people. Every one parses under
workspace_core.xml_guard (no DTD/entities, bounded size); per-record ranges
are enforced so a hostile file cannot pollute shared metadata.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import xml.etree.ElementTree as ET

from workspace_core.live import LiveClient, LivePacket, LivePacketType, LiveSocket
from workspace_core.xml_guard import XmlGuardError, read_xml_guarded


def _write(tmp_path, name: str, data: bytes):
    target = tmp_path / name
    target.write_bytes(data)
    return target


BOMB = (
    b'<?xml version="1.0"?>'
    b'<!DOCTYPE lolz ['
    b'<!ENTITY lol "lollollollollollollollollollol">'
    b'<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">'
    b']><monsters>'
    b'<monster name="x" centerx="1" centery="1" centerz="7" radius="1"/>'
    b"</monsters>"
)


def test_entity_expansion_bomb_rejected(tmp_path):
    path = _write(tmp_path, "map-monster.xml", BOMB)
    try:
        read_xml_guarded(path, max_bytes=1024 * 1024, what="test")
    except XmlGuardError as exc:
        assert "DTD" in str(exc) or "entity" in str(exc).lower()
    else:
        raise AssertionError("entity bomb must be refused before parsing")


def test_doctype_variants_rejected(tmp_path):
    for body in (
        b"<!DOCTYPE monsters><monsters/>",
        b"<!doctype monsters><monsters/>",
        b"<!  DOCTYPE monsters><monsters/>",
        b"<monsters><!ENTITY x 'y'/></monsters>",
    ):
        path = _write(tmp_path, "v.xml", body)
        try:
            read_xml_guarded(path, max_bytes=1024 * 1024, what="test")
        except XmlGuardError:
            continue
        raise AssertionError(f"must refuse: {body[:30]!r}")


def test_oversize_and_non_regular_rejected(tmp_path):
    big = _write(tmp_path, "big.xml", b"<monsters>" + b" " * 2048 + b"</monsters>")
    try:
        read_xml_guarded(big, max_bytes=64, what="test")
    except XmlGuardError as exc:
        assert "cap" in str(exc)
    else:
        raise AssertionError("oversize must be refused")
    try:
        read_xml_guarded(tmp_path, max_bytes=1024 * 1024, what="test")
    except XmlGuardError:
        pass
    else:
        raise AssertionError("directory must be refused")
    try:
        read_xml_guarded(tmp_path / "missing.xml", max_bytes=1024 * 1024, what="test")
    except XmlGuardError:
        pass
    else:
        raise AssertionError("missing file must be refused")


def test_valid_xml_passes(tmp_path):
    path = _write(tmp_path, "ok.xml", b"<monsters><monster name='a'/></monsters>")
    root = read_xml_guarded(path, max_bytes=1024 * 1024, what="test")
    assert root.tag == "monsters"


def test_spawn_sidecar_with_entities_refused_without_crash(tmp_path):
    from workspace_core.editor.spawn_sidecar_loader import parse_spawn_sidecars

    base = tmp_path / "shared.otbm"
    base.write_bytes(b"\x00" * 16)
    _write(tmp_path, "shared-monster.xml", BOMB)
    spawns, diagnostics = parse_spawn_sidecars(base)
    assert spawns == {}
    assert any("Invalid" in line for line in diagnostics)


def test_zone_import_ranges():
    from panels.rme_palette_dock import _sanitize_zone_import

    def node(**attrs):
        element = ET.Element("zone", **{k: str(v) for k, v in attrs.items()})
        pos = ET.SubElement(element, "position", x=str(attrs.get("x", 0)),
                            y=str(attrs.get("y", 0)), z=str(attrs.get("z", 7)))
        return element

    assert _sanitize_zone_import(node(id=1, name="shop", x=100, y=100, z=7)) == {
        "id": 1, "name": "shop", "x": 100, "y": 100, "z": 7,
    }
    assert _sanitize_zone_import(node(id=1, name="   ", x=1, y=1, z=7)) is None
    assert _sanitize_zone_import(node(id=1, name="far", x=999999, y=1, z=7)) is None
    assert _sanitize_zone_import(node(id=1, name="deep", x=1, y=1, z=99)) is None
    assert _sanitize_zone_import(node(id=-5, name="neg", x=1, y=1, z=7)) is None
    long_name = _sanitize_zone_import(node(id=2, name="n" * 500, x=1, y=1, z=7))
    assert long_name is not None and len(long_name["name"]) <= 64
    assert _sanitize_zone_import(node(id="abc", name="x", x=1, y=1, z=7)) is None


def test_live_outbox_cap_fails_closed():
    sock = LiveSocket()
    packet = LivePacket(LivePacketType.CLIENT_TALK, b"hi")
    for _ in range(LiveSocket.MAX_OUTBOX_PACKETS):
        assert sock.send(packet).ok
    refused = sock.send(packet)
    assert not refused.ok
    assert "outbox full" in refused.message
    assert len(sock.flush()) == LiveSocket.MAX_OUTBOX_PACKETS
    assert sock.send(packet).ok  # drains normally, then accepts again


def test_live_cursor_respects_outbox_cap():
    client = LiveClient()
    for index in range(LiveSocket.MAX_OUTBOX_PACKETS):
        assert client.update_cursor(index, 0, 7).ok
    assert not client.update_cursor(99999, 0, 7).ok
