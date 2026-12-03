from workspace_core.rendering.appearance_provider import AppearanceProvider


def _varint(value: int) -> bytes:
    out = bytearray()
    while value > 127:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def _u(field: int, value: int) -> bytes:
    return _varint(field << 3) + _varint(value)


def _bytes(field: int, payload: bytes) -> bytes:
    return _varint((field << 3) | 2) + _varint(len(payload)) + payload


def _group(fixed: int, sprite_id: int) -> bytes:
    info = _u(1, 1) + _u(2, 1) + _u(3, 1) + _u(4, 1) + _u(5, sprite_id)
    return _u(1, fixed) + _bytes(3, info)


def test_object_uses_initial_frame_group_even_when_not_first():
    payload = _u(1, 900) + _bytes(2, _group(0, 111)) + _bytes(2, _group(2, 222))
    provider = AppearanceProvider.__new__(AppearanceProvider)

    appearance = provider._parse_appearance(1, payload)

    assert appearance is not None
    assert appearance.sprite_ids == (222,)
    assert appearance.flags["frame_group_fixed"] == 2
