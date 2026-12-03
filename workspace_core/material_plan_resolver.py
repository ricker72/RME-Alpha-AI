"""Resolve semantic material requests against certified brush definitions."""

from __future__ import annotations

from typing import Any, Iterable


def resolve_material_families(request: dict[str, Any], brushes: Iterable[Any]) -> dict[str, Any]:
    definitions = tuple(brushes)
    resolved: dict[str, Any] = {}
    missing: list[str] = []
    for role, desired in request.items():
        terms = _terms(desired)
        candidates = tuple(
            brush for brush in definitions
            if brush.enabled and any(term in f"{brush.name} {brush.tileset} {brush.id}".casefold() for term in terms)
        )
        if not candidates:
            missing.append(str(role))
            continue
        candidates = tuple(sorted(candidates, key=lambda brush: (brush.brush_type != "ground", len(brush.name))))
        selected = candidates[0]
        resolved[str(role)] = {
            "family": selected.id,
            "name": selected.name,
            "brush_type": selected.brush_type,
            "tileset": selected.tileset,
            "source": selected.source_file,
            "candidate_count": len(candidates),
        }
    return {"status": "PASS" if not missing else "BLOCKED", "resolved": resolved,
            "missing_roles": tuple(missing), "authority": "certified brush database"}


def _terms(value: Any) -> tuple[str, ...]:
    if isinstance(value, (list, tuple)):
        return tuple(str(item).casefold() for item in value if str(item).strip())
    return tuple(part.casefold() for part in str(value).replace("/", " ").replace("-", " ").split() if part)
