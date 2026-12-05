"""Metadatos de una casa de servidor (lo que va en ``houses.xml``)."""

from __future__ import annotations

from dataclasses import dataclass, field

Pos = tuple[int, int, int]


@dataclass
class HouseRecord:
    """Una casa tal como la ve el servidor (Canary/TFS).

    ``tiles`` es la **huella interior** (los tiles que pasan a ser HOUSETILE y
    cuentan para ``size``); las paredes que la rodean no forman parte de ella.
    ``doors`` son los tiles de puerta: cada uno recibe un ``housedoorid``
    consecutivo, que es lo que usa el servidor para la lista de invitados.
    """

    house_id: int = 1
    name: str = "Casa"
    town_id: int = 1
    entry: Pos = (0, 0, 7)
    rent: int = 0
    beds: int = 0
    guildhall: bool = False
    tiles: list[Pos] = field(default_factory=list)
    doors: list[Pos] = field(default_factory=list)

    @property
    def size(self) -> int:
        return len(set(self.tiles))

    def to_dict(self) -> dict:
        return {"house_id": self.house_id, "name": self.name, "town_id": self.town_id,
                "entry": list(self.entry), "rent": self.rent, "beds": self.beds,
                "guildhall": self.guildhall,
                "tiles": [list(t) for t in self.tiles],
                "doors": [list(d) for d in self.doors]}

    @classmethod
    def from_dict(cls, d: dict) -> "HouseRecord":
        return cls(house_id=int(d.get("house_id", 1)), name=d.get("name", "Casa"),
                   town_id=int(d.get("town_id", 1)), entry=tuple(d.get("entry", (0, 0, 7))),
                   rent=int(d.get("rent", 0)), beds=int(d.get("beds", 0)),
                   guildhall=bool(d.get("guildhall", False)),
                   tiles=[tuple(t) for t in d.get("tiles", [])],
                   doors=[tuple(t) for t in d.get("doors", [])])


@dataclass
class TownRecord:
    town_id: int = 1
    name: str = "Ciudad"
    temple: Pos = (0, 0, 7)
