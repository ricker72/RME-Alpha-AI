"""File-spawn overlay: ``<map>-monster.xml`` / ``<map>-npc.xml`` sidecars.

Upstream contract (remeres-map-editor ``source/iomap_otbm.cpp``,
``IOMapOTBM::loadSpawnsMonster`` / ``loadSpawnsNpc``):

- ``<monsters>`` root with ``<monster name centerx centery centerz radius>``
  spawn nodes, each holding nested ``<monster name x y z spawntime/>``
  candidate entries.
- ``<npcs>`` root with ``<npc name centerx centery centerz radius>`` spawn
  nodes, each holding nested ``<npc name x y z spawntime/>`` entries.
- Spawns attach to the center tile (``tile->spawnMonster`` /
  ``tile->spawnNpc``); duplicates keep the first entry with a warning.
- Bad positions (x/y == 0), ``radius < 1`` and nameless candidates are
  discarded, never invented.

The emitted spawn dicts reuse the in-session brush shape from
``CreatureSpawnBrushEngine`` (``kind/x/y/z/radius/spawntime`` plus
``candidates``), so renderers, panels and the controller treat file spawns
exactly like placed ones. ``source="file"`` marks the provenance.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from workspace_core.interfaces import TileStack
from workspace_core.xml_guard import XmlGuardError, read_xml_guarded

DEFAULT_SPAWNTIME = 60
MAX_SPAWNTIME = 3600
# Shared-file policy: spawn sidecars travel with shared maps, so they parse
# under the XML guard (no DTD/entities, bounded size).
MAX_SIDECAR_BYTES = 8 * 1024 * 1024

DEFAULT_SPAWNTIME = 60
MAX_SPAWNTIME = 3600


def _spawn_time(raw: Any) -> int:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError, AttributeError):
        return DEFAULT_SPAWNTIME
    if value <= 0:
        return DEFAULT_SPAWNTIME
    return min(MAX_SPAWNTIME, value)


def _parse_sidecar(
    path: Path,
    kind: str,
    root_tag: str,
    entry_tag: str,
    spawns: dict[tuple[int, int, int], dict[str, Any]],
    diagnostics: list[str],
) -> None:
    try:
        root = read_xml_guarded(path, max_bytes=MAX_SIDECAR_BYTES, what=f"{kind} spawn sidecar")
    except XmlGuardError as exc:
        diagnostics.append(f"Invalid {kind} spawn sidecar {path.name}: {exc}")
        return
    if root.tag.casefold() != root_tag:
        diagnostics.append(
            f"Invalid {kind} spawn sidecar {path.name}: root is "
            f"<{root.tag}>, expected <{root_tag}>"
        )
        return
    before = sum(1 for spawn in spawns.values() if spawn.get("kind") == kind)
    for node in root:
        if node.tag.casefold() != entry_tag:
            continue
        try:
            x = int(str(node.get("centerx") or "").strip())
            y = int(str(node.get("centery") or "").strip())
            z = int(str(node.get("centerz") or "").strip())
            radius = int(str(node.get("radius") or "").strip())
        except (TypeError, ValueError, AttributeError):
            diagnostics.append(
                f"Bad position data on one {kind} spawn in {path.name}, discarding..."
            )
            continue
        if x == 0 or y == 0:
            diagnostics.append(
                f"Bad position data on one {kind} spawn in {path.name}, discarding..."
            )
            continue
        if radius < 1:
            diagnostics.append(
                f"Couldn't read radius of {kind} spawn in {path.name}, discarding..."
            )
            continue
        key = (x, y, z)
        if key in spawns:
            diagnostics.append(
                f"Duplicate {kind} spawn on position {x}:{y}:{z} in {path.name}; "
                "keeping the first."
            )
            continue
        candidates: list[str] = []
        candidate_positions: list[dict[str, Any]] = []
        broken = False
        for child in node:
            if child.tag.casefold() != entry_tag:
                continue
            name = (child.get("name") or "").strip()
            if not name:
                diagnostics.append(
                    f"Bad {kind} position data, discarding {kind} at spawn "
                    f"{x}:{y}:{z} due to missing name."
                )
                broken = True
                break
            candidates.append(name)
            try:
                candidate_positions.append({
                    "name": name,
                    "kind": kind,
                    "x": x + int(str(child.get("x") or "0")),
                    "y": y + int(str(child.get("y") or "0")),
                    "z": z + int(str(child.get("z") or "0")),
                    "spawntime": _spawn_time(child.get("spawntime") or node.get("spawntime")),
                    "source": "file_spawn_preview",
                })
            except (TypeError, ValueError):
                diagnostics.append(f"Bad {kind} candidate position at spawn {x}:{y}:{z}; preview skipped.")
        if broken:
            continue
        spawn: dict[str, Any] = {
            "kind": kind,
            "x": x,
            "y": y,
            "z": z,
            "radius": radius,
            "spawntime": _spawn_time(node.get("spawntime")),
            "candidates": tuple(candidates),
            "candidate_positions": tuple(candidate_positions),
            "source": "file",
        }
        spawns[key] = spawn
    added = sum(1 for spawn in spawns.values() if spawn.get("kind") == kind) - before
    diagnostics.append(f"Loaded {added} {kind} file spawn(s) from {path.name}")


def parse_spawn_sidecars(
    map_path: str | Path,
) -> tuple[dict[tuple[int, int, int], dict[str, Any]], tuple[str, ...]]:
    """Parse ``<stem>-monster.xml`` / ``<stem>-npc.xml`` next to an .otbm.

    Returns ``({(x, y, z): spawn_dict}, diagnostics)``. Missing sidecars are
    normal (maps without external spawns) and yield no diagnostics; malformed
    files are reported and skipped, never raised.
    """
    try:
        base = Path(map_path).expanduser()
    except (TypeError, ValueError):
        return {}, ()
    spawns: dict[tuple[int, int, int], dict[str, Any]] = {}
    diagnostics: list[str] = []
    for kind, root_tag, entry_tag in (
        ("monster", "monsters", "monster"),
        ("npc", "npcs", "npc"),
    ):
        sidecar = base.with_name(f"{base.stem}-{kind}.xml")
        try:
            is_file = sidecar.is_file()
        except OSError:
            continue
        if not is_file:
            continue
        _parse_sidecar(sidecar, kind, root_tag, entry_tag, spawns, diagnostics)
    return spawns, tuple(diagnostics)


def merge_file_spawn(
    stack: TileStack,
    file_spawns: dict[tuple[int, int, int], dict[str, Any]] | None,
) -> TileStack:
    """Attach a file spawn and its representative creature preview.

    Never overwrites an in-session spawn/creature placement: file data only
    fills empty slots, so brush work always wins over the map file.  RME's
    sidecar contains spawn candidates rather than live OTBM creatures; the
    Workspace viewport still needs one visual creature at the spawn center so
    Show monsters/NPCs can display the configured looktype.  The first
    candidate is the deterministic preview, while the complete candidate list
    remains on ``spawn`` for editing and export.
    """
    if not file_spawns or stack.spawn is not None or stack.creature is not None:
        return stack
    spawn = file_spawns.get((stack.coord.x, stack.coord.y, stack.coord.z))
    if spawn is not None:
        spawn_copy = dict(spawn)
        candidates = tuple(spawn_copy.get("candidates") or ())
        creature = None
        if candidates:
            creature = {
                "name": str(candidates[0]),
                "kind": str(spawn_copy.get("kind", "monster")),
                "source": "file_spawn_preview",
            }
        return replace(stack, spawn=spawn_copy, creature=creature)
    for source_spawn in file_spawns.values():
        for candidate in tuple(source_spawn.get("candidate_positions", ()) or ()):
            if (candidate.get("x"), candidate.get("y"), candidate.get("z")) == (
                stack.coord.x, stack.coord.y, stack.coord.z
            ):
                return replace(stack, creature=dict(candidate))
    return stack
