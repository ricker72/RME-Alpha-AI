"""Lua subcore engine (RME lua_engine parity, via lupa).

One isolated LuaRuntime per execution: no state leaks between scripts,
no cross-run globals. The sandbox strips file/OS/package/debug access
(RME setupSandbox parity); scripts only touch the editor through the
injected `app`/`Map`/… API tables. print() is captured to the run log.
Map mutations never apply inline: API proxies record ops that the
manager commits atomically after a successful run (discarded on error).
"""
from __future__ import annotations

from typing import Any


_SANDBOX_STRIP = (
    "os = nil; io = nil; package = nil; debug = nil; "
    "dofile = nil; loadfile = nil; require = nil; "
    "collectgarbage = nil; newproxy = nil; "
)


class LuaRunResult:
    """Outcome of one script execution."""

    def __init__(self) -> None:
        self.ok = False
        self.output: list[str] = []
        self.errors: list[str] = []
        self.ops: list[tuple] = []

    def log(self, message: str) -> None:
        self.output.append(str(message))

    def fail(self, message: str) -> None:
        self.errors.append(str(message))


class LuaEngine:
    """Sandboxed Lua executor (RME LuaEngine parity)."""

    def __init__(self) -> None:
        try:
            from lupa import LuaRuntime
        except ImportError as exc:
            raise RuntimeError(
                "Lua support needs the 'lupa' package (pip install lupa)"
            ) from exc
        self._factory = LuaRuntime

    def new_state(self, result: LuaRunResult) -> Any:
        """Fresh sandboxed state with captured print()."""
        lua = self._factory()
        lua.execute(_SANDBOX_STRIP)
        g = lua.globals()
        g.print = lambda *args: result.log(
            " ".join("" if arg is None else str(arg) for arg in args)
        )
        return lua

    def execute_string(self, code: str, api: dict[str, Any] | None = None,
                       chunk_name: str = "chunk") -> LuaRunResult:
        """Run Lua source with the given API tables injected as globals."""
        result = LuaRunResult()
        try:
            lua = self.new_state(result)
        except RuntimeError as exc:
            result.fail(str(exc))
            return result
        try:
            globals_table = lua.globals()
            for key, value in (api or {}).items():
                globals_table[key] = value
            lua.execute(str(code or ""))
            result.ok = True
        except Exception as exc:
            result.fail(str(exc))
        return result

    def execute_file(self, path: str, api: dict[str, Any] | None = None) -> LuaRunResult:
        """Run a .lua file (read with utf-8/replace, never raises)."""
        result = LuaRunResult()
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                code = handle.read()
        except OSError as exc:
            result.fail(f"Cannot read script: {exc}")
            return result
        return self.execute_string(code, api=api, chunk_name=str(path))
