"""
workspace_core/brushes/waypoint_brush.py
=======================================
Waypoint brush for navigation waypoint management in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Optional, Dict, List, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class WaypointBrush(BaseBrush):
    """Waypoint brush for creating and managing navigation waypoints."""

    def __init__(self, engine: Any, brush_data):
        super().__init__(engine, brush_data)
        self._waypoints: Dict[str, TileCoord] = {}
        self._connections: Dict[str, List[str]] = {}
        self._current_waypoint: Optional[str] = None

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "navigation"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("waypoint", "navigation")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview waypoint brush operation."""
        coords = [center_coord]

        if self._current_waypoint:
            message = f"Waypoint: {self._current_waypoint} at ({center_coord.x}, {center_coord.y}, {center_coord.z})"
        else:
            message = f"New waypoint at ({center_coord.x}, {center_coord.y}, {center_coord.z})"

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=message
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate waypoint brush operation."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No waypoint position provided")

        coord = coords_list[0]
        tile_state = self._engine.get_tile_state(coord)

        # Waypoints need to be on walkable ground
        if tile_state and not tile_state.walkable:
            return CoreOperationResult(False, f"Waypoint cannot be placed on non-walkable tile at ({coord.x}, {coord.y}, {coord.z})")

        return CoreOperationResult(True, "Waypoint placement valid")

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Create a new waypoint."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No waypoint position provided")

        coord = coords_list[0]

        # Validate first
        validation = self.validate([coord])
        if not validation.ok:
            return validation

        # Generate unique waypoint name
        waypoint_name = f"waypoint_{len(self._waypoints) + 1}"

        # Store waypoint
        self._waypoints[waypoint_name] = coord
        self._connections[waypoint_name] = []
        self._current_waypoint = waypoint_name

        return CoreOperationResult(True, f"Created waypoint {waypoint_name} at ({coord.x}, {coord.y}, {coord.z})")

    def rename_waypoint(self, new_name: str) -> CoreOperationResult:
        """Rename the current waypoint."""
        if self._current_waypoint is None:
            return CoreOperationResult(False, "No waypoint selected for renaming")

        if new_name in self._waypoints:
            return CoreOperationResult(False, f"Waypoint name {new_name} already exists")

        old_name = self._current_waypoint
        coord = self._waypoints[old_name]
        connections = self._connections[old_name]

        # Update waypoint and connections
        self._waypoints[new_name] = coord
        self._connections[new_name] = connections

        # Update references in other waypoints' connections
        for wp_name, wp_connections in self._connections.items():
            if old_name in wp_connections:
                wp_connections[wp_connections.index(old_name)] = new_name

        # Remove old waypoint
        del self._waypoints[old_name]
        del self._connections[old_name]

        self._current_waypoint = new_name
        return CoreOperationResult(True, f"Renamed waypoint {old_name} to {new_name}")

    def delete_waypoint(self) -> CoreOperationResult:
        """Delete the current waypoint."""
        if self._current_waypoint is None:
            return CoreOperationResult(False, "No waypoint selected for deletion")

        waypoint_name = self._current_waypoint

        # Remove connections to this waypoint
        for connections in self._connections.values():
            if waypoint_name in connections:
                connections.remove(waypoint_name)

        # Remove the waypoint
        del self._waypoints[waypoint_name]
        del self._connections[waypoint_name]

        self._current_waypoint = None
        return CoreOperationResult(True, f"Deleted waypoint {waypoint_name}")

    def connect_waypoints(self, waypoint1: str, waypoint2: str) -> CoreOperationResult:
        """Connect two waypoints."""
        if waypoint1 not in self._waypoints or waypoint2 not in self._waypoints:
            return CoreOperationResult(False, "One or both waypoints do not exist")

        if waypoint2 in self._connections[waypoint1]:
            return CoreOperationResult(False, "Waypoints are already connected")

        # Add bidirectional connection
        self._connections[waypoint1].append(waypoint2)
        self._connections[waypoint2].append(waypoint1)

        return CoreOperationResult(True, f"Connected {waypoint1} and {waypoint2}")

    def visualize_graph(self) -> Dict[str, List[TileCoord]]:
        """Get waypoint graph visualization."""
        visualization: Dict[str, List[TileCoord]] = {}

        for name, coord in self._waypoints.items():
            visualization[name] = [coord]

            # Add connection lines (simplified as adjacent coordinates)
            for connected_name in self._connections[name]:
                if connected_name in self._waypoints:
                    connected_coord = self._waypoints[connected_name]
                    # Add intermediate points for visualization
                    mid_x = (coord.x + connected_coord.x) // 2
                    mid_y = (coord.y + connected_coord.y) // 2
                    visualization[name].append(TileCoord(mid_x, mid_y, coord.z))

        return visualization

    def get_waypoint_list(self) -> List[str]:
        """Get list of all waypoints."""
        return list(self._waypoints.keys())

    def set_current_waypoint(self, waypoint_name: str) -> CoreOperationResult:
        """Set the current waypoint."""
        if waypoint_name not in self._waypoints:
            return CoreOperationResult(False, f"Waypoint {waypoint_name} does not exist")

        self._current_waypoint = waypoint_name
        return CoreOperationResult(True, f"Selected waypoint {waypoint_name}")

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for waypoint brush."""
        if self._current_waypoint:
            current_coord = self._waypoints[self._current_waypoint]
            return f"Waypoint Brush (Active: {self._current_waypoint}) at ({current_coord.x}, {current_coord.y}, {current_coord.z})"
        else:
            return f"Waypoint Brush (New) at ({coord.x}, {coord.y}, {coord.z})"