"""Lua <-> editor API bridge (RME lua_api_* parity, scoped v1).

Namespaces (globals injected per run):
  app        map/properties, getBrush/setBrush, centerOn, version, log
  Map        name/width/height/tileCount, getTile(x,y,z), tiles()
  Tile       pos/ground/items/addItem/removeItem/setGround/creature
  Brushes    get(name)/getNames()
  Position   Position(x, y, z) constructor table
  Selection  get()/set(list of {x,y,z})
  print()    captured to the run log (sandboxed otherwise)

Reads hit the live services; writes NEVER apply inline — Tile mutators
record ops that LuaManager commits atomically (snapshot/replace/commit)
after a successful run, discarded on error. Bounds and id ranges are
validated at apply time, never invented.
"""
from __future__ import annotations

from typing import Any


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class LuaPosition:
    """Position(x, y, z) value passed to/from scripts."""

    def __init__(self, x: int = 0, y: int = 0, z: int = 7) -> None:
        self.x = _to_int(x)
        self.y = _to_int(y)
        self.z = _to_int(z)

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"Position({self.x}, {self.y}, {self.z})"


class LuaTile:
    """Live read proxy + recorded writes for one map tile."""

    def __init__(self, reader: Any, ops: list, x: int, y: int, z: int) -> None:
        self._reader = reader
        self._ops = ops
        self.x = int(x)
        self.y = int(y)
        self.z = int(z)

    def pos(self) -> dict[str, int]:
        return {"x": self.x, "y": self.y, "z": self.z}

    def _stack(self) -> Any:
        return self._reader.get_stack(self.x, self.y, self.z)

    def ground(self) -> Any:
        stack = self._stack()
        return getattr(stack, "ground_id", None) if stack is not None else None

    def items(self) -> list[int]:
        stack = self._stack()
        if stack is None:
            return []
        ids: list[int] = []
        for value in tuple(getattr(stack, "items", ()) or ()):
            if isinstance(value, dict):
                raw = value.get("id", value.get("item_id", value.get("itemid")))
            else:
                raw = getattr(value, "id", getattr(value, "item_id", value))
            try:
                ids.append(int(raw))
            except (TypeError, ValueError):
                continue
        return ids

    def creature(self) -> Any:
        stack = self._stack()
        record = getattr(stack, "creature", None) if stack is not None else None
        if not isinstance(record, dict):
            return None
        return {
            "name": str(record.get("name") or ""),
            "kind": str(record.get("kind", "monster") or "monster"),
        }

    def addItem(self, item_id: Any) -> bool:
        value = _to_int(item_id, 0)
        if not 1 <= value <= 0xFFFF:
            return False
        self._ops.append(("add_item", self.x, self.y, self.z, value))
        return True

    def removeItem(self, item_id: Any) -> bool:
        value = _to_int(item_id, 0)
        if not 1 <= value <= 0xFFFF:
            return False
        self._ops.append(("remove_item", self.x, self.y, self.z, value))
        return True

    def setGround(self, ground_id: Any) -> bool:
        value = _to_int(ground_id, 0)
        if not 1 <= value <= 0xFFFF:
            return False
        self._ops.append(("set_ground", self.x, self.y, self.z, value))
        return True


class _TileReader:
    """Live stack reads through services (no writes)."""

    def __init__(self, services: Any) -> None:
        self._services = services

    def get_stack(self, x: int, y: int, z: int) -> Any:
        try:
            return self._services.map.get_tile_stack(int(x), int(y), int(z))
        except Exception:
            return None


class LuaMap:
    """Map namespace object (RME Map usertype parity, read side)."""

    def __init__(self, services: Any, reader: _TileReader) -> None:
        self._services = services
        self._reader = reader

    def _meta(self) -> Any:
        try:
            return self._services.map.get_map_metadata()
        except Exception:
            return None

    def name(self) -> str:
        try:
            document = self._services.editor.active_document
            return str(getattr(document, "name", "") or "")
        except Exception:
            return ""

    def width(self) -> int:
        meta = self._meta()
        return int(getattr(meta, "width", 0) or 0)

    def height(self) -> int:
        meta = self._meta()
        return int(getattr(meta, "height", 0) or 0)

    def tileCount(self) -> int:
        try:
            return sum(
                len(self._services.map.get_floor_tile_coords(z)) for z in range(16)
            )
        except Exception:
            return 0

    def getTile(self, x: Any, y: Any = None, z: Any = None) -> Any:
        if isinstance(x, dict):
            x, y, z = x.get("x", 0), x.get("y", 0), x.get("z", 7)
        if hasattr(x, "x"):
            y, z = getattr(x, "y", y), getattr(x, "z", z)
            x = getattr(x, "x", x)
        return LuaTile(self._reader, [], _to_int(x), _to_int(y), _to_int(z))

    def tiles(self) -> list:
        """Every materialized tile proxy (RME `for tile in map.tiles`)."""
        out = []
        try:
            for z in range(16):
                for coord in self._services.map.get_floor_tile_coords(z):
                    out.append(LuaTile(
                        self._reader, [],
                        int(coord.x), int(coord.y), int(coord.z),
                    ))
        except Exception:
            pass
        return out


class LuaApi:
    """Builds the per-run API tables bound to live services."""

    def __init__(self, services: Any, brush_state: Any = None,
                 arm_brush=None, center_on=None) -> None:
        self._services = services
        self._brush_state = brush_state
        self._arm_brush = arm_brush
        self._center_on = center_on
        self._reader = _TileReader(services)
        self.ops: list[tuple] = []
        self.map = LuaMap(services, self._reader)

    def _tile_with_ops(self, x: int, y: int, z: int) -> LuaTile:
        return LuaTile(self._reader, self.ops, int(x), int(y), int(z))

    def build(self) -> dict[str, Any]:
        api = self

        def _get_tile(x: Any, y: Any = None, z: Any = None) -> LuaTile:
            if isinstance(x, dict):
                x, y, z = x.get("x", 0), x.get("y", 0), x.get("z", 7)
            if hasattr(x, "x"):
                y, z = getattr(x, "y", y), getattr(x, "z", z)
                x = getattr(x, "x", x)
            return api._tile_with_ops(_to_int(x), _to_int(y), _to_int(z))

        def _tiles() -> list:
            out = []
            try:
                for floor in range(16):
                    for coord in api._services.map.get_floor_tile_coords(floor):
                        out.append(api._tile_with_ops(
                            int(coord.x), int(coord.y), int(coord.z)))
            except Exception:
                pass
            return out

        app_table = {
            "map": self.map,
            "version": "RME Alpha AI Lua 1.0",
            "getTile": _get_tile,
            "tiles": _tiles,
            "getBrush": self._get_brush,
            "setBrush": self._set_brush,
            "centerOn": self._center_on_wrapper,
            "log": lambda message: None,
        }
        brushes_table = {
            "get": self._brush_get,
            "getNames": self._brush_names,
        }
        selection_table = {
            "get": self._selection_get,
            "set": self._selection_set,
        }
        return {
            "app": app_table,
            "Brushes": brushes_table,
            "Selection": selection_table,
            "Position": lambda x=0, y=0, z=7: LuaPosition(x, y, z),
        }

    # -- app ------------------------------------------------------------
    def _get_brush(self) -> dict[str, Any]:
        try:
            brush_type = str(getattr(self._brush_state, "brush_type", "") or "")
        except Exception:
            brush_type = ""
        return {"type": brush_type}

    def _set_brush(self, name: Any) -> bool:
        wanted = str(name or "").strip().casefold()
        if not wanted:
            return False
        try:
            database = self._services.editor.brush_database
            match = next(
                (definition for definition in database.all_brush_definitions()
                 if str(getattr(definition, "name", "")).strip().casefold() == wanted),
                None,
            )
            if match is None:
                return False
            entry = database.entry_from_brush(match)
        except Exception:
            return False
        try:
            if callable(self._arm_brush):
                return bool(self._arm_brush(entry))
            palette = self._services.editor.palette_manager
            palette.select_brush(entry.id, entry)
            if self._brush_state is not None:
                self._brush_state.set_palette_entry(entry)
            return True
        except Exception:
            return False

    def _center_on_wrapper(self, x: Any, y: Any = None, z: Any = None) -> bool:
        if callable(self._center_on):
            try:
                if isinstance(x, dict):
                    x, y, z = x.get("x", 0), x.get("y", 0), x.get("z", 7)
                if hasattr(x, "x"):
                    y, z = getattr(x, "y", y), getattr(x, "z", z)
                    x = getattr(x, "x", x)
                self._center_on(_to_int(x), _to_int(y), _to_int(z))
                return True
            except Exception:
                return False
        return False

    # -- Brushes ---------------------------------------------------------
    def _brush_get(self, name: Any) -> Any:
        wanted = str(name or "").strip().casefold()
        if not wanted:
            return None
        try:
            database = self._services.editor.brush_database
            for definition in database.all_brush_definitions():
                if str(getattr(definition, "name", "")).strip().casefold() == wanted:
                    return {
                        "name": getattr(definition, "name", ""),
                        "type": getattr(definition, "brush_type", ""),
                        "tileset": getattr(definition, "tileset", ""),
                    }
        except Exception:
            pass
        return None

    def _brush_names(self) -> list[str]:
        try:
            database = self._services.editor.brush_database
            return sorted({
                str(getattr(definition, "name", "") or "")
                for definition in database.all_brush_definitions()
            } - {""})
        except Exception:
            return []

    # -- Selection --------------------------------------------------------
    def _selection_get(self) -> list[dict[str, int]]:
        try:
            state = self._services.editor.selection_controller.get_selection_state()
            return [
                {"x": int(c.x), "y": int(c.y), "z": int(c.z)}
                for c in tuple(getattr(state, "selected_tiles", ()) or ())
            ]
        except Exception:
            return []

    def _selection_set(self, coords: Any) -> bool:
        try:
            from workspace_core.interfaces import TileCoord

            items = []
            if isinstance(coords, dict):
                coords = [coords]
            for entry in list(coords or []):
                if isinstance(entry, dict):
                    items.append(TileCoord(
                        _to_int(entry.get("x")), _to_int(entry.get("y")),
                        _to_int(entry.get("z", 7))))
                elif hasattr(entry, "x"):
                    items.append(TileCoord(
                        _to_int(entry.x), _to_int(entry.y), _to_int(entry.z)))
            state = self._services.editor.selection_controller.set_selection(
                tuple(items), items[0].z if items else 7)
            return state is not None
        except Exception:
            return False
