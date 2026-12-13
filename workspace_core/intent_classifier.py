"""Deterministic intent classification for the first Planner phase."""

from __future__ import annotations

from typing import Any


_CATEGORIES = {
    "terrain": ("terrain", "ground", "biome", "landscape", "terreno", "suelo", "bioma"),
    "architecture": ("building", "architecture", "house", "dungeon", "city", "casa", "edificio", "mazmorra", "ciudad"),
    "gameplay": ("monster", "spawn", "combat", "gameplay", "monstruo", "respawn", "combate"),
    "decoration": ("doodad", "decoration", "nature", "decoracion", "naturaleza"),
    "connectivity": ("stairs", "ladder", "connector", "route", "escalera", "conector", "ruta"),
}


def classify_intent(intent: dict[str, Any], blueprint: dict[str, Any] | None = None, gameplay: dict[str, Any] | None = None) -> dict[str, Any]:
    values = [intent, blueprint or {}, gameplay or {}]
    text = " ".join(str(value).casefold() for value in values)
    scores = {
        category: sum(1 for term in terms if term in text)
        for category, terms in _CATEGORIES.items()
    }
    matched = tuple(category for category, score in scores.items() if score > 0)
    if not matched:
        return {"status": "BLOCKED", "category": "ambiguous", "categories": (), "scores": scores}
    category = matched[0] if len(matched) == 1 else "mixed"
    return {"status": "PASS", "category": category, "categories": matched, "scores": scores}
