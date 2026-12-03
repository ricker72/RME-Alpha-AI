"""Deterministic client-asset fixtures for platform-independent renderer tests."""
from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest


def _varint(value: int) -> bytes:
    value = int(value)
    output = bytearray()
    while True:
        part = value & 0x7F
        value >>= 7
        if value:
            output.append(part | 0x80)
        else:
            output.append(part)
            return bytes(output)


def _varint_field(number: int, value: int) -> bytes:
    return _varint((number << 3) | 0) + _varint(value)


def _bytes_field(number: int, payload: bytes) -> bytes:
    return _varint((number << 3) | 2) + _varint(len(payload)) + payload


def _appearance(
    category: int,
    appearance_id: int,
    sprite_ids: tuple[int, ...],
    *,
    pattern_x: int = 1,
    pattern_y: int = 1,
    pattern_z: int = 1,
    layers: int = 1,
    bottom: bool = False,
    light: tuple[int, int] | None = None,
    animated: bool = False,
) -> bytes:
    info = (
        _varint_field(1, pattern_x)
        + _varint_field(2, pattern_y)
        + _varint_field(3, pattern_z)
        + _varint_field(4, layers)
    )
    for sprite_id in sprite_ids:
        info += _varint_field(5, sprite_id)
    if animated:
        animation = _varint_field(2, 1)
        for _ in sprite_ids:
            phase = _varint_field(1, 100) + _varint_field(2, 100)
            animation += _bytes_field(6, phase)
        info += _bytes_field(6, animation)
    frame_group = _varint_field(1, 2 if category == 1 else 0) + _bytes_field(3, info)
    fields = _varint_field(1, appearance_id) + _bytes_field(2, frame_group)
    flags = b""
    if bottom:
        flags += _varint_field(3, 1)
    if light is not None:
        flags += _bytes_field(23, _varint_field(1, light[0]) + _varint_field(2, light[1]))
    if flags:
        fields += _bytes_field(3, flags)
    return fields


def _bmp_atlas(
    path: Path,
    first_sprite: int,
    count: int,
    columns: int = 8,
    sprite_width: int = 32,
    sprite_height: int = 32,
) -> None:
    rows = (count + columns - 1) // columns
    width = columns * sprite_width
    height = rows * sprite_height
    row_bytes = width * 3
    padding = (4 - row_bytes % 4) % 4
    pixels = bytearray()
    for y in range(height - 1, -1, -1):
        row = bytearray()
        for x in range(width):
            cell = (y // sprite_height) * columns + (x // sprite_width)
            sprite = first_sprite + cell
            red = 48 + (sprite * 37) % 192
            green = 48 + (sprite * 67) % 192
            blue = 48 + (sprite * 97) % 192
            row.extend((blue, green, red))
        row.extend(b"\x00" * padding)
        pixels.extend(row)
    image_size = len(pixels)
    file_size = 14 + 40 + image_size
    header = struct.pack("<2sIHHI", b"BM", file_size, 0, 0, 54)
    dib = struct.pack(
        "<IiiHHIIiiII", 40, width, height, 1, 24, 0, image_size,
        2835, 2835, 0, 0,
    )
    path.write_bytes(header + dib + pixels)


def _write_synthetic_pack(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    outfit_sprite_ids = list(range(5987, 6035))
    # RME's south-facing unmounted pose resolves sprite position 4.
    outfit_sprite_ids[0], outfit_sprite_ids[4] = outfit_sprite_ids[4], outfit_sprite_ids[0]
    appearances = [
        (1, 100, (1,), {}),
        (1, 200, (2,), {}),
        (1, 4599, (18,), {}),
        (1, 946, (10, 11, 12, 13), {"animated": True}),
        (1, 1082, (14,), {}),
        (1, 1755, (15,), {"bottom": True}),
        (1, 2112, (16,), {"light": (8, 215)}),
        (1, 17957, (17,), {}),
        (1, 17958, (19,), {}),
        (2, 128, tuple(outfit_sprite_ids), {
            "pattern_x": 4, "pattern_y": 3, "pattern_z": 2, "layers": 2,
        }),
        (2, 728, tuple(range(6100, 6108)), {
            "pattern_x": 4, "pattern_y": 1, "pattern_z": 2,
        }),
        (2, 925, (18,), {}),
    ]
    encoded = b"".join(
        _bytes_field(
            category,
            _appearance(category, appearance_id, sprite_ids, **options),
        )
        for category, appearance_id, sprite_ids, options in appearances
    )
    dat_path = root / "appearances-fixture.dat"
    dat_path.write_bytes(encoded)

    sheets = (
        (1, 40, "sprites-core.bmp", 0, 32, 32),
        (5987, 6034, "sprites-outfits.bmp", 1, 32, 64),
        (6100, 6107, "sprites-mounts.bmp", 2, 64, 32),
    )
    catalog = [{"type": "appearances", "file": dat_path.name}]
    for first, last, filename, sprite_type, sprite_width, sprite_height in sheets:
        catalog.append({
            "type": "sprite",
            "file": filename,
            "spritetype": sprite_type,
            "firstspriteid": first,
            "lastspriteid": last,
        })
        _bmp_atlas(
            root / filename,
            first,
            last - first + 1,
            sprite_width=sprite_width,
            sprite_height=sprite_height,
        )
    (root / "catalog-content.json").write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return dat_path


@pytest.fixture(autouse=True)
def isolate_local_client_configuration(monkeypatch):
    """Do not let developer preferences or an installed Tibia client affect unit tests."""
    from workspace_core import client_assets

    monkeypatch.setattr(client_assets, "_preferences", lambda: (None, None))
    for variable in (
        "RME_AGENT_ASSET_PATH",
        "RME_AGENT_APPEARANCES_PATH",
        "RME_AGENT_CORE_PATH",
        "RME_MATERIAL_ROOT",
    ):
        monkeypatch.delenv(variable, raising=False)
    from workspace_core.asset_versions import clear_version_caches
    from workspace_core.editor.rme_material_loader import _load_material_catalog

    _load_material_catalog.cache_clear()
    clear_version_caches()
    yield
    _load_material_catalog.cache_clear()
    clear_version_caches()


@pytest.fixture
def synthetic_client_assets(tmp_path, monkeypatch) -> Path:
    """A small real protobuf/BMP client pack with stable IDs used by render tests."""
    from workspace_core import client_assets

    root = tmp_path / "synthetic-client-assets"
    _write_synthetic_pack(root)
    monkeypatch.setattr(client_assets, "_preferences", lambda: (None, None))
    monkeypatch.setenv("RME_AGENT_ASSET_PATH", str(root))
    monkeypatch.delenv("RME_AGENT_APPEARANCES_PATH", raising=False)
    return root
