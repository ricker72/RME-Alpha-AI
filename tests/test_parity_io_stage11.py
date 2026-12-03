"""Paridad IO etapa 11 — framing de nodos OTBM con escape real."""
from __future__ import annotations

import pytest

from workspace_core.editor.iomap_otbm import (
    NODE_END, NODE_START, ESCAPE_CHAR, OtbmNodeType,
    decode_node, encode_node, escape_node_data, unescape_node_data,
)


def test_marcadores_verbatim_filehandle():
    assert NODE_START == 0xFE
    assert NODE_END == 0xFF
    assert ESCAPE_CHAR == 0xFD


def test_escape_roundtrip_con_bytes_reservados():
    payload = bytes((0x01, NODE_START, NODE_END, ESCAPE_CHAR, 0x42))
    assert unescape_node_data(escape_node_data(payload)) == payload
    escaped = escape_node_data(payload)
    assert escaped.count(bytes((ESCAPE_CHAR,))) == 4


def test_encode_decode_node_roundtrip():
    payload = bytes((0x10, NODE_START, 0x20))
    framed = encode_node(OtbmNodeType.TILE, payload)
    assert framed[0] == NODE_START and framed[-1] == NODE_END
    assert framed[1] == int(OtbmNodeType.TILE)
    node_type, body = decode_node(framed)
    assert node_type == OtbmNodeType.TILE
    assert body == payload


def test_decode_rechaza_truncado_y_marcas():
    with pytest.raises(ValueError):
        decode_node(b"\xfe\x05")
    with pytest.raises(ValueError):
        decode_node(bytes((0x00, 0x05, NODE_END)))
    with pytest.raises(ValueError):
        decode_node(bytes((NODE_START, 0x05, 0x00)))
    with pytest.raises(ValueError):
        unescape_node_data(bytes((0x01, ESCAPE_CHAR)))
