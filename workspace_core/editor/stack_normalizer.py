"""Normalize AI-proposed tile stacks using only certified catalog rules.

The certified mapper planner materializes proposals verbatim from its
generated OTBM. When a stack violates the certified ItemTypes rules - a
non-ground id occupying the ground layer, or an item order that differs
from the canonical ``Tile::addItem`` ordering - the visual gate blocks the
whole atomic commit and nothing reaches the viewport.

This module re-layers and re-orders the *same* certified ids. It never
invents, drops or substitutes ids: anything that cannot be fixed with the
certified catalog alone is left untouched and reported as a diagnostic, so
the fail-closed visual gate keeps owning the decision.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Iterable

from workspace_core.interfaces import TileStack


def _item_id(value: Any) -> int:
    """Extract the certified item id from an int, a dict or a catalog entry.

    The certified OTBM import exposes stack items either as plain ids or as
    dicts keyed by ``item_id``/``id`` - the same shapes the certified
    viewport observer accepts.
    """
    if isinstance(value, int):
        return int(value)
    if isinstance(value, dict):
        candidate = value.get("item_id", value.get("id"))
        if candidate is None:
            raise ValueError(f"stack item dict without a certified id: {value!r}")
        return int(candidate)
    return int(getattr(value, "id", value))


def _is_certified(catalog: Any, item_id: int) -> bool:
    return getattr(catalog.get(int(item_id)), "flag_source", "unknown") != "unknown"


def _is_real_ground(catalog: Any, item_id: int) -> bool:
    return _is_certified(catalog, item_id) and bool(
        getattr(catalog.get(int(item_id)), "is_ground", False)
    )


def _sort_items(items: tuple[Any, ...], catalog: Any) -> tuple[Any, ...]:
    """Order items with the certified ``Tile::addItem`` sequence.

    Preserves the original item objects when they are not plain ids, and
    refuses to touch a stack when the certified sorter returns a different
    multiset of ids (no id may be dropped or invented here).
    """
    if not items:
        return items
    ids = [_item_id(item) for item in items]
    ordered_ids = tuple(int(value) for value in catalog.sort_items(list(ids)))
    if sorted(ordered_ids) != sorted(ids):
        return items
    if ordered_ids == tuple(ids):
        return items
    if all(isinstance(item, int) for item in items):
        return ordered_ids
    pool: dict[int, list[Any]] = {}
    for item in items:
        pool.setdefault(_item_id(item), []).append(item)
    return tuple(pool[item_id].pop(0) for item_id in ordered_ids)


def normalize_tile_stack(
    stack: TileStack, catalog: Any, fallback_ground: int | None = None
) -> tuple[TileStack, tuple[str, ...]]:
    """Return ``(stack, diagnostics)`` normalized per certified catalog rules.

    Diagnostics: ``relayered_ground promoted=X demoted=Y`` when a real ground
    id replaces a non-ground id sitting in the ground layer - either found
    among the stack items or taken from ``fallback_ground`` (the certified
    ground majority of the proposal at the same floor) -, ``reordered_items``
    when the stack order changed, and ``left_blocked ...`` when a violation
    cannot be fixed without inventing ids (the stack is left untouched for
    the visual gate to block).
    """
    diagnostics: list[str] = []
    ground_id = stack.ground_id
    items = tuple(stack.items)

    if ground_id is not None and _is_certified(catalog, int(ground_id)):
        if not bool(getattr(catalog.get(int(ground_id)), "is_ground", False)):
            # Only plain-id stacks can be re-layered: injecting the demoted id
            # into dict/object item stacks would require inventing a new item
            # shape, so those stay untouched for the visual gate to block.
            can_relayer = all(isinstance(item, int) for item in items)
            replacement = None
            if can_relayer:
                replacement = next(
                    (item for item in items if _is_real_ground(catalog, _item_id(item))),
                    None,
                )
            demoted = int(ground_id)
            if replacement is not None:
                promoted = _item_id(replacement)
                ground_id = promoted
                items = (
                    tuple(item for item in items if _item_id(item) != promoted)
                    + (demoted,)
                )
                diagnostics.append(
                    f"relayered_ground promoted={promoted} demoted={demoted}"
                )
            elif (
                can_relayer
                and fallback_ground is not None
                and _is_real_ground(catalog, int(fallback_ground))
            ):
                promoted = int(fallback_ground)
                ground_id = promoted
                items = items + (demoted,)
                diagnostics.append(
                    f"relayered_ground promoted={promoted} demoted={demoted} (level fallback)"
                )
            else:
                reason = (
                    "stack items are not plain ids; re-layering would invent a shape"
                    if items
                    else "no certified ground id available at this level"
                )
                diagnostics.append(f"left_blocked ground={ground_id} ({reason})")

    ordered = _sort_items(items, catalog)
    if ordered != items:
        diagnostics.append("reordered_items")
        items = ordered

    return replace(stack, ground_id=ground_id, items=items), tuple(diagnostics)


def normalize_changes(
    changes: Iterable[dict[str, Any]], catalog: Any
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Normalize the ``after`` stack of every proposed tile change.

    The level fallback for non-ground ids stuck in the ground layer (e.g.
    generator stairs) is the most frequent certified ``is_ground`` id the
    proposal itself uses at the same floor - deterministic, tied by lowest
    id, and built only from ids already present in the diff. Floors without
    any proposed ground keep the fail-closed ``left_blocked`` behavior.

    Returns the changes (untouched when already valid) plus a summary dict
    with the counts of ``reordered_items``, ``relayered_ground`` and
    ``left_blocked`` stacks for materialization traceability.
    """
    from collections import Counter

    ground_histogram: dict[int, Counter[int]] = {}
    for change in changes:
        after = change.get("after") if isinstance(change, dict) else None
        if (
            isinstance(after, TileStack)
            and after.ground_id is not None
            and _is_real_ground(catalog, int(after.ground_id))
        ):
            ground_histogram.setdefault(after.coord.z, Counter())[int(after.ground_id)] += 1
    fallback_by_level = {
        level: min(counts, key=lambda item_id: (-counts[item_id], item_id))
        for level, counts in ground_histogram.items()
    }

    summary = {"reordered_items": 0, "relayered_ground": 0, "left_blocked": 0}
    normalized: list[dict[str, Any]] = []
    for change in changes:
        after = change.get("after") if isinstance(change, dict) else None
        if isinstance(after, TileStack):
            stack, diagnostics = normalize_tile_stack(
                after, catalog, fallback_by_level.get(after.coord.z)
            )
            for diagnostic in diagnostics:
                if diagnostic.startswith("relayered_ground"):
                    summary["relayered_ground"] += 1
                elif diagnostic.startswith("reordered_items"):
                    summary["reordered_items"] += 1
                elif diagnostic.startswith("left_blocked"):
                    summary["left_blocked"] += 1
            if stack != after:
                change = dict(change, after=stack)
        normalized.append(change)
    return normalized, summary
