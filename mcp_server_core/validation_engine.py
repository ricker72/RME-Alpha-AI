"""mcp_server_core/validation_engine.py

Validation Engine: valida parámetros de entrada de cada herramienta antes de
ejecutar. Reglas:
- Tipos correctos (int, str, bool, list)
- Rangos válidos (coordenadas dentro de 0–65535, z 0–15)
- No vacío para strings obligatorios
- Longitudes máximas para peticiones (MAX_REQUEST_CHARS = 4000)
"""

from __future__ import annotations

from typing import Any

from mcp_server_core.interfaces import ValidationDecision

MAX_REQUEST_CHARS = 4000
MAX_COORD = 65535
MAX_Z = 15


class ValidationEngine:
    """Validador de parámetros de herramientas MCP."""

    # ------------------------------------------------------------------
    # Validación genérica de herramientas
    # ------------------------------------------------------------------

    def validate_tool_args(self, tool_name: str, args: dict[str, Any]) -> ValidationDecision:
        """Valida los argumentos de una herramienta según su nombre."""
        if not isinstance(args, dict):
            return ValidationDecision(
                valid=False,
                reason="Arguments must be an object.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )

        # Reglas específicas por herramienta
        validators = {
            "rme_get_tile": self._validate_tile_coords,
            "rme_paint_tile": self._validate_paint_tile,
            "rme_erase_tile": self._validate_tile_coords,
            "rme_read_file": self._validate_file_path_arg,
            "rme_create_file": self._validate_create_file,
            "rme_edit_file": self._validate_edit_file,
            "rme_delete_file": self._validate_file_path_arg,
            "rme_rename_file": self._validate_rename_file,
            "rme_get_item_type_info": self._validate_item_id,
            "rme_get_sprite_grid": self._validate_tileset_id,
            "rme_validate_project": self._validate_region,
        }

        validator = validators.get(tool_name)
        if validator is not None:
            return validator(args)

        # Validación genérica: no hay reglas específicas, pasar
        return ValidationDecision(valid=True, reason="OK.")

    # ------------------------------------------------------------------
    # Validadores específicos
    # ------------------------------------------------------------------

    def validate_coordinates(self, x: int, y: int, z: int) -> ValidationDecision:
        """Valida que las coordenadas estén en rangos permitidos."""
        for name, value in (("x", x), ("y", y), ("z", z)):
            if isinstance(value, bool) or not isinstance(value, int):
                return ValidationDecision(
                    valid=False,
                    reason=f"Coordinate '{name}' must be an integer.",
                    blocker="RME-MCP-INVALID-PARAMETER",
                )
            if not (0 <= value <= MAX_COORD if name != "z" else 0 <= value <= MAX_Z):
                limit = MAX_Z if name == "z" else MAX_COORD
                return ValidationDecision(
                    valid=False,
                    reason=f"Coordinate '{name}' must be between 0 and {limit}.",
                    blocker="RME-MCP-INVALID-PARAMETER",
                )
        return ValidationDecision(valid=True, reason="OK.")

    def _validate_tile_coords(self, args: dict[str, Any]) -> ValidationDecision:
        x = args.get("x")
        y = args.get("y")
        z = args.get("z")
        if x is None or y is None or z is None:
            return ValidationDecision(
                valid=False,
                reason="x, y, z are required.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        return self.validate_coordinates(int(x), int(y), int(z))

    def _validate_paint_tile(self, args: dict[str, Any]) -> ValidationDecision:
        coord_dec = self._validate_tile_coords(args)
        if not coord_dec.valid:
            return coord_dec
        tile_id = args.get("tile_id")
        if not isinstance(tile_id, int) or isinstance(tile_id, bool):
            return ValidationDecision(
                valid=False,
                reason="tile_id must be an integer.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        return ValidationDecision(valid=True, reason="OK.")

    def _validate_file_path_arg(self, args: dict[str, Any]) -> ValidationDecision:
        path = args.get("path")
        if not isinstance(path, str) or not path.strip():
            return ValidationDecision(
                valid=False,
                reason="path must be a non-empty string.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        return ValidationDecision(valid=True, reason="OK.")

    def _validate_create_file(self, args: dict[str, Any]) -> ValidationDecision:
        path_dec = self._validate_file_path_arg(args)
        if not path_dec.valid:
            return path_dec
        content = args.get("content")
        if not isinstance(content, str):
            return ValidationDecision(
                valid=False,
                reason="content must be a string.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        return ValidationDecision(valid=True, reason="OK.")

    def _validate_edit_file(self, args: dict[str, Any]) -> ValidationDecision:
        path_dec = self._validate_file_path_arg(args)
        if not path_dec.valid:
            return path_dec
        for field in ("old_string", "new_string"):
            if not isinstance(args.get(field), str):
                return ValidationDecision(
                    valid=False,
                    reason=f"{field} must be a string.",
                    blocker="RME-MCP-INVALID-PARAMETER",
                )
        return ValidationDecision(valid=True, reason="OK.")

    def _validate_rename_file(self, args: dict[str, Any]) -> ValidationDecision:
        for field in ("old_path", "new_path"):
            value = args.get(field)
            if not isinstance(value, str) or not value.strip():
                return ValidationDecision(
                    valid=False,
                    reason=f"{field} must be a non-empty string.",
                    blocker="RME-MCP-INVALID-PARAMETER",
                )
        return ValidationDecision(valid=True, reason="OK.")

    def _validate_item_id(self, args: dict[str, Any]) -> ValidationDecision:
        item_id = args.get("item_id")
        if not isinstance(item_id, int) or isinstance(item_id, bool):
            return ValidationDecision(
                valid=False,
                reason="item_id must be an integer.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        return ValidationDecision(valid=True, reason="OK.")

    def _validate_tileset_id(self, args: dict[str, Any]) -> ValidationDecision:
        tileset_id = args.get("tileset_id")
        if not isinstance(tileset_id, str) or not tileset_id.strip():
            return ValidationDecision(
                valid=False,
                reason="tileset_id must be a non-empty string.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        return ValidationDecision(valid=True, reason="OK.")

    def _validate_region(self, args: dict[str, Any]) -> ValidationDecision:
        for field in ("min_x", "min_y", "max_x", "max_y"):
            value = args.get(field)
            if not isinstance(value, int) or isinstance(value, bool):
                return ValidationDecision(
                    valid=False,
                    reason=f"{field} must be an integer.",
                    blocker="RME-MCP-INVALID-PARAMETER",
                )
        min_x = args["min_x"]
        min_y = args["min_y"]
        max_x = args["max_x"]
        max_y = args["max_y"]
        if min_x > max_x or min_y > max_y:
            return ValidationDecision(
                valid=False,
                reason="min_x must be <= max_x and min_y must be <= max_y.",
                blocker="RME-MCP-INVALID-PARAMETER",
            )
        z = args.get("z", 7)
        return self.validate_coordinates(min_x, min_y, int(z))


__all__ = ["ValidationEngine", "MAX_REQUEST_CHARS", "MAX_COORD", "MAX_Z"]
