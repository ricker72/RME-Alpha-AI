"""Certified spatial placement rules shared by AI, MCP, procedural, and manual edits."""

from __future__ import annotations

from workspace_core.interfaces import CoreOperationResult, TileStack


def validate_stack_placement(stack: TileStack) -> CoreOperationResult:
    """Reject impossible semantic placements before Core mutates state."""
    zone = str(stack.zone or "").strip().casefold()
    if not zone:
        return CoreOperationResult(True, "No spatial restriction declared")
    if zone in {"water", "deep_water", "ocean", "river", "lake"}:
        if stack.items or stack.creature is not None or stack.spawn is not None or stack.house_id is not None:
            return CoreOperationResult(
                False,
                "Objects, spawns, houses, and creatures cannot be placed in water zones",
                blocker="PLACEMENT-WATER-COLLISION",
            )
    if zone in {"mountain_interior", "mountain_core", "void_boundary"}:
        if stack.items or stack.creature is not None or stack.spawn is not None or stack.house_id is not None:
            return CoreOperationResult(
                False,
                "Gameplay objects cannot be placed inside mountain or void-boundary zones",
                blocker="PLACEMENT-MOUNTAIN-COLLISION",
            )
    if zone in {"border", "cliff_edge", "water_edge"} and stack.house_id is not None:
        return CoreOperationResult(
            False,
            "Houses cannot occupy terrain borders or water edges",
            blocker="PLACEMENT-BORDER-COLLISION",
        )
    return CoreOperationResult(True, "Spatial placement accepted")
