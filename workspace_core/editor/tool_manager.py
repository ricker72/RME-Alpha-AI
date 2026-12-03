from __future__ import annotations


class ToolManager:
    """Tracks active editor tool and cursor mode."""

    VALID_TOOLS = {
        "brush",
        "selection",
        "move",
        "paste",
        "transform",
        "delete",
        "erase",
        "fill",
        "replace",
        "zoom_pan",
    }

    def __init__(self, active_tool: str = "brush") -> None:
        self._active_tool = active_tool
        self._active_cursor = "crosshair"

    @property
    def active_tool(self) -> str:
        return self._active_tool

    @property
    def active_cursor(self) -> str:
        return self._active_cursor

    def set_active_tool(self, tool: str) -> None:
        if tool not in self.VALID_TOOLS:
            raise ValueError(f"Unknown editor tool: {tool}")
        self._active_tool = tool
        self._active_cursor = "open_hand" if tool == "zoom_pan" else "crosshair"
