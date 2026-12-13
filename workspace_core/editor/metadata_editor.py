from __future__ import annotations

import copy
from dataclasses import dataclass, field, replace
from typing import Any, Iterable

from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack


@dataclass(frozen=True)
class ComplexItem:
    item_id: int
    action_id: int = 0
    unique_id: int = 0
    text: str = ""
    description: str = ""
    count: int | None = None
    charges: int | None = None
    depot_id: int = 0
    house_door_id: int = 0
    teleport_destination: dict[str, int] | None = None
    children: tuple["ComplexItem", ...] = field(default_factory=tuple)
    extra_attributes: dict[str, Any] = field(default_factory=dict, compare=False)

    def __post_init__(self) -> None:
        self._bounded("item_id", self.item_id, 1, 0xFFFF)
        self._optional_bounded("action_id", self.action_id, 100, 0xFFFF)
        self._optional_bounded("unique_id", self.unique_id, 1000, 0xFFFF)
        self._bounded("depot_id", self.depot_id, 0, 0xFFFF)
        self._bounded("house_door_id", self.house_door_id, 0, 0xFF)
        if self.count is not None:
            self._bounded("count", self.count, 0, 0xFF)
        if self.charges is not None:
            self._bounded("charges", self.charges, 0, 0xFFFF)
        if self.teleport_destination is not None:
            destination = self.teleport_destination
            self._bounded("teleport x", destination.get("x", -1), 0, 0xFFFF)
            self._bounded("teleport y", destination.get("y", -1), 0, 0xFFFF)
            self._bounded("teleport z", destination.get("z", -1), 0, 0xFF)

    def to_mapping(self) -> dict[str, Any]:
        result: dict[str, Any] = copy.deepcopy(self.extra_attributes)
        result["id"] = self.item_id
        for key, value in (
            ("action_id", self.action_id), ("unique_id", self.unique_id),
            ("text", self.text), ("description", self.description),
            ("count", self.count), ("charges", self.charges),
            ("depot_id", self.depot_id), ("house_door_id", self.house_door_id),
            ("teleport_destination", self.teleport_destination),
        ):
            if value not in (None, "", 0):
                result[key] = copy.deepcopy(value)
        if self.children:
            result["children"] = [child.to_mapping() for child in self.children]
        return result

    @classmethod
    def from_value(cls, value: Any) -> "ComplexItem":
        if isinstance(value, cls):
            return value
        if isinstance(value, int):
            return cls(value)
        if isinstance(value, dict):
            item_id = value.get("id", value.get("item_id", value.get("itemid")))
            known = {
                "id", "item_id", "itemid", "action_id", "unique_id", "text",
                "description", "count", "charges", "depot_id", "house_door_id",
                "teleport_destination", "children",
            }
            return cls(
                item_id=int(item_id),
                action_id=int(value.get("action_id", 0) or 0),
                unique_id=int(value.get("unique_id", 0) or 0),
                text=str(value.get("text", "") or ""),
                description=str(value.get("description", "") or ""),
                count=cls._optional_int(value.get("count")),
                charges=cls._optional_int(value.get("charges")),
                depot_id=int(value.get("depot_id", 0) or 0),
                house_door_id=int(value.get("house_door_id", 0) or 0),
                teleport_destination=copy.deepcopy(value.get("teleport_destination")),
                children=tuple(cls.from_value(child) for child in value.get("children", ()) or ()),
                extra_attributes={
                    str(key): copy.deepcopy(entry)
                    for key, entry in value.items()
                    if key not in known
                },
            )
        item_id = getattr(value, "item_id", getattr(value, "id", getattr(value, "itemid", None)))
        attributes = getattr(value, "attributes", {})
        attributes = attributes() if callable(attributes) else attributes
        attributes = dict(attributes or {})
        children = getattr(value, "children", ()) or ()
        return cls.from_value({"id": item_id, **attributes, "children": children})

    @staticmethod
    def _optional_int(value: Any) -> int | None:
        return None if value in (None, "") else int(value)

    @staticmethod
    def _bounded(name: str, value: int, minimum: int, maximum: int) -> None:
        if not minimum <= int(value) <= maximum:
            raise ValueError(f"{name} must be between {minimum} and {maximum}")

    @staticmethod
    def _optional_bounded(name: str, value: int, minimum: int, maximum: int) -> None:
        if int(value) != 0 and not minimum <= int(value) <= maximum:
            raise ValueError(f"{name} must be 0 or between {minimum} and {maximum}")


class MetadataEditorService:
    RECORD_KINDS = {"houses", "spawns", "npcs", "towns", "zones"}

    def __init__(self, services: Any) -> None:
        self.services = services

    def update_tile(
        self,
        coords: Iterable[TileCoord],
        *,
        flags: int | None = None,
        house_id: int | None = None,
        zone: str | None = None,
        protection_zone: bool | None = None,
        walkable: bool | None = None,
    ) -> CoreOperationResult:
        targets = tuple(coords)
        if not targets:
            return CoreOperationResult(False, "Metadata edit requires selected tiles")
        checkpoint = self.services.map.capture_edit_snapshot(targets)
        if not checkpoint.ok:
            return checkpoint
        try:
            for coord in targets:
                stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
                updated_flags = stack.flags if flags is None else int(flags)
                if protection_zone is not None:
                    updated_flags = (
                        updated_flags | 0x0001
                        if protection_zone
                        else updated_flags & ~0x0001
                    )
                updated = replace(
                    stack,
                    flags=updated_flags,
                    house_id=stack.house_id if house_id is None else (int(house_id) or None),
                    zone=stack.zone if zone is None else (str(zone).strip() or None),
                    protection_zone=stack.protection_zone if protection_zone is None else bool(protection_zone),
                    walkable=stack.walkable if walkable is None else bool(walkable),
                )
                result = self.services.map.replace_tile_stack(updated)
                if not result.ok:
                    return self._rollback(checkpoint.payload, result)
        except (TypeError, ValueError) as exc:
            return self._rollback(checkpoint.payload, CoreOperationResult(False, str(exc)))
        committed = self.services.map.commit_edit_transaction(checkpoint.payload, "Tile properties")
        if not committed.ok:
            return self._rollback(checkpoint.payload, committed)
        return CoreOperationResult(True, f"Updated metadata on {len(targets)} tile(s)", targets)

    def set_complex_items(self, coord: TileCoord, items: Iterable[ComplexItem | dict[str, Any] | int]) -> CoreOperationResult:
        try:
            encoded = tuple(ComplexItem.from_value(item).to_mapping() for item in items)
        except (TypeError, ValueError) as exc:
            return CoreOperationResult(False, f"Invalid complex item: {exc}")
        checkpoint = self.services.map.capture_edit_snapshot((coord,))
        if not checkpoint.ok:
            return checkpoint
        stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
        result = self.services.map.replace_tile_stack(replace(stack, items=encoded))
        if not result.ok:
            return self._rollback(checkpoint.payload, result)
        committed = self.services.map.commit_edit_transaction(checkpoint.payload, "Complex item properties")
        if not committed.ok:
            return self._rollback(checkpoint.payload, committed)
        return CoreOperationResult(True, "Complex item stack updated", (coord,))

    def update_tile_and_items(
        self,
        coord: TileCoord,
        *,
        flags: int,
        house_id: int | None,
        zone: str | None,
        protection_zone: bool,
        walkable: bool,
        items: Iterable[ComplexItem | dict[str, Any] | int],
    ) -> CoreOperationResult:
        """Apply the complete RME Properties dialog as one copy-on-write action."""
        try:
            encoded = tuple(ComplexItem.from_value(item).to_mapping() for item in items)
            flags = int(flags)
            if not 0 <= flags <= 0xFFFFFFFF:
                raise ValueError("Flags must be between 0 and 0xFFFFFFFF")
        except (TypeError, ValueError) as exc:
            return CoreOperationResult(False, f"Invalid tile properties: {exc}")
        checkpoint = self.services.map.capture_edit_snapshot((coord,))
        if not checkpoint.ok:
            return checkpoint
        try:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            updated_flags = flags | 0x0001 if protection_zone else flags & ~0x0001
            updated = replace(
                stack,
                items=encoded,
                flags=updated_flags,
                house_id=int(house_id or 0) or None,
                zone=str(zone or "").strip() or None,
                protection_zone=bool(protection_zone),
                walkable=bool(walkable),
            )
            replaced = self.services.map.replace_tile_stack(updated)
            if not replaced.ok:
                return self._rollback(checkpoint.payload, replaced)
            committed = self.services.map.commit_edit_transaction(
                checkpoint.payload, "Tile and item properties"
            )
            if not committed.ok:
                return self._rollback(checkpoint.payload, committed)
        except Exception as exc:  # noqa: BLE001 - no partial property edit may escape
            return self._rollback(checkpoint.payload, CoreOperationResult(False, str(exc)))
        return CoreOperationResult(True, "Tile properties updated", (coord,))

    def list_records(self, kind: str) -> list[dict[str, Any]]:
        return sorted(
            (copy.deepcopy(value) for value in self._store(kind).values()),
            key=lambda value: (int(value.get("id", 0)), str(value.get("name", ""))),
        )

    def upsert_record(self, kind: str, payload: dict[str, Any]) -> CoreOperationResult:
        store = self._store(kind)
        value = self._validate_record(kind, payload)
        record_id = int(value.get("id", 0) or 0)
        if record_id <= 0:
            record_id = self.services._allocate_id()
            value["id"] = record_id
        store[record_id] = value
        return CoreOperationResult(True, f"{kind[:-1].title()} metadata saved", copy.deepcopy(value))

    def delete_record(self, kind: str, record_id: int) -> CoreOperationResult:
        store = self._store(kind)
        if int(record_id) not in store:
            return CoreOperationResult(False, f"Unknown {kind[:-1]} id {record_id}")
        removed = store.pop(int(record_id))
        return CoreOperationResult(True, f"{kind[:-1].title()} metadata deleted", removed)

    def _store(self, kind: str) -> dict[int, dict[str, Any]]:
        if kind not in self.RECORD_KINDS:
            raise ValueError(f"Unsupported metadata kind: {kind}")
        return getattr(self.services, f"_{kind}")

    @staticmethod
    def _validate_record(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
        value = copy.deepcopy(dict(payload))
        value["name"] = str(value.get("name", "")).strip()
        if not value["name"]:
            raise ValueError(f"{kind[:-1]} name is required")
        for axis in ("x", "y", "z"):
            if axis in value:
                value[axis] = int(value[axis])
        if kind in {"spawns", "npcs"}:
            value["kind"] = "npc" if kind == "npcs" else "monster"
            value["radius"] = max(0, int(value.get("radius", 1)))
            value["spawntime"] = max(1, int(value.get("spawntime", value.get("interval", 60))))
        if kind == "towns":
            value["town_id"] = int(value.get("town_id", value.get("id", 0)) or 0)
        if kind == "houses":
            value["house_id"] = int(value.get("house_id", value.get("id", 0)) or 0)
            value["town_id"] = int(value.get("town_id", 0) or 0)
            value["rent"] = max(0, int(value.get("rent", 0) or 0))
        return value

    def _rollback(self, snapshot: Any, failure: CoreOperationResult) -> CoreOperationResult:
        rollback = self.services.map.restore_edit_snapshot(snapshot)
        if not rollback.ok:
            return CoreOperationResult(False, f"{failure.message}; rollback failed: {rollback.message}")
        return CoreOperationResult(False, f"{failure.message}; atomic rollback completed", failure.payload)
