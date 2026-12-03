"""NPC/monster visibility: file spawns, per-kind spawn toggles, look fallback.

Regression tests for "npc/monster don't appear with Show monsters/npcs on":

- Upstream RME attaches ``<map>-monster.xml`` / ``<map>-npc.xml`` sidecar
  spawns to tiles at load (IOMapOTBM::loadSpawnsMonster/loadSpawnsNpc).
- Show monster spawns / Show NPC spawns gate their own ring each (upstream
  show_spawns_monster / show_spawns_npc are independent flags).
- Unknown looks must fall back to outfit 197, never vanish silently
  (upstream MapDrawer::BlitCreature Carl-bot tribute).
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

from workspace_core.editor.spawn_sidecar_loader import (
    merge_file_spawn,
    parse_spawn_sidecars,
)
from workspace_core.interfaces import TileCoord, TileStack
from workspace_core.rendering.render_context import RenderContext


def _write(tmp_path: Path, stem: str, kind: str, body: str) -> Path:
    base = tmp_path / f"{stem}.otbm"
    base.write_bytes(b"OTBM")
    sidecar = tmp_path / f"{stem}-{kind}.xml"
    root = "monsters" if kind == "monster" else "npcs"
    sidecar.write_text(f"<{root}>{body}</{root}>", encoding="utf-8")
    return base


def test_sidecar_parses_monster_and_npc(tmp_path):
    base = _write(
        tmp_path,
        "spawntest",
        "monster",
        '<monster name="Spawn" centerx="100" centery="100" centerz="7" radius="3">'
        '<monster name="Rat" x="101" y="100" z="7" spawntime="60"/>'
        "</monster>",
    )
    _write(
        tmp_path,
        "spawntest",
        "npc",
        '<npc name="Spawn" centerx="110" centery="100" centerz="7" radius="2">'
        '<npc name="Banker" x="110" y="101" z="7" spawntime="90"/>'
        "</npc>",
    )
    spawns, diagnostics = parse_spawn_sidecars(base)
    assert spawns[(100, 100, 7)]["kind"] == "monster"
    assert spawns[(100, 100, 7)]["radius"] == 3
    assert spawns[(100, 100, 7)]["candidates"] == ("Rat",)
    assert spawns[(100, 100, 7)]["spawntime"] == 60
    assert spawns[(110, 100, 7)]["kind"] == "npc"
    assert spawns[(110, 100, 7)]["candidates"] == ("Banker",)
    assert any("monster" in line for line in diagnostics)
    assert any("npc" in line for line in diagnostics)


def test_sidecar_rejects_bad_entries(tmp_path):
    base = _write(
        tmp_path,
        "badspawns",
        "monster",
        '<monster name="Zero" centerx="0" centery="50" centerz="7" radius="3"/>'
        '<monster name="NoRadius" centerx="60" centery="50" centerz="7" radius="0"/>'
        '<monster name="First" centerx="70" centery="50" centerz="7" radius="2"/>'
        '<monster name="Dupe" centerx="70" centery="50" centerz="7" radius="4"/>'
        '<monster name="Nameless" centerx="80" centery="50" centerz="7" radius="2">'
        '<monster x="81" y="50" z="7" spawntime="60"/>'
        "</monster>",
    )
    spawns, diagnostics = parse_spawn_sidecars(base)
    assert (0, 50, 7) not in spawns
    assert (60, 50, 7) not in spawns
    assert spawns[(70, 50, 7)]["radius"] == 2  # first wins
    assert (80, 50, 7) not in spawns  # nameless candidate discards the spawn
    assert any("Duplicate" in line for line in diagnostics)


def test_sidecar_missing_files_ok(tmp_path):
    base = tmp_path / "lonely.otbm"
    base.write_bytes(b"OTBM")
    spawns, diagnostics = parse_spawn_sidecars(base)
    assert spawns == {}
    assert diagnostics == ()


def test_merge_file_spawn_never_overwrites():
    file_spawns = {
        (10, 10, 7): {
            "kind": "monster", "x": 10, "y": 10, "z": 7,
            "radius": 3, "spawntime": 60, "source": "file",
        }
    }
    empty = TileStack(coord=TileCoord(10, 10, 7), ground_id=100)
    merged = merge_file_spawn(empty, file_spawns)
    assert merged.spawn is not None and merged.spawn["source"] == "file"
    assert merged.creature is None  # no candidates means no preview to draw
    assert empty.spawn is None  # input untouched

    owned = TileStack(
        coord=TileCoord(10, 10, 7), ground_id=100,
        spawn={"kind": "npc", "x": 10, "y": 10, "z": 7, "radius": 1, "spawntime": 30},
    )
    assert merge_file_spawn(owned, file_spawns).spawn["kind"] == "npc"

    elsewhere = TileStack(coord=TileCoord(1, 1, 7), ground_id=100)
    assert merge_file_spawn(elsewhere, file_spawns).spawn is None
    assert merge_file_spawn(empty, None).spawn is None


def test_merge_file_spawn_creates_looktype_preview_from_first_candidate():
    file_spawns = {
        (10, 10, 7): {
            "kind": "monster", "x": 10, "y": 10, "z": 7,
            "radius": 3, "spawntime": 60, "source": "file",
            "candidates": ("Azure Frog", "Bog Frog"),
        }
    }
    stack = TileStack(coord=TileCoord(10, 10, 7), ground_id=100)
    merged = merge_file_spawn(stack, file_spawns)
    assert merged.creature == {
        "name": "Azure Frog", "kind": "monster", "source": "file_spawn_preview"
    }


def test_merge_file_spawn_preview_preserves_placed_creature():
    file_spawns = {
        (10, 10, 7): {
            "kind": "npc", "x": 10, "y": 10, "z": 7,
            "radius": 1, "spawntime": 60, "source": "file",
            "candidates": ("Banker",),
        }
    }
    placed = {"name": "Custom NPC", "kind": "npc", "looktype": 128}
    stack = TileStack(coord=TileCoord(10, 10, 7), ground_id=100, creature=placed)
    assert merge_file_spawn(stack, file_spawns).creature == placed


def test_merge_file_spawn_draws_candidate_at_declared_position():
    file_spawns = {
        (10, 10, 7): {
            "kind": "monster", "x": 10, "y": 10, "z": 7,
            "radius": 3, "spawntime": 60, "source": "file",
            "candidates": ("Azure Frog",),
            "candidate_positions": ({
                "name": "Azure Frog", "kind": "monster",
                "x": 11, "y": 10, "z": 7,
            },),
        }
    }
    stack = TileStack(coord=TileCoord(11, 10, 7), ground_id=100)
    merged = merge_file_spawn(stack, file_spawns)
    assert merged.spawn is None
    assert merged.creature is not None
    assert merged.creature["name"] == "Azure Frog"


def test_render_context_spawn_layers_default_on():
    context = RenderContext()
    assert context.show_monster_spawns is True
    assert context.show_npc_spawns is True


def _assets_available() -> bool:
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root

        return resolve_appearances_file(resolve_asset_root()) is not None
    except Exception:
        return False


def _ground_with_commands(renderer, coord):
    from workspace_core.rendering.render_context import RenderContext as Ctx

    for ground_id in (4526, 4527, 4532, 103, 106, 4405):
        stack = TileStack(coord=coord, ground_id=ground_id, items=(), flags=0)
        commands = renderer.draw_commands(stack, Ctx(elapsed_ms=0))
        if any(command.layer == "Ground" for command in commands):
            return ground_id
    return None


def test_spawn_rings_toggle_per_kind():
    """Show monster spawns / Show NPC spawns gate their own ring each.

    Upstream parity (map_drawer.cpp): show_spawns_monster and
    show_spawns_npc are independent flags.
    """
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    renderer = create_tile_renderer()
    coord = TileCoord(20, 20, 7)
    ground_id = _ground_with_commands(renderer, coord)
    if ground_id is None:
        import pytest

        pytest.skip("sin ground resoluble en el pack activo")

    def pixmap(kind, **flags):
        spawn = {"kind": kind, "x": 20, "y": 20, "z": 7, "radius": 2, "spawntime": 60}
        stack = TileStack(coord=coord, ground_id=ground_id, items=(), flags=0, spawn=spawn)
        result = renderer.render(stack, RenderContext(elapsed_ms=0, **flags))
        assert result.pixmap is not None
        return result.pixmap.toImage()

    monster_on = pixmap("monster")
    monster_off = pixmap("monster", show_monster_spawns=False)
    assert monster_on != monster_off
    # Hiding NPC spawns leaves the monster ring untouched.
    assert pixmap("monster", show_npc_spawns=False) != monster_off

    npc_on = pixmap("npc")
    npc_off = pixmap("npc", show_npc_spawns=False)
    assert npc_on != npc_off
    # Hiding monster spawns leaves the NPC ring untouched.
    assert pixmap("npc", show_monster_spawns=False) != npc_off


def test_unknown_creature_falls_back_to_197():
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    renderer = create_tile_renderer()
    try:
        fallback = renderer.appearance_resolver.resolve_category(197, 2)
    except Exception:
        fallback = None
    if fallback is None:
        import pytest

        pytest.skip("el pack activo no trae el outfit 197")
    stack = TileStack(
        coord=TileCoord(30, 30, 7), ground_id=None, items=(), flags=0,
        creature={"name": "NoExisteEsteBichoXYZ", "kind": "monster"},
    )
    commands = renderer.draw_commands(stack, RenderContext(elapsed_ms=0))
    creatures = [command for command in commands if command.layer == "Creature"]
    assert len(creatures) == 1
    assert creatures[0].appearance_id == 197


def _renderer_or_skip():
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    return create_tile_renderer()


def test_monsters_and_npcs_toggle_independently():
    """Show monsters / Show NPCs gate their own kind each (upstream parity)."""
    renderer = _renderer_or_skip()
    coord = TileCoord(40, 40, 7)
    monster = {"name": "1st Mate Ratticus", "kind": "monster"}
    npc = {"name": "A Beggar", "kind": "npc"}

    def layers(creature, **flags):
        stack = TileStack(coord=coord, ground_id=None, items=(), flags=0, creature=creature)
        commands = renderer.draw_commands(stack, RenderContext(elapsed_ms=0, **flags))
        return [command.layer for command in commands]

    assert "Creature" in layers(monster)
    assert "Creature" not in layers(monster, show_monsters=False)
    assert "Creature" in layers(monster, show_npcs=False)
    assert "Creature" in layers(npc)
    assert "Creature" not in layers(npc, show_npcs=False)
    assert "Creature" in layers(npc, show_monsters=False)


def test_house_tint_respects_houses_layer():
    renderer = _renderer_or_skip()
    coord = TileCoord(50, 50, 7)
    ground_id = _ground_with_commands(renderer, coord)
    if ground_id is None:
        import pytest

        pytest.skip("sin ground resoluble en el pack activo")
    stack = TileStack(coord=coord, ground_id=ground_id, items=(), flags=0, house_id=5)
    on = renderer.render(stack, RenderContext(elapsed_ms=0, show_houses=True)).pixmap
    off = renderer.render(stack, RenderContext(elapsed_ms=0, show_houses=False)).pixmap
    assert on is not None and off is not None
    assert on.toImage() != off.toImage()
    plain = TileStack(coord=coord, ground_id=ground_id, items=(), flags=0)
    assert (
        renderer.render(plain, RenderContext(elapsed_ms=0, show_houses=True)).pixmap.toImage()
        == renderer.render(plain, RenderContext(elapsed_ms=0, show_houses=False)).pixmap.toImage()
    )


def test_special_tint_marks_protection_zone():
    renderer = _renderer_or_skip()
    coord = TileCoord(60, 60, 7)
    ground_id = _ground_with_commands(renderer, coord)
    if ground_id is None:
        import pytest

        pytest.skip("sin ground resoluble en el pack activo")
    pz = TileStack(coord=coord, ground_id=ground_id, items=(), flags=1)
    on = renderer.render(pz, RenderContext(elapsed_ms=0, show_special=True)).pixmap
    off = renderer.render(pz, RenderContext(elapsed_ms=0, show_special=False)).pixmap
    assert on is not None and off is not None
    assert on.toImage() != off.toImage()
    normal = TileStack(coord=coord, ground_id=ground_id, items=(), flags=0)
    assert (
        renderer.render(normal, RenderContext(elapsed_ms=0, show_special=True)).pixmap.toImage()
        == renderer.render(normal, RenderContext(elapsed_ms=0, show_special=False)).pixmap.toImage()
    )
