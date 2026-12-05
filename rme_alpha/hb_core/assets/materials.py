"""Definiciones de materiales de Remere's Map Editor + auto-bordes/auto-paredes.

RME resuelve que id va en cada alineacion con tres ficheros
(``data/materials``):

* ``brushs/walls.xml``: cada pincel ``type="wall"`` declara los ids de
  tramo horizontal, vertical, esquina (``corner``) y poste (``pole``), mas
  puertas/ventanas orientadas (``<door type="normal|...|window">``).
* ``borders/borders.xml``: cada ``<border id>`` mapea los 12 bordes
  (``n/e/s/w``, esquinas ``cnw/cne/csw/cse`` y diagonales
  ``dnw/dne/dsw/dse``) a ids de item.
* ``brushs/grounds.xml``: cada pincel ``type="ground"`` declara sus suelos
  y que borde usar contra cada vecino (``<border align to id>``).
* ``brushs/decorations.xml``, ``doodads.xml``, ``plants.xml``,
  ``flowers.xml``, ``trees.xml``, ``grass.xml``, ``statues.xml`` y
  ``stones.xml``: pinceles ``type="doodad"`` con variantes de decoracion
  (``<item id chance>``, ``<composite>`` multitile y ``<alternate>``).
* Pinceles ``type="carpet"`` y ``type="table"`` de ``doodads.xml``,
  ``tiny_borders.xml`` y ``trees.xml``: alfombras y mesas por alineacion.

Este modulo carga esas definiciones, las filtra contra las apariencias del
cliente 15.33 (los ids de RME son el mismo espacio numerico: en el formato
protobuf ``id == clientID``, asi que "convertir" es validar la existencia y
descartar los que el cliente ya no trae) y expone la eleccion de variante
segun los vecinos de RME (``WallBrush::doWalls`` / ``GroundBrush::doBorders``
/ ``CarpetBrush::doCarpets`` / ``TableBrush::doTables``, tablas de
``source/brush_tables.cpp``) adaptada al modelo :class:`World` via el port
fiel de ``hb.materials.deco`` (que usa las tablas de top-order de
``hb.materials.toporder``, igual que RME para la pila de addToTile y
``RAW_LIKE_SIMONE``).

Uso tipico::

    lib = MaterialLibrary.load()  # busca remeres-map-editor/data/materials
    lib.resolve(appearances)      # filtra ids ausentes en el cliente 15.33
    retile_walls(world, x, y, z, lib)  # tras colocar una pared
    lib.place_carpet("ice floe", world, x, y, z)
    lib.place_table("twines", world, x, y, z)
    lib.place_gravel(world, x, y, z)   # borde opcional (mountain gravel)
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

# RME escapa mal un nombre ("lava (rock soil & cave ground)"): el & sin
# escapar no es XML valido y el parser estricto revienta.  Se sanean los &
# sueltos antes de parsear (los validos — &amp; &lt; ... — se respetan).
_BARE_AMP = re.compile(r"&(?!amp;|lt;|gt;|quot;|apos;|#[0-9]+;|#x[0-9a-fA-F]+;)")


def _parse_xml_root(path: Path) -> ET.Element:
    """Raiz XML de ``path`` tolerando ``&`` sin escapar (ver arriba)."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return ET.fromstring(_BARE_AMP.sub("&amp;", text))


def _parse_xml_root_comments(path: Path) -> ET.Element:
    """Raiz XML conservando COMENTARIOS (los ``-- south --`` de RME)."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    builder = ET.TreeBuilder(insert_comments=True)
    return ET.fromstring(_BARE_AMP.sub("&amp;", text),
                         ET.XMLParser(target=builder))


# Orden canonico de las alternates de direccion en dibujos.xml de RME
# (los comentarios "-- south --" solo son textos; el orden siempre es S,E,N,W).
DIRECTION_ORDER = ("south", "east", "north", "west")
_DIRECTION_TAG = re.compile(r"--\s*(south|east|north|west)", re.I)

# ---------------------------------------------------------------- alineaciones
# Copia de source/brush_enums.h (BorderType: los muros reutilizan 0-16).
WALL_POLE = 0
WALL_SOUTH_END = 1
WALL_EAST_END = 2
WALL_NORTHWEST_DIAGONAL = 3
WALL_WEST_END = 4
WALL_NORTHEAST_DIAGONAL = 5
WALL_HORIZONTAL = 6
WALL_SOUTH_T = 7
WALL_NORTH_END = 8
WALL_VERTICAL = 9
WALL_SOUTHWEST_DIAGONAL = 10
WALL_EAST_T = 11
WALL_SOUTHEAST_DIAGONAL = 12
WALL_WEST_T = 13
WALL_NORTH_T = 14
WALL_INTERSECTION = 15
WALL_UNTOUCHABLE = 16

# Bits de vecinos de WallBrush::doWalls (WALLTILE_* de brush_enums.h).
WALLTILE_NORTH = 1
WALLTILE_WEST = 2
WALLTILE_EAST = 4
WALLTILE_SOUTH = 8

# WallBrush::init (source/brush_tables.cpp): mascara de 4 vecinos -> alineacion.
# La primera tabla es la completa (esquinas, Tes, extremos, interseccion); la
# segunda es el repliegue cuando el pincel no trae esa pieza (casi ningun
# pincel trae Tes/extremos: solo horizontal/vertical/corner/pole).
FULL_BORDER_TYPES: tuple[int, ...] = (
    WALL_POLE,               # 0
    WALL_SOUTH_END,          # N
    WALL_EAST_END,           # W
    WALL_NORTHWEST_DIAGONAL,  # W|N
    WALL_WEST_END,           # E
    WALL_NORTHEAST_DIAGONAL,  # E|N
    WALL_HORIZONTAL,         # E|W
    WALL_SOUTH_T,            # E|W|N
    WALL_NORTH_END,          # S
    WALL_VERTICAL,           # S|N
    WALL_SOUTHWEST_DIAGONAL,  # S|W
    WALL_EAST_T,             # S|W|N
    WALL_SOUTHEAST_DIAGONAL,  # S|E
    WALL_WEST_T,             # S|E|N
    WALL_NORTH_T,            # S|E|W
    WALL_INTERSECTION,       # S|E|W|N
)
HALF_BORDER_TYPES: tuple[int, ...] = (
    WALL_POLE,               # 0
    WALL_VERTICAL,           # N -> tramo vertical
    WALL_HORIZONTAL,         # W -> tramo horizontal
    WALL_NORTHWEST_DIAGONAL,  # W|N
    WALL_POLE,               # E (suelto: poste)
    WALL_VERTICAL,           # E|N
    WALL_HORIZONTAL,         # E|W
    WALL_NORTHWEST_DIAGONAL,  # E|W|N -> esquina
    WALL_POLE,               # S
    WALL_VERTICAL,           # S|N
    WALL_HORIZONTAL,         # S|W
    WALL_NORTHWEST_DIAGONAL,  # S|W|N
    WALL_POLE,               # S|E
    WALL_VERTICAL,           # S|E|N
    WALL_HORIZONTAL,         # S|E|W
    WALL_NORTHWEST_DIAGONAL,  # todo -> esquina
)

# Atributo type="..." de <wall> -> alineacion.
WALL_TYPE_NAMES: dict[str, int] = {
    "horizontal": WALL_HORIZONTAL,
    "vertical": WALL_VERTICAL,
    "corner": WALL_NORTHWEST_DIAGONAL,
    "pole": WALL_POLE,
    "south end": WALL_SOUTH_END,
    "east end": WALL_EAST_END,
    "north end": WALL_NORTH_END,
    "west end": WALL_WEST_END,
    "south t": WALL_SOUTH_T,
    "east t": WALL_EAST_T,
    "west t": WALL_WEST_T,
    "north t": WALL_NORTH_T,
    "northwest diagonal": WALL_NORTHWEST_DIAGONAL,
    "northeast diagonal": WALL_NORTHEAST_DIAGONAL,
    "southwest diagonal": WALL_SOUTHWEST_DIAGONAL,
    "southeast diagonal": WALL_SOUTHEAST_DIAGONAL,
    "intersection": WALL_INTERSECTION,
    "untouchable": WALL_UNTOUCHABLE,
}

# Bordes de grounds.xml / borders.xml.
BORDER_EDGES = ("n", "e", "s", "w",
                "cnw", "cne", "csw", "cse",
                "dnw", "dne", "dsw", "dse")

DEFAULT_WALL_FAMILY = "stone wall"


# ------------------------------------------------------------------ modelos
@dataclass
class WallSegment:
    """Un ``<item>`` de muro con su probabilidad RME."""

    id: int
    chance: int = 1


@dataclass
class DoorDef:
    """Un ``<door>`` de muro: tipo (normal/window/...) y si esta abierta."""

    id: int
    type: str = "normal"
    open: bool = False


@dataclass
class WallFamily:
    """Pincel ``type="wall"`` de walls.xml con sus variantes por alineacion."""

    name: str
    look_id: int = 0
    # alineacion (0-16) -> segmentos (solo chance>0 tras resolve, ver abajo).
    segments: dict[int, list[WallSegment]] = field(default_factory=dict)
    # alineacion (solo horizontal/vertical en la practica) -> puertas/ventanas.
    doors: dict[int, list[DoorDef]] = field(default_factory=dict)
    friends: list[str] = field(default_factory=list)
    redirect: str | None = None

    def pick(self, alignment: int, appearances=None) -> int | None:
        """Id determinista para ``alignment`` (el de mayor chance>0).

        RME elige al azar ponderado por ``chance``; aqui se devuelve el de
        mayor chance para que el generador sea reproducible.  Los ids con
        ``chance == 0`` solo estan por compatibilidad hacia atras y nunca se
        eligen salvo que sean la unica opcion.
        """
        options = self.segments.get(alignment, [])
        best: WallSegment | None = None
        fallback: WallSegment | None = None
        for seg in options:
            if appearances is not None and seg.id not in appearances:
                continue
            if seg.chance > 0:
                if best is None or seg.chance > best.chance:
                    best = seg
            elif fallback is None:
                fallback = seg
        if best is not None:
            return best.id
        return fallback.id if fallback is not None else None

    def pick_door(self, alignment: int, door_type: str = "normal",
                  open: bool = False, appearances=None) -> int | None:
        """Puerta/ventana orientada para ``alignment`` (horizontal/vertical).

        Solo horizontal y vertical tienen puertas en walls.xml; cualquier otra
        alineacion se pliega a su eje (una T con paso E-O lleva puerta
        horizontal, una T con paso N-S vertical).
        """
        axis = _door_axis(alignment)
        for align in (axis, WALL_HORIZONTAL, WALL_VERTICAL):
            options = self.doors.get(align, [])
            exact: int | None = None
            loose: int | None = None
            for door in options:
                if appearances is not None and door.id not in appearances:
                    continue
                if door.type != door_type:
                    continue
                if door.open == open:
                    exact = door.id
                    break
                if loose is None:
                    loose = door.id
            if exact is not None:
                return exact
            if loose is not None:
                return loose
        return None

    def has_variants(self) -> bool:
        """True si trae al menos tramo horizontal y vertical utilizables."""
        return bool(self.segments.get(WALL_HORIZONTAL)
                    and self.segments.get(WALL_VERTICAL))


def _door_axis(alignment: int) -> int:
    """Eje de puerta para una alineacion de muro (H o V)."""
    if alignment in (WALL_HORIZONTAL, WALL_SOUTH_T, WALL_NORTH_T,
                     WALL_WEST_END, WALL_EAST_END,
                     WALL_NORTHWEST_DIAGONAL, WALL_NORTHEAST_DIAGONAL,
                     WALL_SOUTHWEST_DIAGONAL, WALL_SOUTHEAST_DIAGONAL):
        # Diagonales/esquinas: por defecto horizontal (las puertas reales de
        # RME solo viven en tramos rectos; la esquina es el repliegue).
        return WALL_HORIZONTAL
    if alignment in (WALL_VERTICAL, WALL_EAST_T, WALL_WEST_T,
                     WALL_NORTH_END, WALL_SOUTH_END):
        return WALL_VERTICAL
    return WALL_HORIZONTAL


@dataclass
class BorderDef:
    """Un ``<border id>`` de borders.xml: borde -> item."""

    id: int
    edges: dict[str, int] = field(default_factory=dict)
    group: int = 0
    optional: bool = False


@dataclass
class BorderRef:
    """Un ``<border align to id>`` de un pincel de suelo."""

    outer: bool  # True = borde exterior (del vecino), False = interior (propio)
    to: str | None  # nombre del pincel vecino, None = vacio, "*" = cualquiera
    border_id: int = 0
    # Borde en linea (ground_equivalent): se resuelve a un BorderDef sintetico.
    inline: BorderDef | None = None


@dataclass
class GroundDef:
    """Pincel ``type="ground"`` de grounds.xml."""

    name: str
    look_id: int = 0
    z_order: int = 0
    ground_ids: list[int] = field(default_factory=list)
    borders: list[BorderRef] = field(default_factory=list)
    optional_id: int = 0
    friends: list[str] = field(default_factory=list)

    def find_border(self, neighbor: str | None,
                    borders: dict[int, BorderDef]) -> BorderDef | None:
        """Borde aplicable contra ``neighbor`` (nombre o None = vacio).

        Prioridad como en RME: borde interior especifico al vecino (incluido
        ``to="none"`` contra el vacio), luego generico (sin ``to``) contra
        otro suelo.  Los genericos no cubren el vacio en RME.
        """
        for ref in self.borders:
            if ref.outer:
                continue
            if _border_matches(ref, neighbor):
                target = _ref_target(ref, borders)
                if target is not None:
                    return target
        return None


def _border_matches(ref: BorderRef, neighbor: str | None) -> bool:
    if neighbor is None:
        return ref.to is None  # solo los "to=none" cubren el vacio
    if ref.to is None:
        return False
    return ref.to == "*" or ref.to == neighbor


def _ref_target(ref: BorderRef,
                borders: dict[int, BorderDef]) -> BorderDef | None:
    if ref.inline is not None:
        return ref.inline
    if ref.border_id:
        return borders.get(ref.border_id)
    return None


# ------------------------------------------------------------------- libreria
@dataclass
class DoodadBrush:
    """Pincel ``type="doodad"`` de RME: variantes de un adorno (id + chance).

    Solo se cargan pinceles con hijos ``<item>`` directos; los
    ``<composite>`` multitile se omiten porque colocarlos sueltos daria
    piezas a medias.
    """

    name: str
    look_id: int = 0
    items: list[WallSegment] = field(default_factory=list)


# Ficheros de pinceles con decoracion aprovechable (se excluyen a proposito
# constructions/natural_products/animals/doodads/fields/holes: nidos de
# monstruo, quest items, bichos y agujeros no son decoracion de casas).
DOODAD_FILES = ("decorations.xml", "plants.xml", "flowers.xml", "trees.xml",
                "grass.xml", "statues.xml", "stones.xml")

# Pinceles de `doodads.xml` (el "nido" excluido) que SI son decoracion
# de casas/exteriores: fuentes de plaza y mobiliario de playa.  Los
# server_lookid existen como apariencias del cliente 15.33 (verificados).
CONSTRUCTION_DOODADS: set[str] = {
    "normal fountain - on",
    "marble fountain - on",
    "ancient fountain - on",
    "golden fountain",
    "blue beach chair",
    "yellow beach chair",
    "parasol",
}


def _load_doodads(paths: list[Path],
                  only: set[str] | None = None,
                  nested: bool = False) -> dict[str, DoodadBrush]:
    """Pinceles ``type="doodad"`` con items directos, por nombre.

    ``only`` restringe la carga a esos nombres (curaduria de `doodads.xml`).
    Con ``nested`` (solo curaduria) se aplanan las variantes anidadas
    ``<alternate><item/>`` en orden: el primero es la orientacion por
    defecto (RME sortea por ``chance``; aqui manda el orden del XML,
    reproducible).  Sin ``nested`` —catalogo general— los pinceles
    multitile/de alternates NO sirven sueltos (estamparian piezas
    incompletas) y se quedan fuera, como siempre hizo el editor.
    """
    brushes: dict[str, DoodadBrush] = {}
    for path in paths:
        if not path.exists():
            continue
        root = _parse_xml_root(path)
        for node in root.iter("brush"):
            if (node.get("type") or "").lower() != "doodad":
                continue
            name = (node.get("name") or "").strip()
            if not name or name in brushes:
                continue
            if only is not None and name not in only:
                continue
            if nested:
                sub_iter = list(node.iter("item"))
            else:
                sub_iter = [sub for sub in node
                            if (sub.tag or "").lower() == "item"]
            items: list[WallSegment] = []
            for sub in sub_iter:
                try:
                    item_id = int(sub.get("id", "0"))
                    chance = int(sub.get("chance", "1") or 0)
                except ValueError:
                    continue
                if item_id:
                    items.append(WallSegment(item_id, chance))
            if not items:
                continue
            try:
                look = int(node.get("server_lookid", None)
                           or node.get("lookid", None) or 0)
            except ValueError:
                look = 0
            brushes[name] = DoodadBrush(name=name, look_id=look, items=items)
    return brushes


def _load_composite_doodads(path: Path | None,
                            only: set[str] | None = None
                            ) -> dict[str, list[dict[tuple[int, int], int]]]:
    """Pinceles de piezas multiples (``<alternate><composite><tile x,y>``).

    Fuente de plaza: cada variante es un mapa ``(dx, dy) -> item_id``
    relativo al ancla del pincel (la fuente son 2x2: 1922-1925 u 1926-
    1929 encendida/apagada).  ``only`` curaduria igual que `_load_doodads`.
    """
    composites: dict[str, list[dict[tuple[int, int], int]]] = {}
    if path is None or not path.exists():
        return composites
    root = _parse_xml_root(path)
    for node in root.iter("brush"):
        if (node.get("type") or "").lower() != "doodad":
            continue
        name = (node.get("name") or "").strip()
        if not name or name in composites:
            continue
        if only is not None and name not in only:
            continue
        variants: list[dict[tuple[int, int], int]] = []
        for alternate in node:
            if (alternate.tag or "").lower() != "alternate":
                continue
            for composite in alternate:
                if (composite.tag or "").lower() != "composite":
                    continue
                tiles: dict[tuple[int, int], int] = {}
                for tile in composite.iter("tile"):
                    x, y = int(tile.get("x", "0")), int(tile.get("y", "0"))
                    for sub in tile.iter("item"):
                        try:
                            item_id = int(sub.get("id", "0"))
                        except ValueError:
                            continue
                        if item_id:
                            tiles[(x, y)] = item_id
                if tiles:
                    variants.append(tiles)
        if variants:
            composites[name] = variants
    return composites


def _load_directional_doodads(path: Path | None) -> dict[str, dict[str, int]]:
    """Pinceles de una pieza orientada (antorchas de muro, hornos, relojes).

    De ``doodads.xml`` de RME: pinceles con alternates de UN item cada una
    que siguen el orden S,E,N,W (comentario ``-- south --`` si existe).
    Devuelve ``nombre -> {'south': id, 'east': id, 'north': id, 'west': id}``
    sin las variantes composite ni las ramas de mas de un item.
    """
    dirs_all: dict[str, dict[str, int]] = {}
    if path is None or not path.exists():
        return dirs_all
    root = _parse_xml_root_comments(path)
    for node in root.iter("brush"):
        if (node.get("type") or "").lower() != "doodad":
            continue
        name = (node.get("name") or "").strip()
        if not name or name in dirs_all:
            continue
        dirs: dict[str, int] = {}
        for alternate in node:
            if (alternate.tag or "").lower() != "alternate":
                continue
            items = [sub for sub in alternate
                     if (sub.tag or "").lower() == "item"]
            if len(items) != 1:
                continue  # composite o pieza multiple: no es orientable
            try:
                item_id = int(items[0].get("id", "0"))
            except ValueError:
                continue
            if not item_id:
                continue
            heading = ""
            for sub in alternate:
                if sub.tag.__class__ is not ET.Comment:
                    continue
                match = _DIRECTION_TAG.search(sub.text.strip()
                                              if sub.text else "")
                if match:
                    heading = match.group(1).lower()
                    break
            if not heading:
                # Orden canonico RME: south, east, north, west.
                index = len(dirs)
                heading = DIRECTION_ORDER[index] if index < 4 else ""
            if heading and heading not in dirs:
                dirs[heading] = item_id
        if dirs:
            dirs_all[name] = dirs
    return dirs_all


# ------------------------------------------------------------- deco/port fiel
def _filter_deco(carpet_brushes: dict, table_brushes: dict,
                 doodad_brushes: dict, raw_brushes: dict,
                 contains) -> tuple[dict, dict, dict, dict, dict[str, int]]:
    """Filtra los brush(es) de ``hb.materials.deco`` por ids del cliente.

    Los ids ausentes en el cliente 15.33 se sacan de cada bloque de
    alfombra/mesa y de los ``<alternate>`` de los adornos (como
    ``resolve()`` con walls/grounds); los brushes que se quedan sin piezas
    desaparecen.  Devuelve ``(carpets, tables, doodads, raws, stats)``.
    """
    from hb.materials.deco import (CARPET_CENTER, CarpetBrush, CompositeBlock,
                                   DoodadAlternative, DoodadBrush, RawBrush,
                                   TableBrush)
    stats = {"carpet_dropped": 0, "table_dropped": 0,
             "doodad_dropped": 0, "raw_dropped": 0}
    carpets: dict[str, CarpetBrush] = {}
    tables: dict[str, TableBrush] = {}
    doodads: dict[str, DoodadBrush] = {}
    raws: dict[str, RawBrush] = {}
    for name, brush in carpet_brushes.items():
        entries = {align: [(i, c) for i, c in pieces if contains(i)]
                   for align, pieces in brush.items.items()}
        dropped = (len([i for pieces in brush.items.values() for i, _c in pieces])
                   - len([i for pieces in entries.values() for i, _c in pieces]))
        entries = {a: p for a, p in entries.items() if p}
        if not entries or not entries.get(CARPET_CENTER):
            stats["carpet_dropped"] += dropped
            continue
        stats["carpet_dropped"] += dropped
        carpet = CarpetBrush(name=brush.name, look_id=brush.look_id,
                             items=entries,
                             total_chance={a: sum(c for _i, c in p)
                                           for a, p in entries.items()})
        carpets[name] = carpet
    for name, brush in table_brushes.items():
        entries = {align: [(i, c) for i, c in pieces if contains(i)]
                   for align, pieces in brush.items.items()}
        dropped = (len([i for pieces in brush.items.values() for i, _c in pieces])
                   - len([i for pieces in entries.values() for i, _c in pieces]))
        entries = {a: p for a, p in entries.items() if p}
        if not entries:
            stats["table_dropped"] += dropped
            continue
        stats["table_dropped"] += dropped
        table = TableBrush(name=brush.name, look_id=brush.look_id,
                           items=entries,
                           total_chance={a: sum(c for _i, c in p)
                                         for a, p in entries.items()})
        tables[name] = table
    for name, brush in doodad_brushes.items():
        alternatives: list[DoodadAlternative] = []
        dropped = 0
        for alt in brush.alternatives:
            singles = [(i, c) for i, c in alt.singles if contains(i)]
            singles_chance = sum(c for _i, c in singles)
            dropped += (len(alt.singles) - len(singles))
            composites: list[CompositeBlock] = []
            for block in alt.composites:
                base = [i for entries in block.tiles.values() for i in entries]
                kept_tiles = {pos: [i for i in ids if contains(i)]
                              for pos, ids in block.tiles.items()}
                kept_tiles = {pos: ids for pos, ids in kept_tiles.items() if ids}
                dropped += len(base) - len([i for ids in kept_tiles.values()
                                            for i in ids])
                if kept_tiles:
                    composites.append(CompositeBlock(block.chance, kept_tiles))
            if not singles and not composites:
                continue
            alternatives.append(DoodadAlternative(
                singles=singles, single_chance=singles_chance,
                composites=composites,
                composite_chance=sum(b.chance for b in composites)))
        if alternatives:
            stats["doodad_dropped"] += dropped
            doodads[name] = DoodadBrush(
                name=brush.name, look_id=brush.look_id,
                on_blocking=brush.on_blocking, on_duplicate=brush.on_duplicate,
                redo_borders=brush.redo_borders, one_size=brush.one_size,
                draggable=brush.draggable, thickness=brush.thickness,
                thickness_ceiling=brush.thickness_ceiling,
                clear_statflags=brush.clear_statflags,
                alternatives=alternatives)
        else:
            stats["doodad_dropped"] += dropped
    for name, brush in raw_brushes.items():
        if contains(brush.item_id):
            raws[name] = brush
        else:
            stats["raw_dropped"] += 1
    return carpets, tables, doodads, raws, stats


class MaterialLibrary:
    """Walls + grounds + borders + doodads de RME ya cargados y convertidos."""

    def __init__(self) -> None:
        self.walls: dict[str, WallFamily] = {}
        self.grounds: dict[str, GroundDef] = {}
        self.borders: dict[int, BorderDef] = {}
        self.doodads: dict[str, DoodadBrush] = {}
        # Pinceles de piezas multiples (fuente de plaza 2x2): nombre ->
        # variantes, cada variante = mapa ((dx, dy) relativo al ancla -> id).
        self.composites: dict[str, list[dict[tuple[int, int], int]]] = {}
        # Pinceles de una pieza orientada (antorchas, hornos, relojes):
        # nombre -> {'south': id_south, 'east': ..., 'north': ..., 'west': ...}.
        self.wall_deco: dict[str, dict[str, int]] = {}
        self.deco = None                     # hb.materials.deco.BrushDB o None
        self.terrain = None                  # hb.materials.grounds.GroundDB o None
        self.wall_id_to_family: dict[int, tuple[str, int]] = {}
        self.door_id_to_family: dict[int, tuple[str, int, str, bool]] = {}
        self.ground_id_to_brush: dict[int, str] = {}
        self.border_item_ids: set[int] = set()
        self.source_dir: Path | None = None

    # --------------------------------------------------------------- carga
    @classmethod
    def load(cls, materials_dir: str | Path | None = None,
             appearances=None) -> "MaterialLibrary":
        """Carga los XML de ``materials_dir`` (o los localiza) y los convierte.

        Si ``appearances`` se da, los ids ausentes en el cliente 15.33 se
        descartan (es la "conversion" de formato: RME es cliente 11 y los ids
        son el mismo espacio numerico en protobuf, asi que basta validar).
        Nunca lanza: sin ficheros devuelve una libreria vacia (no-op).
        """
        lib = cls()
        directory = Path(materials_dir) if materials_dir else find_materials_dir()
        if directory is None:
            return lib
        lib.source_dir = directory
        try:
            lib.borders = _load_borders(directory / "borders" / "borders.xml")
            lib.walls = _load_walls(directory / "brushs" / "walls.xml")
            # Las cercas y barandillas son pinceles type="wall" en doodads.xml
            # ('fence', 'small wooden fence', 'stone railing'...): se cargan
            # igual para que las cercas tengan auto-borde H/V/esquina/poste.
            for extra in _load_walls(directory / "brushs" / "doodads.xml").values():
                lib.walls.setdefault(extra.name, extra)
            lib.grounds = _load_grounds(directory / "brushs" / "grounds.xml",
                                        lib.borders)
            lib.doodads = _load_doodads(
                [directory / "brushs" / name for name in DOODAD_FILES])
            # Fuentes y playa: pinceles elegidos del `doodads.xml` excluido
            # (ver CONSTRUCTION_DOODADS): mismos criterios, anidados ON.
            for brush in _load_doodads([directory / "brushs" / "doodads.xml"],
                                       only=CONSTRUCTION_DOODADS,
                                       nested=True).values():
                lib.doodads.setdefault(brush.name, brush)
            # Piezas multiples (fuente 2x2): variantes por tile relativo.
            lib.composites = _load_composite_doodads(
                directory / "brushs" / "doodads.xml", only=CONSTRUCTION_DOODADS)
            # Decoracion de pared orientada (antorchas, hornos, relojes...).
            lib.wall_deco = _load_directional_doodads(
                directory / "brushs" / "doodads.xml")
        except (OSError, ET.ParseError):
            return cls()
        try:
            # Pinceles fieles de alfombra/mesa/adorno/RAW (hb/materials/deco)
            from hb.materials.deco import BrushDB
            lib.deco = BrushDB.load(directory / "brushs")
        except (OSError, ET.ParseError):
            lib.deco = None
        try:
            # Port fiel de doBorders (bordes, specific y <optional> gravel)
            from hb.materials.grounds import GroundDB
            lib.terrain = GroundDB.load(
                grounds_xml=directory / "brushs" / "grounds.xml",
                borders_xml=directory / "borders" / "borders.xml")
        except (OSError, ET.ParseError):
            lib.terrain = None
        lib._index()
        if appearances is not None:
            lib.resolve(appearances)
        return lib

    def _index(self) -> None:
        self.wall_id_to_family.clear()
        self.door_id_to_family.clear()
        self.ground_id_to_brush.clear()
        self.border_item_ids.clear()
        for name, family in self.walls.items():
            for alignment, segs in family.segments.items():
                for seg in segs:
                    self.wall_id_to_family.setdefault(seg.id, (name, alignment))
            for alignment, doors in family.doors.items():
                for door in doors:
                    self.door_id_to_family.setdefault(
                        door.id, (name, alignment, door.type, door.open))
        for name, ground in self.grounds.items():
            for gid in ground.ground_ids:
                self.ground_id_to_brush.setdefault(gid, name)
        for border in self.borders.values():
            self.border_item_ids.update(border.edges.values())

    def resolve(self, appearances) -> dict[str, int]:
        """Descarta ids que no existen en el cliente 15.33. Devuelve stats."""
        stats = {"wall_dropped": 0, "door_dropped": 0,
                 "ground_dropped": 0, "border_dropped": 0}
        contains = (appearances.__contains__
                    if appearances is not None else (lambda _i: True))
        for family in self.walls.values():
            for alignment, segs in list(family.segments.items()):
                kept = [s for s in segs if contains(s.id)]
                stats["wall_dropped"] += len(segs) - len(kept)
                family.segments[alignment] = kept
            for alignment, doors in list(family.doors.items()):
                kept = [d for d in doors if contains(d.id)]
                stats["door_dropped"] += len(doors) - len(kept)
                family.doors[alignment] = kept
        for ground in self.grounds.values():
            before = len(ground.ground_ids)
            ground.ground_ids = [g for g in ground.ground_ids if contains(g)]
            stats["ground_dropped"] += before - len(ground.ground_ids)
        for border in self.borders.values():
            for edge, item in list(border.edges.items()):
                if not contains(item):
                    stats["border_dropped"] += 1
                    del border.edges[edge]
        for name, dirs in list(self.wall_deco.items()):
            kept = {d: i for d, i in dirs.items() if contains(i)}
            stats.setdefault("wall_deco_dropped", 0)
            stats["wall_deco_dropped"] += len(dirs) - len(kept)
            if kept:
                self.wall_deco[name] = kept
            else:
                del self.wall_deco[name]
        if self.deco is not None:
            from hb.materials.deco import (BrushDB, CarpetBrush, DoodadBrush,
                                           RawBrush, TableBrush)
            brushes = self.deco.brushes
            carpets, tables, doodads, raws, dstats = _filter_deco(
                {n: b for n, b in brushes.items() if isinstance(b, CarpetBrush)},
                {n: b for n, b in brushes.items() if isinstance(b, TableBrush)},
                {n: b for n, b in brushes.items() if isinstance(b, DoodadBrush)},
                {n: b for n, b in brushes.items() if isinstance(b, RawBrush)},
                contains)
            rebuilt = {**carpets, **tables, **doodads, **raws}
            self.deco = BrushDB(rebuilt) if rebuilt else None
            if self.deco is not None and appearances is not None:
                # Tablas de top-order (items.cpp:501-508) para la pila de
                # Tile::addItem y el modo RAW_LIKE_SIMONE.
                from hb.materials.toporder import TopOrderDB
                self.deco.orders = TopOrderDB.from_appearances(appearances)
            stats.update(dstats)
        self._index()
        return stats

    # ------------------------------------------------------------ consultas
    def __bool__(self) -> bool:
        return bool(self.walls or self.grounds)

    def default_wall_family(self) -> WallFamily | None:
        """Familia de muros por defecto (``stone wall`` o la primera util)."""
        preferred = self.walls.get(DEFAULT_WALL_FAMILY)
        if preferred is not None and preferred.has_variants():
            return preferred
        for family in self.walls.values():
            if family.has_variants():
                return family
        return next(iter(self.walls.values()), None)

    def family_for_wall_id(self, appearance_id: int) -> WallFamily | None:
        hit = self.wall_id_to_family.get(appearance_id)
        if hit is None:
            return None
        return self.walls.get(hit[0])

    def is_friend_wall(self, family: WallFamily, other_id: int) -> bool:
        """True si ``other_id`` es un muro amigo (misma familia o amiga)."""
        hit = self.wall_id_to_family.get(other_id)
        if hit is None:
            hit_door = self.door_id_to_family.get(other_id)
            if hit_door is None:
                return False
            other_family = hit_door[0]
        else:
            other_family = hit[0]
        if other_family == family.name:
            return True
        other = self.walls.get(other_family)
        return bool(other is not None
                    and (other_family in family.friends
                         or family.name in other.friends))

    def ground_brush_for(self, ground_id: int) -> GroundDef | None:
        name = self.ground_id_to_brush.get(ground_id)
        return self.grounds.get(name) if name else None

    def is_known_wall(self, appearance_id: int) -> bool:
        return (appearance_id in self.wall_id_to_family
                or appearance_id in self.door_id_to_family)

    def pick_doodad(self, name: str, appearances=None) -> int | None:
        """Id utilizable de un pincel de decoracion (el primero en cliente).

        Determinista como :meth:`WallFamily.pick` (RME sortea por ``chance``;
        aqui manda el orden del XML para que el generador sea reproducible).
        Los ids ausentes del cliente 15.33 se saltan; sin pincel o sin ids
        validos devuelve ``None``.
        """
        brush = self.doodads.get(name)
        if brush is None:
            return None
        for variant in brush.items:
            if appearances is not None and variant.id not in appearances:
                continue
            return variant.id
        return None

    # --------------------------------------------------- pinceles fieles (deco)
    # Alfombras, mesas, adornos y RAW con el port fiel de hb/materials/deco
    # (CarpetBrush/TableBrush/DoodadBrush/RawBrush + realign por vecinos).
    # Todos los metodos son no-op si no se cargo el pincel pedido o no hay
    # carpeta de materials disponible.

    def deco_brush_names(self, kind=None) -> list[str]:
        """Nombres de pinceles fieles cargados (carpet/table/doodad/RAW)."""
        if self.deco is None:
            return []
        return self.deco.names(kind)

    def place_carpet(self, name: str, world, x: int, y: int, z: int,
                     rng=None) -> bool:
        """Alfombra con el flujo exacto de RME (draw + realign 3x3)."""
        if self.deco is None:
            return False
        return self.deco.draw_carpet(name, world, x, y, z, rng)

    def place_table(self, name: str, world, x: int, y: int, z: int,
                    rng=None) -> bool:
        """Mesa/contador con el quirk de RME (draw + realign 3x3)."""
        if self.deco is None:
            return False
        return self.deco.draw_table(name, world, x, y, z, rng)

    def place_doodad(self, name: str, world, x: int, y: int, z: int,
                     variation: int = 0, rng=None) -> int:
        """Adorno (singles de la variante).  Devuelve el id colocado o 0."""
        if self.deco is None:
            return 0
        return self.deco.draw_doodad(name, world, x, y, z, variation, rng)

    def place_composite(self, name: str, world, x: int, y: int, z: int,
                        variation: int = 0, rng=None) -> int:
        """Piezas multitile del ``<composite>`` sorteadas (GUI de arrastre)."""
        if self.deco is None:
            return 0
        return self.deco.draw_composite(name, world, x, y, z, variation, rng)

    def place_raw(self, item_id: int, world, x: int, y: int, z: int,
                  b: bool = False) -> bool:
        """RAW suelto (``RAWBrush::draw``)."""
        if self.deco is None:
            return False
        return self.deco.draw_raw(item_id, world, x, y, z, b)

    def remove_carpet(self, world, x: int, y: int, z: int) -> int:
        """``CarpetBrush::undraw``: TODAS las alfombras del tile."""
        if self.deco is None:
            return 0
        gone = self.deco.undraw_carpet(world, x, y, z)
        if gone:
            self.deco.realign_around(world, x, y, z)
        return gone

    def remove_table(self, name: str, world, x: int, y: int, z: int) -> int:
        """``TableBrush::undraw``: solo items de esta mesa."""
        if self.deco is None:
            return 0
        gone = self.deco.undraw_table(world, x, y, z,
                                      self.deco.table_brush(name))
        if gone:
            self.deco.realign_around(world, x, y, z)
        return gone

    def remove_doodad(self, name: str, world, x: int, y: int, z: int,
                      erase_like: bool = False) -> int:
        """``DoodadBrush::undraw`` (``erase_like`` = config de RME)."""
        if self.deco is None:
            return 0
        return self.deco.undraw_doodad(name, world, x, y, z, erase_like)

    def remove_raw(self, item_id: int, world, x: int, y: int, z: int) -> int:
        """``RAWBrush::undraw`` (items + ground con ese id)."""
        if self.deco is None:
            return 0
        return self.deco.undraw_raw(item_id, world, x, y, z)

    def retile_decos(self, world, x: int, y: int, z: int, rng=None) -> int:
        """``tableize`` + ``carpetize`` del tile y sus 8 vecinos."""
        if self.deco is None:
            return 0
        return self.deco.realign_around(world, x, y, z, rng)

    def deco_owner(self, item_id: int):
        """Brush fiel dueño de un id (carpet/table/doodad/raw) o ``None``."""
        if self.deco is None:
            return None
        return (self.deco.carpet_items.get(item_id)
                or self.deco.table_items.get(item_id)
                or self.deco.doodad_items.get(item_id)
                or self.deco.raw_items.get(item_id))

    # ------------------------------------------------- borde opcional (gravel)
    def can_gravel(self, world, x: int, y: int, z: int) -> bool:
        """``OptionalBorderBrush::canDraw``: si podria ir gravel en el tile."""
        if self.terrain is None:
            return False
        return self.terrain.can_place_gravel(world, x, y, z)

    def place_gravel(self, world, x: int, y: int, z: int) -> bool:
        """Herramienta Gravel de RME: marca OP_BORDER y borderize el tile.

        Las piezas (``<optional>`` del vecino) las coloca el recoloreado
        de ``GroundBrush::doBorders`` si tile y vecino llevan el estado.
        """
        if self.terrain is None:
            return False
        return self.terrain.place_gravel(world, x, y, z)

    def remove_gravel(self, world, x: int, y: int, z: int) -> bool:
        """``OptionalBorderBrush::undraw`` + borderize de ese tile."""
        if self.terrain is None:
            return False
        return self.terrain.remove_gravel(world, x, y, z)

    def tile_has_optional_border(self, world, x: int, y: int, z: int) -> bool:
        """``Tile::hasOptionalBorder``: estado OP_BORDER o pieza opcional."""
        tile = world.get(x, y, z)
        if tile is None:
            return False
        if tile.op_border:
            return True
        return bool(self.terrain is not None
                    and any(i in self.terrain.optional_items
                            for i in tile.items))


def find_materials_dir() -> Path | None:
    """Localiza ``remeres-map-editor/data/materials``.

    Orden: variable ``RME_MATERIALS_DIR``, junto al paquete ``hb``
    (checkout con el submódulo), y directorio de trabajo actual.
    """
    env = os.environ.get("RME_MATERIALS_DIR")
    if env:
        candidate = Path(env)
        if (candidate / "brushs" / "walls.xml").exists():
            return candidate
    here = Path(__file__).resolve()
    for base in (here.parents[2], here.parents[1], Path.cwd()):
        candidate = base / "remeres-map-editor" / "data" / "materials"
        if (candidate / "brushs" / "walls.xml").exists():
            return candidate
        if (base / "data" / "materials" / "brushs" / "walls.xml").exists():
            return base / "data" / "materials"
    return None


def _load_borders(path: Path) -> dict[int, BorderDef]:
    borders: dict[int, BorderDef] = {}
    if not path.exists():
        return borders
    root = _parse_xml_root(path)
    for node in root.iter("border"):
        try:
            border_id = int(node.get("id", "0"))
        except ValueError:
            continue
        if not border_id or border_id in borders:
            continue
        border = BorderDef(id=border_id,
                           group=int(node.get("group", "0") or 0),
                           optional=node.get("type") == "optional")
        for item in node.iter("borderitem"):
            edge = (item.get("edge") or "").strip().lower()
            try:
                item_id = int(item.get("item", "0"))
            except ValueError:
                continue
            if edge in BORDER_EDGES and item_id:
                border.edges[edge] = item_id
        borders[border_id] = border
    return borders


def _load_walls(path: Path) -> dict[str, WallFamily]:
    families: dict[str, WallFamily] = {}
    if not path.exists():
        return families
    root = _parse_xml_root(path)
    for node in root.iter("brush"):
        if (node.get("type") or "").lower() != "wall":
            continue
        name = (node.get("name") or "").strip()
        if not name or name in families:
            continue
        try:
            look = int(node.get("server_lookid", None)
                       or node.get("lookid", None) or 0)
        except ValueError:
            look = 0
        family = WallFamily(name=name, look_id=look)
        for child in node:
            tag = (child.tag or "").lower()
            if tag == "wall":
                alignment = WALL_TYPE_NAMES.get(
                    (child.get("type") or "").strip().lower())
                if alignment is None:
                    continue
                for sub in child:
                    subtag = (sub.tag or "").lower()
                    if subtag == "item":
                        try:
                            item_id = int(sub.get("id", "0"))
                            chance = int(sub.get("chance", "1") or 0)
                        except ValueError:
                            continue
                        if item_id:
                            family.segments.setdefault(
                                alignment, []).append(
                                    WallSegment(item_id, chance))
                    elif subtag == "door":
                        try:
                            door_id = int(sub.get("id", "0"))
                        except ValueError:
                            continue
                        if not door_id:
                            continue
                        dtype = (sub.get("type") or "normal").strip().lower()
                        open_attr = sub.get("open")
                        if open_attr is None:
                            is_open = dtype in ("window", "any window",
                                               "hatch window", "hatch_window")
                        else:
                            is_open = open_attr.strip().lower() in (
                                "true", "1", "yes")
                        family.doors.setdefault(
                            alignment, []).append(
                                DoorDef(door_id, dtype, is_open))
            elif tag == "friend":
                friend = (child.get("name") or "").strip()
                if friend and friend != "all":
                    family.friends.append(friend)
                    if child.get("redirect", "").strip().lower() in (
                            "true", "1", "yes"):
                        if family.redirect is None:
                            family.redirect = friend
        families[name] = family
    return families


def _load_grounds(path: Path,
                  borders: dict[int, BorderDef]) -> dict[str, GroundDef]:
    grounds: dict[str, GroundDef] = {}
    if not path.exists():
        return grounds
    root = _parse_xml_root(path)
    for node in root.iter("brush"):
        if (node.get("type") or "").lower() != "ground":
            continue
        name = (node.get("name") or "").strip()
        if not name or name in grounds:
            continue
        try:
            look = int(node.get("lookid", None)
                       or node.get("server_lookid", None) or 0)
        except ValueError:
            look = 0
        try:
            z_order = int(node.get("z-order", "0") or 0)
        except ValueError:
            z_order = 0
        ground = GroundDef(name=name, look_id=look, z_order=z_order)
        for child in node:
            tag = (child.tag or "").lower()
            if tag == "item":
                try:
                    item_id = int(child.get("id", "0"))
                except ValueError:
                    continue
                if item_id:
                    ground.ground_ids.append(item_id)
            elif tag == "friend":
                friend = (child.get("name") or "").strip()
                if friend and friend != "all":
                    ground.friends.append(friend)
            elif tag in ("border", "optional"):
                is_optional = tag == "optional"
                align = (child.get("align") or "outer").strip().lower()
                outer = align != "inner" and not is_optional
                to_raw = (child.get("to") or "").strip().lower()
                to = ("*" if to_raw in ("", "all")
                      else None if to_raw == "none" else child.get("to"))
                inline: BorderDef | None = None
                border_id = 0
                if child.get("ground_equivalent") is not None:
                    inline = BorderDef(id=0)
                    for item in child.iter("borderitem"):
                        edge = (item.get("edge") or "").strip().lower()
                        try:
                            item_id = int(item.get("item", "0"))
                        except ValueError:
                            continue
                        if edge in BORDER_EDGES and item_id:
                            inline.edges[edge] = item_id
                else:
                    try:
                        border_id = int(child.get("id", "0") or 0)
                    except ValueError:
                        border_id = 0
                    if border_id and border_id not in borders:
                        continue
                if is_optional:
                    if border_id:
                        ground.optional_id = border_id
                    continue
                if inline is None and not border_id:
                    continue
                ground.borders.append(BorderRef(outer=outer, to=to,
                                               border_id=border_id,
                                               inline=inline))
        grounds[name] = ground
    return grounds


# ------------------------------------------------------- eleccion por vecinos
def alignment_for_mask(mask: int) -> tuple[int, int]:
    """``(alineacion_completa, repliegue)`` para una mascara N=1,W=2,E=4,S=8."""
    mask &= 0xF
    return FULL_BORDER_TYPES[mask], HALF_BORDER_TYPES[mask]


def wall_mask_from_cells(cells: set[tuple[int, int]], x: int, y: int) -> int:
    """Mascara de vecinos-muro mirando un conjunto de celdas {(x,y)}."""
    mask = 0
    if (x, y - 1) in cells:
        mask |= WALLTILE_NORTH
    if (x - 1, y) in cells:
        mask |= WALLTILE_WEST
    if (x + 1, y) in cells:
        mask |= WALLTILE_EAST
    if (x, y + 1) in cells:
        mask |= WALLTILE_SOUTH
    return mask


def _iter_family_chain(family: WallFamily,
                       library: MaterialLibrary | None):
    seen: set[str] = set()
    current: WallFamily | None = family
    while current is not None and current.name not in seen:
        seen.add(current.name)
        yield current
        redirect = current.redirect
        current = (library.walls.get(redirect)
                   if library is not None and redirect else None)


def pick_in_library(family: WallFamily, mask: int,
                    library: MaterialLibrary | None,
                    appearances=None) -> int | None:
    full, half = alignment_for_mask(mask)
    for current in _iter_family_chain(family, library):
        got = current.pick(full, appearances)
        if got is not None:
            return got
        if half != full:
            got = current.pick(half, appearances)
            if got is not None:
                return got
    return None


# ------------------------------------------------------------- sobre el World
def _tile_wall_ids(tile) -> list[int]:
    return list(getattr(tile, "items", []) or [])


def wall_mask_in_world(world, x: int, y: int, z: int,
                       family: WallFamily,
                       library: MaterialLibrary) -> int:
    """Mascara N/W/E/S contando muros de la misma familia o amigas."""
    mask = 0
    for dx, dy, bit in ((0, -1, WALLTILE_NORTH), (-1, 0, WALLTILE_WEST),
                        (1, 0, WALLTILE_EAST), (0, 1, WALLTILE_SOUTH)):
        tile = world.get(x + dx, y + dy, z)
        if tile is None:
            continue
        for item_id in _tile_wall_ids(tile):
            if (item_id in library.wall_id_to_family
                    or item_id in library.door_id_to_family):
                if (family.name
                        == (library.wall_id_to_family.get(item_id)
                            or library.door_id_to_family.get(item_id))[0]
                        or library.is_friend_wall(family, item_id)):
                    mask |= bit
                    break
    return mask


def retile_tile_walls(world, x: int, y: int, z: int,
                      library: MaterialLibrary,
                      appearances=None) -> bool:
    """Recalcula los muros de un tile segun sus vecinos. Devuelve si cambio."""
    tile = world.get(x, y, z)
    if tile is None or not getattr(tile, "items", None):
        return False
    changed = False
    for index, item_id in enumerate(list(tile.items)):
        in_wall = library.wall_id_to_family.get(item_id)
        in_door = library.door_id_to_family.get(item_id)
        if in_wall is None and in_door is None:
            continue
        family = library.walls.get((in_wall or in_door)[0])
        if family is None:
            continue
        mask = wall_mask_in_world(world, x, y, z, family, library)
        if in_door is not None:
            _, _, door_type, is_open = in_door
            new_id = None
            for current in _iter_family_chain(family, library):
                new_id = current.pick_door(
                    alignment_for_mask(mask)[0], door_type, is_open,
                    appearances)
                if new_id is not None:
                    break
            if new_id is not None and new_id != item_id:
                tile.items[index] = new_id
                changed = True
        else:
            new_id = pick_in_library(family, mask, library, appearances)
            if new_id is not None and new_id != item_id:
                tile.items[index] = new_id
                changed = True
    return changed


def retile_walls(world, x: int, y: int, z: int,
                 library: MaterialLibrary, appearances=None) -> int:
    """Recalcula un tile y sus 4 vecinos (tras poner/quitar una pared)."""
    total = 0
    for px, py in ((x, y), (x, y - 1), (x - 1, y), (x + 1, y), (x, y + 1)):
        if retile_tile_walls(world, px, py, z, library, appearances):
            total += 1
    return total


def autotile_all_walls(world, z: int, library: MaterialLibrary,
                       appearances=None) -> int:
    """Recalcula todos los muros conocidos de la planta ``z``."""
    total = 0
    for (x, y, zz), tile in list(world.tiles.items()):
        if zz != z or not getattr(tile, "items", None):
            continue
        if any(library.is_known_wall(i) for i in tile.items):
            if retile_tile_walls(world, x, y, z, library, appearances):
                total += 1
    return total


# ------------------------------------------------------------- bordes de suelo
def _ground_brush_at(world, x: int, y: int, z: int,
                     library: MaterialLibrary):
    tile = world.get(x, y, z)
    if tile is None or tile.ground is None:
        return None, None
    brush = library.ground_brush_for(tile.ground)
    return brush, tile


def retile_tile_grounds(world, x: int, y: int, z: int,
                        library: MaterialLibrary,
                        appearances=None) -> bool:
    """Recalcula los items de borde del tile segun sus 8 vecinos.

    Solo toca ids conocidos como borde (``border_item_ids``): el mobiliario
    nunca se borra.  Los bordes se anteponen (van debajo de muros/muebles).
    """
    brush, tile = _ground_brush_at(world, x, y, z, library)
    if brush is None or tile is None:
        return False
    # Vecinos: nombre del pincel o None (vacio/sin suelo).
    neighbors: dict[tuple[int, int], str | None] = {}
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            other, _ = _ground_brush_at(world, x + dx, y + dy, z, library)
            if other is None:
                # Sin suelo: ¿vacio o suelo desconocido?  Solo el vacio borda.
                t = world.get(x + dx, y + dy, z)
                neighbors[(dx, dy)] = None if (
                    t is None or t.ground is None) else False  # type: ignore
            else:
                neighbors[(dx, dy)] = other.name

    def same(name) -> bool:
        return (name == brush.name or name is False
                or (isinstance(name, str) and name in brush.friends))

    # ¿Hace falta algun borde?  Sin vecinos distintos, limpiar y listo.
    if all(same(n) for n in neighbors.values()):
        before = len(tile.items)
        tile.items = [i for i in tile.items
                      if i not in library.border_item_ids]
        return len(tile.items) != before

    needed: list[int] = []

    def border_for(key: tuple[int, int]) -> BorderDef | None:
        name = neighbors.get(key)
        if name is False or (isinstance(name, str) and same(name)):
            return None
        neighbor_name = name if isinstance(name, str) else None
        got = brush.find_border(neighbor_name, library.borders)
        if got is not None:
            return got
        # Repliegue: borde exterior del vecino contra nosotros.  Los bordes
        # "optional" (p. ej. madera 41, solo para montañas con flag opcional
        # en ambos tiles) no se aplican aqui: serian bordes fantasma.
        if neighbor_name:
            other = library.grounds.get(neighbor_name)
            if other is not None:
                for ref in other.borders:
                    if not ref.outer:
                        continue
                    if ref.to in ("*", brush.name):
                        target = _ref_target(ref, library.borders)
                        if target is not None:
                            return target
        return None

    def place(edge: str, key: tuple[int, int]) -> None:
        border = border_for(key)
        if border is None:
            return
        item = border.edges.get(edge)
        if item is None:
            return
        if appearances is not None and item not in appearances:
            return
        needed.append(item)

    n = neighbors[(0, -1)]
    s = neighbors[(0, 1)]
    w = neighbors[(-1, 0)]
    e = neighbors[(1, 0)]
    nw = neighbors[(-1, -1)]
    ne = neighbors[(1, -1)]
    sw = neighbors[(-1, 1)]
    se = neighbors[(1, 1)]

    if not same(n):
        place("n", (0, -1))
    if not same(s):
        place("s", (0, 1))
    if not same(w):
        place("w", (-1, 0))
    if not same(e):
        place("e", (1, 0))
    # Esquinas exteriores: diagonal distinta con laterales iguales.
    if same(n) and same(w) and not same(nw):
        place("cnw", (-1, -1))
    if same(n) and same(e) and not same(ne):
        place("cne", (1, -1))
    if same(s) and same(w) and not same(sw):
        place("csw", (-1, 1))
    if same(s) and same(e) and not same(se):
        place("cse", (1, 1))
    # Esquinas interiores: laterales distintos con diagonal igual.
    if not same(n) and not same(w) and same(nw):
        place("dnw", (-1, -1))
    if not same(n) and not same(e) and same(ne):
        place("dne", (1, -1))
    if not same(s) and not same(w) and same(sw):
        place("dsw", (-1, 1))
    if not same(s) and not same(e) and same(se):
        place("dse", (1, 1))

    # Si el borde no trae la pieza pedida (p. ej. solo n/s/e/w), RME usa las
    # dos horizontales; aqui simplemente se omite: mejor sin borde que un id
    # inexistente.
    kept = [i for i in tile.items if i not in library.border_item_ids]
    new_items = [i for i in needed if i not in kept]
    if not new_items and len(kept) == len(tile.items):
        # Nada que añadir ni quitar... salvo reordenar: ya esta bien.
        return False
    tile.items = needed + kept
    return True


def retile_grounds(world, x: int, y: int, z: int,
                   library: MaterialLibrary, appearances=None) -> int:
    """Recalcula bordes del tile y sus 8 vecinos (tras pintar suelo)."""
    total = 0
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if retile_tile_grounds(world, x + dx, y + dy, z,
                                   library, appearances):
                total += 1
    return total


def autotile_all_grounds(world, z: int, library: MaterialLibrary,
                         appearances=None) -> int:
    total = 0
    for (x, y, zz), tile in list(world.tiles.items()):
        if zz != z or tile.ground is None:
            continue
        if library.ground_brush_for(tile.ground) is None:
            continue
        if retile_tile_grounds(world, x, y, z, library, appearances):
            total += 1
    return total
