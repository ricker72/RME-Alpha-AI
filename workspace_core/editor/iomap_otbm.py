"""Native OTBM parity — constants from source/iomap_otbm.h with one wire fix.

Upstream: https://github.com/opentibiabr/remeres-map-editor/blob/main/source/iomap_otbm.h
Enums OTBM_ItemAttribute y OTBM_NodeTypes_t + OTBM_root_header.
No inventa IDs: cualquier cambio debe citar ese header o bytes reales.

DIVERGENCIA DOCUMENTADA (root): el header declara OTBM_ROOTV1 = 1, pero
todos los archivos reales observados llevan tipo raiz 0 en el byte 5:
- OTBM de editores externos (writers con begin(0)) y world.otbm reales
- world.otbm real de crystalserver (18.997.668 tiles,housetiles 109.744)
Los lectores del repo (scripts/otbm_walk.py:12 OTBM_ROOTV1 = 0,
Decoder src/otbm_verify.cpp que no exige tipo de raiz) y Canary aceptan 0.
El enum refleja el wire real (0); el valor 1 del header se conserva citado
aqui y ningun writer debe emitirlo.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
import struct


class OtbmItemAttribute(IntEnum):
    DESCRIPTION = 1
    EXT_FILE = 2
    TILE_FLAGS = 3
    ACTION_ID = 4
    UNIQUE_ID = 5
    TEXT = 6
    DESC = 7
    TELE_DEST = 8
    ITEM = 9
    DEPOT_ID = 10
    EXT_SPAWN_MONSTER_FILE = 11
    RUNE_CHARGES = 12
    EXT_HOUSE_FILE = 13
    HOUSEDOORID = 14
    COUNT = 15
    DURATION = 16
    DECAYING_STATE = 17
    WRITTENDATE = 18
    WRITTENBY = 19
    SLEEPERGUID = 20
    SLEEPSTART = 21
    CHARGES = 22
    EXT_SPAWN_NPC_FILE = 23
    EXT_ZONE_FILE = 24
    ATTRIBUTE_MAP = 128


class OtbmNodeType(IntEnum):
    # Wire real 0 (ver docstring); el header upstream declara 1.
    ROOTV1 = 0
    MAP_DATA = 2
    ITEM_DEF = 3
    TILE_AREA = 4
    TILE = 5
    ITEM = 6
    TILE_SQUARE = 7
    TILE_REF = 8
    SPAWNS = 9
    SPAWN_AREA = 10
    MONSTER = 11
    TOWNS = 12
    TOWN = 13
    HOUSETILE = 14
    WAYPOINTS = 15
    WAYPOINT = 16
    SPAWN_NPC_AREA = 17
    SPAWNS_NPC = 18
    TILE_ZONE = 19


@dataclass(frozen=True)
class OtbmRootHeader:
    version: int
    width: int
    height: int
    major_version_items: int
    minor_version_items: int

    _STRUCT = struct.Struct("<IHHII")

    def encode(self) -> bytes:
        return self._STRUCT.pack(
            int(self.version), int(self.width), int(self.height),
            int(self.major_version_items), int(self.minor_version_items),
        )

    @classmethod
    def decode(cls, data: bytes) -> "OtbmRootHeader":
        if len(data) < cls._STRUCT.size:
            raise ValueError(f"OTBM header necesita {cls._STRUCT.size} bytes")
        version, width, height, major, minor = cls._STRUCT.unpack(data[:cls._STRUCT.size])
        return cls(version, width, height, major, minor)

    def validate(self) -> tuple[bool, str]:
        if self.version <= 0:
            return (False, "version invalida")
        if not (1 <= self.width <= 2048 and 1 <= self.height <= 2048):
            return (False, "dimensiones fuera de rango OTBM (1..2048)")
        return (True, "ok")


PARITY_STATUS = "native-constants+header-codec-etapa-7+node-framing-etapa-11+root0-wire"
UPSTREAM_SOURCE = "source/iomap_otbm.h (IOMapOTBM)"
NODE_UPSTREAM = "source/filehandle.h (NodeType)"

# Verbatim de source/filehandle.h: enum NodeType.
NODE_START = 0xFE
NODE_END = 0xFF
ESCAPE_CHAR = 0xFD
_RESERVED = frozenset((NODE_START, NODE_END, ESCAPE_CHAR))


def escape_node_data(payload: bytes) -> bytes:
    """Escapa bytes reservados (filehandle.h: writeByte)."""
    output = bytearray()
    for byte in bytes(payload):
        if byte in _RESERVED:
            output.append(ESCAPE_CHAR)
        output.append(byte)
    return bytes(output)


def unescape_node_data(payload: bytes) -> bytes:
    """Invierte el escape; error honesto si hay ESCAPE colgado."""
    data = bytes(payload)
    output = bytearray()
    index = 0
    while index < len(data):
        byte = data[index]
        if byte == ESCAPE_CHAR:
            index += 1
            if index >= len(data):
                raise ValueError("escape colgado al final del nodo")
            output.append(data[index])
        else:
            output.append(byte)
        index += 1
    return bytes(output)


def encode_node(node_type: OtbmNodeType | int, payload: bytes = b"") -> bytes:
    """Enmarca un nodo: START + tipo + payload escapado + END."""
    node_value = int(node_type)
    if not 0 <= node_value <= 255:
        raise ValueError("tipo de nodo fuera de rango u8")
    return bytes((NODE_START, node_value)) + escape_node_data(payload) + bytes((NODE_END,))


def decode_node(data: bytes) -> tuple[OtbmNodeType | int, bytes]:
    """Decodifica un nodo enmarcado; valida START/END y des-escapa."""
    raw = bytes(data)
    if len(raw) < 3:
        raise ValueError("nodo truncado")
    if raw[0] != NODE_START:
        raise ValueError("falta NODE_START (0xFE)")
    if raw[-1] != NODE_END:
        raise ValueError("falta NODE_END (0xFF)")
    node_value = raw[1]
    try:
        node_type: OtbmNodeType | int = OtbmNodeType(node_value)
    except ValueError:
        node_type = node_value
    return (node_type, unescape_node_data(raw[2:-1]))
