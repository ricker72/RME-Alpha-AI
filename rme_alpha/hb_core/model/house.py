"""Proyecto de casa: nombre, metadatos y mundo editable, con serializacion JSON."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .house_meta import HouseRecord, TownRecord
from .world import World

FORMAT_VERSION = 1


@dataclass
class HouseProject:
    """Una casa en construccion (agrupacion de tiles + metadatos)."""

    name: str = "Nueva Casa"
    town: str = ""
    notes: str = ""
    world: World = field(default_factory=World)
    record: HouseRecord | None = None    # metadatos de servidor (houses.xml), opcional
    records: list[HouseRecord] = field(default_factory=list)   # barrio: varias casas
    town_record: TownRecord | None = None                      # templo del barrio

    # ------------------------------------------------------------ serializacion
    def to_dict(self) -> dict:
        data = {
            "format": "house-builder",
            "version": FORMAT_VERSION,
            "name": self.name,
            "town": self.town,
            "notes": self.notes,
            "world": self.world.to_dict(),
            "record": self.record.to_dict() if self.record else None,
        }
        if self.records:
            data["records"] = [r.to_dict() for r in self.records]
        if self.town_record is not None:
            data["town_record"] = {"town_id": self.town_record.town_id,
                                   "name": self.town_record.name,
                                   "temple": list(self.town_record.temple)}
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "HouseProject":
        world = World.from_dict(data.get("world", {}))
        return cls(
            name=data.get("name", "Nueva Casa"),
            town=data.get("town", ""),
            notes=data.get("notes", ""),
            world=world,
            record=HouseRecord.from_dict(data["record"]) if data.get("record") else None,
            records=[HouseRecord.from_dict(r) for r in data.get("records", [])],
            town_record=(TownRecord(town_id=int(data["town_record"].get("town_id", 1)),
                                    name=data["town_record"].get("name", "Ciudad"),
                                    temple=tuple(data["town_record"].get("temple", (0, 0, 7))))
                         if data.get("town_record") else None),
        )

    def save(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: str | Path) -> "HouseProject":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(data)

    # ------------------------------------------------------------- utilidades
    def stats(self) -> dict:
        floors = self.world.floors()
        bounds = self.world.bounds()
        return {
            "tiles": len(self.world),
            "items": self.world.item_count(),
            "floors": floors,
            "bounds": bounds,
        }
