"""Lua subcore manager (RME LuaScriptManager parity, scoped v1).

Owns script discovery (*.lua under the scripts folder), enable flags
(persisted next to the folder), sandboxed execution via LuaEngine and
atomic application of recorded map ops (snapshot/replace/commit — the
certified transaction path; discarded on script error).

Scripts directory: <workspace>/lua_scripts by default, RME_LUA_SCRIPTS
override. Auto-created on first use. No autorun in v1 (explicit Run
only, like the Studio console) — documented, not silently added.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from workspace_core.lua.api import LuaApi
from workspace_core.lua.engine import LuaEngine, LuaRunResult

DEFAULT_SCRIPTS_DIRNAME = "lua_scripts"
STATE_FILENAME = "scripts_state.json"
EXAMPLE_FILENAME = "hello_map.lua"

EXAMPLE_SCRIPT = """-- Hello Map (example): writes one item + centers the view.
-- Reads are live, writes apply atomically only if the script succeeds.
local tile = app.getTile(100, 100, 7)
app.log("ground here: " .. tostring(tile:ground()))
tile:addItem(1987)
app.centerOn(100, 100, 7)
app.log("done")
"""


@dataclass
class LuaScriptRecord:
    path: str
    name: str
    enabled: bool = True
    last_error: str = ""


@dataclass
class LuaApplyReport:
    ok: bool
    message: str
    tiles: tuple = ()
    ops_applied: int = 0
    ops_skipped: int = 0


class LuaManager:
    """Session owner for Lua scripts (RME getLuaManager parity)."""

    def __init__(self, services: Any, brush_state: Any = None) -> None:
        self.services = services
        self.brush_state = brush_state
        self._engine = LuaEngine()
        self._center_on = None
        self._scripts: dict[str, LuaScriptRecord] = {}

    # -- scripts folder -------------------------------------------------
    @staticmethod
    def scripts_dir() -> Path:
        override = os.environ.get("RME_LUA_SCRIPTS", "").strip()
        if override:
            return Path(override).expanduser()
        import sys as _sys

        if getattr(_sys, "frozen", False):
            # Next to the installed exe (writable user folder), never
            # inside the read-only bundle.
            return Path(_sys.executable).resolve().parent / DEFAULT_SCRIPTS_DIRNAME
        return Path(__file__).resolve().parents[1] / DEFAULT_SCRIPTS_DIRNAME

    def ensure_folder(self) -> Path:
        folder = self.scripts_dir()
        folder.mkdir(parents=True, exist_ok=True)
        example = folder / EXAMPLE_FILENAME
        if not example.is_file():
            try:
                example.write_text(EXAMPLE_SCRIPT, encoding="utf-8")
            except OSError:
                pass
        return folder

    def bind_view(self, center_on=None) -> None:
        self._center_on = center_on

    # -- discovery -------------------------------------------------------
    def discover_scripts(self) -> list[LuaScriptRecord]:
        """Rescan *.lua files (RME discoverScripts parity)."""
        folder = self.ensure_folder()
        enabled = self._load_state()
        found: dict[str, LuaScriptRecord] = {}
        try:
            paths = sorted(folder.glob("*.lua"))
        except OSError:
            paths = []
        for path in paths:
            key = str(path)
            record = self._scripts.get(key)
            found[key] = LuaScriptRecord(
                path=key, name=path.name,
                enabled=enabled.get(key, record.enabled if record else True),
            )
        self._scripts = found
        self._save_state()
        return list(found.values())

    def set_script_enabled(self, path: str, enabled: bool) -> None:
        record = self._scripts.get(str(path))
        if record is not None:
            record.enabled = bool(enabled)
            self._save_state()

    def _state_path(self) -> Path:
        return self.scripts_dir() / STATE_FILENAME

    def _load_state(self) -> dict[str, bool]:
        try:
            payload = json.loads(self._state_path().read_text(encoding="utf-8"))
            return {str(k): bool(v) for k, v in (payload or {}).items()}
        except (OSError, ValueError):
            return {}

    def _save_state(self) -> None:
        try:
            self._state_path().write_text(
                json.dumps({k: r.enabled for k, r in self._scripts.items()}),
                encoding="utf-8",
            )
        except OSError:
            pass

    # -- execution --------------------------------------------------------
    def run_source(self, code: str) -> tuple[LuaRunResult, LuaApplyReport | None]:
        """Execute ad-hoc source (Studio console) + apply ops atomically."""
        api = LuaApi(self.services, self.brush_state, center_on=self._center_on)
        result = self._engine.execute_string(code, api=api.build())
        if not result.ok:
            return result, None
        result.ops = list(api.ops)
        report = self.apply_ops(api.ops)
        return result, report

    def run_file(self, path: str) -> tuple[LuaRunResult, LuaApplyReport | None]:
        """Execute a script file (must be enabled)."""
        record = self._scripts.get(str(path))
        if record is not None and not record.enabled:
            result = LuaRunResult()
            result.fail("Script disabled")
            return result, None
        api = LuaApi(self.services, self.brush_state, center_on=self._center_on)
        result = self._engine.execute_file(str(path), api=api.build())
        if record is not None:
            record.last_error = result.errors[0] if result.errors else ""
        if not result.ok:
            return result, None
        result.ops = list(api.ops)
        return result, self.apply_ops(api.ops)

    def apply_ops(self, ops: list[tuple]) -> LuaApplyReport:
        """Commit recorded tile ops as ONE atomic transaction (RME parity:
        script changes land through the editor action path, undoable)."""
        from dataclasses import replace

        from workspace_core.interfaces import TileCoord

        if not ops:
            return LuaApplyReport(True, "No map changes recorded", (), 0, 0)
        try:
            bounds = self.services.map.get_map_bounds()
            x1, y1, x2, y2 = (int(v) for v in bounds)
        except Exception:
            return LuaApplyReport(False, "Cannot read map bounds", (), 0, len(ops))
        by_tile: dict[tuple[int, int, int], list[tuple]] = {}
        skipped = 0
        for op in ops:
            try:
                kind, x, y, z, item_id = op[0], int(op[1]), int(op[2]), int(op[3]), int(op[4])
            except (TypeError, ValueError, IndexError):
                skipped += 1
                continue
            if kind not in {"add_item", "remove_item", "set_ground"}:
                skipped += 1
                continue
            if not (x1 <= x < x2 and y1 <= y < y2 and 0 <= z < 16):
                skipped += 1
                continue
            if not 1 <= item_id <= 0xFFFF:
                skipped += 1
                continue
            by_tile.setdefault((x, y, z), []).append((kind, item_id))
        if not by_tile:
            return LuaApplyReport(False, "All recorded ops were out of bounds", (), 0, skipped)
        coords = tuple(TileCoord(x, y, z) for (x, y, z) in by_tile)
        checkpoint = self.services.map.capture_edit_snapshot(coords)
        if not checkpoint.ok:
            return LuaApplyReport(False, checkpoint.message, (), 0, skipped)
        applied = 0
        try:
            for (x, y, z), tile_ops in by_tile.items():
                stack = self.services.map.get_tile_stack(x, y, z)
                items = list(getattr(stack, "items", ()) or ())
                ground = getattr(stack, "ground_id", None)
                for kind, item_id in tile_ops:
                    if kind == "add_item":
                        items.append({"id": int(item_id)})
                    elif kind == "remove_item":
                        for index, value in enumerate(items):
                            current = value.get("id", value.get("item_id", value.get("itemid"))) if isinstance(value, dict) else getattr(value, "id", None)
                            try:
                                hit = int(current or 0) == int(item_id)
                            except (TypeError, ValueError):
                                hit = False
                            if hit:
                                items.pop(index)
                                break
                    elif kind == "set_ground":
                        ground = int(item_id)
                updated = replace(stack, items=tuple(items), ground_id=ground)
                result = self.services.map.replace_tile_stack(updated)
                if not result.ok:
                    raise RuntimeError(result.message)
                applied += len(tile_ops)
        except Exception as exc:
            rollback = self.services.map.restore_edit_snapshot(checkpoint.payload)
            suffix = "" if rollback.ok else f"; rollback failed: {rollback.message}"
            return LuaApplyReport(False, f"{exc}{suffix}", (), 0, skipped)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, "Lua script")
        if not commit.ok:
            return LuaApplyReport(False, commit.message, (), 0, skipped)
        return LuaApplyReport(True, f"Applied {applied} change(s) on {len(coords)} tile(s)", coords, applied, skipped)
