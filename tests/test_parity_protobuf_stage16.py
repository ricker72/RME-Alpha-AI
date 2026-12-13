"""Paridad protobuf etapa 16 — flags 5/16/22/42 + top-level 1..4 sin fantasma."""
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


def test_flags_container_avoid_rotate_corpse():
    provider = AppearanceProvider.__new__(AppearanceProvider)
    payload = (
        _field_varint(5, 1)
        + _field_varint(16, 1)
        + _field_varint(22, 1)
        + _field_varint(42, 1)
    )
    flags = provider._parse_flags(payload)
    assert flags["container"] is True
    assert flags["avoid"] is True
    assert flags["rotate"] is True
    assert flags["corpse"] is True


def test_top_level_solo_categorias_1_a_4():
    appearance_body = _field_varint(1, 77)
    special_meaning = _field_varint(1, 3031)  # gold_coin_id: sin guarda seria fantasma
    data = _field_bytes(1, appearance_body) + _field_bytes(5, special_meaning)
    provider = AppearanceProvider.__new__(AppearanceProvider)
    appearances: dict = {}
    from workspace_core.rendering.appearance_provider import _ProtoReader

    reader = _ProtoReader(data)
    while not reader.done():
        category, wire_type, payload = reader.field()
        if wire_type != 2 or not isinstance(payload, bytes):
            continue
        if category not in (1, 2, 3, 4):
            continue
        appearance = provider._parse_appearance(category, payload)
        if appearance is not None:
            appearances[(category, appearance.appearance_id)] = appearance
    assert set(appearances) == {(1, 77)}


def test_provider_load_ignora_special_meaning(tmp_path):
    appearance_body = _field_varint(1, 55)
    special_meaning = _field_varint(1, 3031)
    data = _field_bytes(2, appearance_body) + _field_bytes(5, special_meaning)
    path = tmp_path / "appearances.dat"
    path.write_bytes(data)
    provider = AppearanceProvider(path)
    provider.load()
    stats = provider.stats()
    assert stats["appearances"] == 1
    assert stats["categories"] == {2: 1}
    assert provider.get(55, category=2) is not None
