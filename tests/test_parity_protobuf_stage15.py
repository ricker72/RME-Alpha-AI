"""Paridad protobuf etapa 15 — FrameGroup 1/2 + Appearance name/desc 4/5."""
from __future__ import annotations

from workspace_core.rendering.appearance_provider import (
    FRAME_GROUP_OBJECT_INITIAL,
    AppearanceProvider,
)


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


def _field_bytes(number: int, payload: bytes) -> bytes:
    return _varint((number << 3) | 2) + _varint(len(payload)) + payload


def _sprite_info_min() -> bytes:
    return _field_varint(1, 1) + _field_varint(5, 7)


def test_frame_group_fixed_e_id():
    provider = AppearanceProvider.__new__(AppearanceProvider)
    group = (
        _field_varint(1, FRAME_GROUP_OBJECT_INITIAL)
        + _field_varint(2, 3)
        + _field_bytes(3, _sprite_info_min())
    )
    props = provider._parse_frame_group(group)
    assert props["frame_group_fixed"] == 2
    assert props["frame_group_id"] == 3
    assert props["sprite_ids"] == (7,)


def test_appearance_name_y_description_utf8():
    provider = AppearanceProvider.__new__(AppearanceProvider)
    frame_group = _field_bytes(3, _sprite_info_min())
    group = _field_varint(1, 0) + _field_varint(2, 0) + frame_group
    payload = (
        _field_varint(1, 100)
        + _field_bytes(2, group)
        + _field_bytes(4, "Fire Sword".encode("utf-8"))
        + _field_bytes(5, "A burning blade.".encode("utf-8"))
    )
    appearance = provider._parse_appearance(1, payload)
    assert appearance is not None
    assert appearance.flags["name"] == "Fire Sword"
    assert appearance.flags["description"] == "A burning blade."
    assert appearance.flags["frame_group_fixed"] == 0
    assert appearance.flags["frame_group_id"] == 0


def test_appearance_sin_name_no_clave_fantasma():
    provider = AppearanceProvider.__new__(AppearanceProvider)
    frame_group = _field_bytes(3, _sprite_info_min())
    group = frame_group
    payload = _field_varint(1, 5) + _field_bytes(2, group)
    appearance = provider._parse_appearance(1, payload)
    assert appearance is not None
    assert "name" not in appearance.flags
    assert "field_4" not in appearance.flags
