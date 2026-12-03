"""Paridad protobuf etapa 17 — hook south=1/east=2 por campos separados."""
from __future__ import annotations

from workspace_core.rendering.appearance_provider import AppearanceProvider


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


def test_hook_ambos_campos_proto():
    payload = _field_varint(1, 1) + _field_varint(2, 2)
    assert AppearanceProvider._parse_hook(payload) == {"hook_south": True, "hook_east": True}


def test_hook_solo_east_ya_no_se_pierde():
    payload = _field_varint(2, 2)
    assert AppearanceProvider._parse_hook(payload) == {"hook_south": False, "hook_east": True}


def test_hook_solo_south_y_vacio():
    assert AppearanceProvider._parse_hook(_field_varint(1, 1)) == {"hook_south": True, "hook_east": False}
    assert AppearanceProvider._parse_hook(b"") == {"hook_south": False, "hook_east": False}
    # Compat legacy: direccion unica 2 en field 1 sigue siendo east.
    assert AppearanceProvider._parse_hook(_field_varint(1, 2)) == {"hook_south": False, "hook_east": True}
