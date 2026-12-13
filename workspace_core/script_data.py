"""Lua/protobuf support — parity con source/lua/, lua_parser.h, source/protobuf/.

Etapa 6: no reimplementa parser binario; expone el parse minimo ya
verificado en rendering/creature_look.py:48,196 y
editor/creature_catalog_loader.py:102 (*.lua Canary) + nota protobuf.
"""
from __future__ import annotations

from pathlib import Path

LUA_UPSTREAM = "source/lua/, source/lua_parser.h"
PROTOBUF_UPSTREAM = "source/protobuf/"
LOCAL_PARSERS = (
    "workspace_core/rendering/creature_look.py",
    "workspace_core/editor/creature_catalog_loader.py",
)


def is_lua_type_file(path: str | Path) -> bool:
    return Path(path).suffix.casefold() == ".lua"


def describe() -> dict[str, str | tuple[str, ...]]:
    return {
        "lua_upstream": LUA_UPSTREAM,
        "protobuf_upstream": PROTOBUF_UPSTREAM,
        "local_parsers": LOCAL_PARSERS,
        "status": "minimal-lua-parser-documented",
    }
