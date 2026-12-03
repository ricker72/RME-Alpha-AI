"""Outfit rendering parity: máscara combinada + pose de pie sin montura."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from workspace_core.interfaces import TileCoord, TileStack
from workspace_core.rendering.render_context import RenderContext


def _renderer():
    from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    try:
        path = resolve_appearances_file(resolve_asset_root())
    except Exception:
        path = None
    if path is None:
        pytest.skip("sin appearances-*.dat")
    QApplication.instance() or QApplication([])
    return create_tile_renderer(None)


def _commands(renderer, look, z=7):
    stack = TileStack(coord=TileCoord(0, 0, z), creature=look)
    return renderer.draw_commands(stack, RenderContext(elapsed_ms=0))


def test_mask_never_drawn_standalone(synthetic_client_assets):
    renderer = _renderer()
    commands = _commands(renderer, {"looktype": 128, "addon": 3, "direction": 2})
    assert len(commands) == 1
    command = commands[0]
    # 3 celdas (base + 2 addon rows), 1 sprite combinado por celda (antes 6 con máscaras).
    assert len(command.sprite_ids) == 3
    appearance = renderer.appearance_resolver.resolve_category(128, 2)
    assert appearance is not None
    mask_positions = {
        appearance.sprite_ids[(position + 1) % len(appearance.sprite_ids)]
        for position in range(0, len(appearance.sprite_ids), 2)
    }
    assert not (set(command.sprite_ids) & mask_positions)


def test_unmounted_pose_ignores_floor(synthetic_client_assets):
    renderer = _renderer()
    look = {"looktype": 128, "addon": 3, "direction": 2}
    even = _commands(renderer, look, z=6)
    odd = _commands(renderer, look, z=7)
    assert [command.sprite_ids for command in even] == [command.sprite_ids for command in odd]
    # Pose de pie (pattern_z=0): 5987 es la celda base sur de pie.
    assert even[0].sprite_ids[0] == 5987


def test_colored_outfit_combines_without_mask(synthetic_client_assets):
    renderer = _renderer()
    commands = _commands(
        renderer,
        {"looktype": 128, "addon": 3, "head": 20, "body": 40, "legs": 60, "feet": 80, "direction": 2},
    )
    assert len(commands[0].sprite_ids) == 3
    result = renderer.render(
        TileStack(
            coord=TileCoord(0, 0, 7),
            creature={"looktype": 128, "addon": 3, "head": 20, "body": 40, "legs": 60, "feet": 80, "direction": 2},
        ),
        RenderContext(elapsed_ms=0),
    )
    assert result.pixmap is not None and not result.pixmap.isNull()


def test_mounted_preview_composites_mount_and_rider(synthetic_client_assets):
    from panels.npc_maker_hud import NpcMakerHud

    _renderer()
    QApplication.instance() or QApplication([])
    hud = NpcMakerHud()
    try:
        renderer = hud._renderer_or_none()
        assert renderer is not None
        pixmap, hint = hud._render_mounted_preview(
            renderer,
            {"lookType": 128, "lookHead": 0, "lookBody": 0, "lookLegs": 0,
             "lookFeet": 0, "lookAddons": 3, "lookMount": 728},
        )
        assert pixmap is not None and not pixmap.isNull()
        assert hint == "Mounted preview (mount + sitting pose)."
        rider, _hint = hud._render_rider_preview(
            renderer,
            {"lookType": 128, "lookHead": 0, "lookBody": 0, "lookLegs": 0,
             "lookFeet": 0, "lookAddons": 3, "lookMount": 0},
        )
        assert rider is not None
        # El composite con montura no es el render del jinete solo.
        assert pixmap.size().toTuple() != rider.size().toTuple()
    finally:
        hud.close()


def test_mount_survives_apply_and_color_ui(synthetic_client_assets):
    from PySide6.QtCore import Qt

    from panels.npc_maker_hud import NpcMakerHud
    from workspace_core.npc_maker import NpcData, NpcOutfit

    _renderer()
    QApplication.instance() or QApplication([])
    hud = NpcMakerHud()
    try:
        hud._apply_npc(NpcData(outfit=NpcOutfit(lookType=128, lookMount=728, lookHead=12)))
        assert hud._mount_id() == 728
        assert hud.look_spin.value() == 128
        hud._pick_color(25)
        assert "Head #25" in hud.color_target_buttons["lookHead"].text()
        assert "#25" in hud.color_readout.text()
        hud.look_spin.setValue(128)
        hud._sync_outfit_selection()
        current = hud.outfit_list.currentItem()
        assert current is not None and int(current.data(Qt.UserRole)) == 128
    finally:
        hud.close()
