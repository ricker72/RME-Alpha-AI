"""Paridad protobuf etapa 14 — SpriteInfo 7/8/9 verbatim appearances.proto."""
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


def _field_bytes(number: int, payload: bytes) -> bytes:
    return _varint((number << 3) | 2) + _varint(len(payload)) + payload


def _sprite_info_payload() -> bytes:
    return (
        _field_varint(1, 2)  # pattern_width
        + _field_varint(4, 1)  # layers
        + _field_varint(5, 101)  # sprite_id
        + _field_varint(7, 4)  # bounding_square
        + _field_varint(8, 1)  # is_opaque
        + _field_bytes(9, b"")  # bounding_box_per_direction x1
        + _field_bytes(9, b"")  # x2
    )


def test_sprite_info_bounding_fields():
    provider = AppearanceProvider.__new__(AppearanceProvider)
    result = provider._parse_sprite_info(_sprite_info_payload())
    assert result["pattern_x"] == 2
    assert result["bounding_square"] == 4
    assert result["is_opaque"] is True
    assert result["bounding_box_groups"] == 2
    assert result["sprite_ids"] == (101,)


def test_appearance_flags_thread_bounding():
    provider = AppearanceProvider.__new__(AppearanceProvider)
    frame_group = _field_bytes(3, _sprite_info_payload())
    payload = _field_varint(1, 999) + _field_bytes(2, frame_group)
    appearance = provider._parse_appearance(1, payload)
    assert appearance is not None
    assert appearance.appearance_id == 999
    assert appearance.flags["bounding_square"] == 4
    assert appearance.flags["is_opaque"] is True
    assert appearance.flags["bounding_box_groups"] == 2


def test_sprite_info_sin_bounding_no_flags_extra():
    provider = AppearanceProvider.__new__(AppearanceProvider)
    payload = _field_varint(1, 1) + _field_varint(5, 7)
    result = provider._parse_sprite_info(payload)
    assert "bounding_square" not in result
    assert result["bounding_box_groups"] == 0
