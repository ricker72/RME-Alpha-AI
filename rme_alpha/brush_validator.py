# rme_alpha/brush_tile_validator.py
# Validador de brush por tile antes de pintar.
#
# Valida si un brush específico puede pintarse en un tile específico,
# considerando el tipo de brush, tipo de tile, y estado actual del tile.
#
# Inspirado en el sistema de validación de Canary (brush.canDraw).

from __future__ import annotations

from typing import Optional, Dict, Any, List, Tuple
from enum import Enum


class TileType(str, Enum):
    GROUND = 'ground'
    WALL = 'wall'
    DOODAD = 'doodad'
    CARPET = 'carpet'
    TABLE = 'table'
    RAW = 'raw'
    EMPTY = 'empty'
    WATER = 'water'
    LAVA = 'lava'


class TileState(str, Enum):
    EMPTY = 'empty'
    OCCUPIED = 'occupied'
    BLOCKED = 'blocked'
    WATER = 'water'
    LAVA = 'lava'



class BrushTileValidator:
    """Valida si un brush puede pintarse en un tile específico.

    Valida si un brush específico puede pintarse en un tile específico,
    considerando el tipo de brush, tipo de tile, y estado actual del tile.

    Inspirado en el sistema de validación de Canary (brush.canDraw).
    """

    def __init__(self):
        self._tile_type_cache: Dict[str, TileType] = {}
        self._tile_state_cache: Dict[str, TileState] = {}

    def validate(
        self,
        brush_type: str,
        tile_info: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Valida si un brush puede pintarse en un tile específico.

        Args:
            brush_type: Tipo de brush (ground, wall, doodad, etc.)
            tile_info: Información del tile (walkable, ground_id, items, etc.)

        Returns:
            Dict con:
                - valid: bool, si se puede pintar
                - reason: str, razón si no se puede pintar
                - suggested_brush: str, brush alternativo sugerido
        """
        tile_type = self._classify_tile(tile_info)
        tile_state = self._get_tile_state(tile_info)

        # Reglas de validación por tipo de brush
        validation_rules = {
            'ground': self._validate_ground,
            'wall': self._validate_wall,
            'doodad': self._validate_doodad,
            'carpet': self._validate_carpet,
            'table': self._validate_table,
            'door': self._validate_door,
            'stair': self._validate_stair,
            'teleport': self._validate_teleport,
            'raw': self._validate_raw,
            'spawn': self._validate_spawn,
        }

        validator = validation_rules.get(brush_type)
        if validator is None:
            return {
                'valid': False,
                'reason': 'Tipo de brush no soportado: ' + brush_type,
                'suggested_brush': None,
            }

        return validator(tile_info, tile_type, tile_state)

    def _classify_tile(self, tile_info: Dict[str, Any]) -> TileType:
        """Clasifica el tipo de tile basado en su información."""
        ground_id = tile_info.get("ground_id")
        items = tile_info.get("items", [])
        walkable = tile_info.get("walkable", True)

        if not ground_id and not items:
            return TileType.EMPTY

        if ground_id:
            # Verificar si es agua, lava, etc.
            ground_id_str = str(ground_id)
            if ground_id_str in ("200", "201", "202", "203"):
                return TileType.WATER
            if ground_id_str in ("300", "301", "302"):
                return TileType.LAVA
            return TileType.GROUND

        if items:
            return TileType.GROUND

        return TileType.EMPTY

    def _get_tile_state(self, tile_info: Dict[str, Any]) -> TileState:
        """Devuelve el estado del tile."""
        walkable = tile_info.get("walkable", True)
        ground_id = tile_info.get("ground_id")
        items = tile_info.get("items", [])

        if not walkable:
            return TileState.BLOCKED

        if not ground_id and not items:
            return TileState.EMPTY

        return TileState.OCCUPIED

    def _validate_ground(
        self,
        tile_info: Dict[str, Any],
        tile_type: TileType,
        tile_state: TileState,
    ) -> Dict[str, Any]:
        """Valida brush de suelo."""
        if tile_state == TileState.BLOCKED:
            return {
                'valid': False,
                'reason': 'No se puede pintar suelo en tile bloqueado',
                'suggested_brush': None,
            }

        if tile_type == TileType.WATER:
            return {
                'valid': False,
                'reason': 'No se puede pintar suelo sobre agua',
                'suggested_brush': None,
            }

        return {"valid": True, "reason": "", "suggested_brush": None}

    def _validate_wall(
        self,
        tile_info: Dict[str, Any],
        tile_type: TileType,
        tile_state: TileState,
    ) -> Dict[str, Any]:
        """Valida brush de pared."""
        if tile_state == TileState.EMPTY:
            return {
                'valid': False,
                'reason': 'No se puede pintar pared en tile vacío',
                'suggested_brush': 'ground',
            }

        if tile_type == TileType.WATER:
            return {
                'valid': False,
                'reason': 'No se puede pintar pared sobre agua',
                'suggested_brush': None,
            }

        return {"valid": True, "reason": "", "suggested_brush": None}

    def _validate_doodad(
        self,
        tile_info: Dict[str, Any],
        tile_type: TileType,
        tile_state: TileState,
    ) -> Dict[str, Any]:
        """Valida brush de doodad."""
        if tile_state == TileState.BLOCKED:
            return {
                'valid': False,
                'reason': 'No se puede pintar doodad en tile bloqueado',
                'suggested_brush': None,
            }

        if tile_type == TileType.WATER:
            return {
                'valid': False,
                'reason': 'No se puede pintar doodad sobre agua',
                'suggested_brush': None,
            }

        return {"valid": True, "reason": "", "suggested_brush": None}

    def _validate_carpet(
        self,
        tile_info: Dict[str, Any],
        tile_type: TileType,
        tile_state: TileState,
    ) -> Dict[str, Any]:
        """Valida brush de alfombra."""
        if tile_state == TileState.EMPTY:
            return {
                'valid': False,
                'reason': 'No se puede pintar alfombra en tile vacío',
                'suggested_brush': 'ground',
            }

        if tile_type == TileType.WATER:
            return {
                'valid': False,
                'reason': 'No se puede pintar alfombra sobre agua',
                'suggested_brush': None,
            }

        return {"valid": True, "reason": "", "suggested_brush": None}

    def _validate_table(
        self,
        tile_info: Dict[str, Any],
        tile_type: TileType,
        tile_state: TileState,
    ) -> Dict[str, Any]:
        """Valida brush de mesa."""
        if tile_state == TileState.EMPTY:
            return {
                'valid': False,
                'reason': 'No se puede pintar mesa en tile vacío',
                'suggested_brush': 'ground',
            }

        if tile_type == TileType.WATER:
            return {
                'valid': False,
                'reason': 'No se puede pintar mesa sobre agua',
                'suggested_brush': None,
            }

        return {"valid": True, "reason": "", "suggested_brush": None}

    def _validate_door(
        self,
        tile_info: Dict[str, Any],
        tile_type: TileType,
        tile_state: TileState,
    ) -> Dict[str, Any]:
        """Valida brush de puerta."""
        if tile_state == TileState.EMPTY:
            return {
                'valid': False,
                'reason': 'No se puede pintar puerta en tile vacío',
                'suggested_brush': 'ground',
            }

        if tile_type == TileType.WATER:
            return {
                'valid': False,
                'reason': 'No se puede pintar puerta sobre agua',
                'suggested_brush': None,
            }

        return {"valid": True, "reason": "", "suggested_brush": None}

    def _validate_stair(
        self,
        tile_info: Dict[str, Any],
        tile_type: TileType,
        tile_state: TileState,
    ) -> Dict[str, Any]:
        """Valida brush de escalera."""
        return self._validate_door(tile_info, tile_type, tile_state)

    def _validate_teleport(
        self,
        tile_info: Dict[str, Any],
        tile_type: TileType,
        tile_state: TileState,
    ) -> Dict[str, Any]:
        """Valida brush de teleporte."""
        return self._validate_door(tile_info, tile_type, tile_state)

    def _validate_raw(
        self,
        tile_info: Dict[str, Any],
        tile_type: TileType,
        tile_state: TileState,
    ) -> Dict[str, Any]:
        """Valida brush RAW (siempre válido)."""
        return {"valid": True, "reason": "", "suggested_brush": None}

    def _validate_spawn(
        self,
        tile_info: Dict[str, Any],
        tile_type: TileType,
        tile_state: TileState,
    ) -> Dict[str, Any]:
        """Valida brush de spawn."""
        if tile_state == TileState.BLOCKED:
            return {
                'valid': False,
                'reason': 'No se puede pintar spawn en tile bloqueado',
                'suggested_brush': None,
            }

        return {"valid": True, "reason": "", "suggested_brush": None}



def validate_brush_for_tile(
    brush_type: str,
    tile_info: Dict[str, Any],
) -> Dict[str, Any]:
    """Función de conveniencia: valida si un brush puede ser aplicado a un tile."""
    validator = BrushTileValidator()
    return validator.validate(brush_type, tile_info)


if __name__ == "__main__":
    # Test rápido
    validator = BrushTileValidator()

    # Test 1: Ground brush en tile walkable -> debería pasar
    result = validator.validate("ground", {"walkable": True, "ground_id": None, "items": []})
    print("Test 1 - Ground en tile walkable: " + str(result["valid"]) + " - " + result["reason"])
    assert result["valid"] == True

    # Test 2: Ground brush en tile NO walkable -> debería fallar
    result = validator.validate("ground", {"walkable": False, "ground_id": None, "items": []})
    print("Test 2 - Ground en tile NO walkable: " + str(result["valid"]) + " - " + result["reason"])
    assert not result["valid"]

    # Test 3: Wall brush en tile NO walkable -> debería pasar
    result = validator.validate("wall", {"walkable": False, "ground_id": None, "items": []})
    print("Test 3 - Wall en tile NO walkable: " + str(result["valid"]) + " - " + result["reason"])
    assert result["valid"] == True

    # Test 4: Wall brush en tile walkable -> debería fallar
    result = validator.validate("wall", {"walkable": True, "ground_id": None, "items": []})
    print("Test 4 - Wall en tile walkable: " + str(result["valid"]) + " - " + result["reason"])
    assert not result["valid"]

    # Test 5: Doodad brush en tile walkable con pocos ítems -> debería pasar
    result = validator.validate("doodad", {"walkable": True, "ground_id": None, "items": [100]})
    print("Test 5 - Doodad en tile walkable con ítems: " + str(result["valid"]) + " - " + result["reason"])
    assert result["valid"] == True

    # Test 6: RAW brush siempre pasa
    result = validator.validate("raw", {"walkable": False, "ground_id": None, "items": []})
    print("Test 6 - RAW en cualquier tile: " + str(result["valid"]) + " - " + result["reason"])
    assert result["valid"] == True

    print("\nTodos los tests de T55 pasaron correctamente")