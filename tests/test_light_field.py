"""Campo de luz RME (source/light_drawer.cpp/h): falloff y mezcla MAX."""
from __future__ import annotations

from workspace_core.rendering.light_field import (
    AMBIENT_LIGHT,
    MAX_LIGHT_INTENSITY,
    compute_light_field,
    eight_bit_to_rgb,
    light_intensity,
)


def test_intensity_matches_rme_formula():
    import pytest

    assert MAX_LIGHT_INTENSITY == 8
    assert light_intensity(0, 0, 8) == 1.0
    assert light_intensity(3, 4, 8) == pytest.approx(0.6)  # dist 5 -> (8-5)*0.2
    assert light_intensity(7, 0, 8) == pytest.approx(0.2)
    assert light_intensity(0, 0, 3) == pytest.approx(0.6)
    assert light_intensity(8, 0, 8) == 0.0  # (-8+8)*0.2 bajo el piso 0.01
    assert light_intensity(9, 0, 8) == 0.0  # más allá del alcance
    assert light_intensity(0, 0, 0) == 0.0


def test_field_starts_at_ambient_and_falls_off():
    field = compute_light_field(21, 21, [(10, 10, 215, 8)])
    assert field[10][10] == (255, 255, 255)
    assert field[10][18] == AMBIENT_LIGHT  # dist 8 -> nulo
    assert field[0][0] == AMBIENT_LIGHT
    middle = field[10][14]  # dist 4 -> 0.8
    assert middle == (int(255 * 0.8),) * 3


def test_field_max_blend_and_bounds():
    field = compute_light_field(5, 5, [(2, 2, 215, 8), (2, 2, 0, 8)])
    assert field[2][2] == (255, 255, 255)  # MAX, no suma
    # Luces fuera del campo no rompen nada.
    field = compute_light_field(3, 3, [(50, 50, 215, 8), (1, 1, 215, 0)])
    assert all(px == AMBIENT_LIGHT for row in field for px in row)


def test_eight_bit_palette_range():
    assert eight_bit_to_rgb(215) == (255, 255, 255)
    for color in (0, 1, 100, 206, 255, 300, -5):
        red, green, blue = eight_bit_to_rgb(color)
        assert all(0 <= channel <= 255 for channel in (red, green, blue))


def test_light_percent_default_matches_rme_parity():
    # Valores por defecto (100/100, sin is_opaque) == comportamiento RME.
    field = compute_light_field(21, 21, [(10, 10, 215, 8)])
    field_explicit = compute_light_field(
        21, 21, [(10, 10, 215, 8)], light_percent=100.0, shadow_percent=100.0
    )
    assert field == field_explicit


def test_light_percent_scales_intensity():
    field = compute_light_field(5, 5, [(2, 2, 215, 8)], light_percent=50.0)
    assert field[2][2] == (127, 127, 127)  # 255 * 1.0 * 0.5


def test_light_percent_zero_disables_all_lights():
    field = compute_light_field(5, 5, [(2, 2, 215, 8)], light_percent=0.0)
    assert all(px == AMBIENT_LIGHT for row in field for px in row)


def test_shadow_percent_zero_means_no_shadow():
    field = compute_light_field(5, 5, [], shadow_percent=0.0)
    assert all(px == (255, 255, 255) for row in field for px in row)


def test_shadow_percent_partial_lightens_ambient():
    field = compute_light_field(5, 5, [], shadow_percent=50.0)
    # A medio camino entre blanco (255) y ambiente RME (50).
    assert field[0][0] == (152, 152, 152)


def test_occlusion_blocks_light_behind_wall():
    # Pared en x=5 entre la luz (x=2) y el tile destino (x=8, misma fila).
    def is_opaque(x: int, y: int) -> bool:
        return (x, y) == (5, 2)

    field = compute_light_field(11, 5, [(2, 2, 215, 8)], is_opaque=is_opaque)
    assert field[2][8] == AMBIENT_LIGHT  # tapado por la pared
    assert field[2][2] == (255, 255, 255)  # la luz se ilumina a sí misma
    assert field[2][4] != AMBIENT_LIGHT  # antes de la pared, sí llega


def test_occlusion_does_not_block_the_wall_tile_itself():
    # La pared en (4, 2) recibe luz aunque ella misma bloquee lo de detrás.
    def is_opaque(x: int, y: int) -> bool:
        return (x, y) == (4, 2)

    field = compute_light_field(11, 5, [(2, 2, 215, 8)], is_opaque=is_opaque)
    assert field[2][4] != AMBIENT_LIGHT
    assert field[2][6] == AMBIENT_LIGHT


def test_occlusion_none_matches_rme_parity():
    lights = [(2, 2, 215, 8)]
    assert compute_light_field(9, 9, lights) == compute_light_field(
        9, 9, lights, is_opaque=None
    )
