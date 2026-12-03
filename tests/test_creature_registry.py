"""Creature registry: bundled resources/creatures looktypes oficiales."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from workspace_core.rendering.creature_look import CreatureLookResolver


def _resolver() -> CreatureLookResolver:
    return CreatureLookResolver(monster_roots=(), npc_roots=())


def test_bundled_registry_is_default_fallback():
    resolver = _resolver()
    assert any(str(p).endswith("creatures") for p in resolver._roots["monster"])


def test_monster_looktype_with_colors():
    look = _resolver().resolve({"name": "1st Mate Ratticus", "kind": "monster"})
    assert look is not None
    assert (look.look_type, look.head, look.body, look.legs, look.feet) == (532, 76, 79, 76, 76)


def test_monster_lookitem_without_outfit():
    look = _resolver().resolve({"name": "a carved stone tile", "kind": "monster"})
    assert look is not None
    assert (look.look_type, look.look_item) == (0, 516)


def test_npc_looktype_with_colors():
    look = _resolver().resolve({"name": "A Bearded Woman", "kind": "npc"})
    assert look is not None
    assert (look.look_type, look.head, look.body, look.legs, look.feet) == (140, 60, 22, 24, 32)


def test_unknown_creature_returns_none_with_diagnostic():
    resolver = _resolver()
    assert resolver.resolve({"name": "No Existe Este Bicho", "kind": "monster"}) is None
    assert any("No Existe Este Bicho" in message for message in resolver.diagnostics())


def test_registry_is_version_independent():
    """El folder bundled de creatures es el mismo para cualquier versión:
    el look no cambia con el material root activo. Los directorios Lua de
    Preferencias siguen teniendo precedencia (ver test_creature_lua_dirs)."""
    from workspace_core.asset_versions import material_root_for_version

    for version in ("15.30", "15.33.6ef2e8", "15.24.95dcf3", None):
        material_root_for_version(version)  # no debe afectar al resolver
        look = _resolver().resolve({"name": "A Greedy Eye", "kind": "monster"})
        assert look is not None and look.look_type == 925, version


def test_registry_volume():
    registry = _resolver()._build_registry()
    assert len(registry) > 2800


def test_creature_renders_true_looktype(synthetic_client_assets):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from workspace_core.interfaces import TileCoord, TileStack
    from workspace_core.rendering.render_context import RenderContext
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    renderer = create_tile_renderer(None)
    stack = TileStack(
        coord=TileCoord(0, 0, 7),
        ground_id=4599,
        items=(),
        creature={"name": "A Greedy Eye", "kind": "monster"},
    )
    commands = renderer.draw_commands(stack, RenderContext(elapsed_ms=0))
    creature_cmds = [c for c in commands if c.layer == "Creature"]
    assert len(creature_cmds) == 1
    assert creature_cmds[0].appearance_id == 925
    result = renderer.render(stack, RenderContext(elapsed_ms=0))
    assert result.pixmap is not None and not result.pixmap.isNull()
    assert not result.diagnostics
