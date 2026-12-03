from __future__ import annotations

import os
import struct

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from workspace_core.map_id_audit import audit_map_file


def _node(node_type: int, payload: bytes, children: bytes = b"") -> bytes:
    return bytes([0xFE, node_type]) + payload + children + bytes([0xFF])


def _u16(value: int) -> bytes:
    return struct.pack("<H", value)


def _u32(value: int) -> bytes:
    return struct.pack("<I", value)


def _mini_otbm(first_id: int, extra: tuple[int, ...] = ()) -> bytes:
    children = b"".join(_node(6, _u16(i)) for i in (first_id, *extra))
    tile = _node(5, bytes([0, 0]) + bytes([9]) + _u16(416), children)
    area = _node(4, _u16(0) + _u16(0) + bytes([7]), tile * 400)
    root = _node(0, _u32(4) + _u16(10) + _u16(10) + _u32(4) + _u32(4), _node(2, b"") + area)
    return b"\x00\x00\x00\x00" + root


def test_audit_silent_on_known_map(tmp_path):
    path = tmp_path / "mini.otbm"
    path.write_bytes(_mini_otbm(100))
    report = audit_map_file(path, lambda i: object())
    assert report["ok"] is True and report["warn"] is False
    assert report["total"] == 400


def test_audit_warns_on_unknown_ids(tmp_path):
    path = tmp_path / "mini.otbm"
    path.write_bytes(_mini_otbm(60000))
    resolve = lambda i: None if i == 60000 else object()
    report = audit_map_file(path, resolve)
    assert report["ok"] is True and report["warn"] is True
    assert report["missing_count"] == 400


def test_audit_missing_file():
    report = audit_map_file("no-existe.otbm", lambda i: object())
    assert report["ok"] is False and report["warn"] is False


def test_item_ints_render_commands(synthetic_client_assets):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from workspace_core.rendering.tile_renderer import create_tile_renderer
    from workspace_core.rendering.render_context import RenderContext
    from workspace_core.interfaces import TileCoord, TileStack
    renderer = create_tile_renderer()
    tile = TileStack(coord=TileCoord(5, 5, 7), ground_id=None, items=(100, 200))
    commands = renderer.draw_commands(tile, RenderContext())
    assert len(commands) == 2

