from __future__ import annotations

from dataclasses import dataclass


@dataclass
class BorderOptionsState:
    """Runtime equivalent of RME's USE_AUTOMAGIC/BORDER_IS_GROUND pair."""

    automagic: bool = True
    border_is_ground: bool = True

    def set_automagic(self, enabled: bool) -> None:
        value = bool(enabled)
        self.automagic = value
        self.border_is_ground = value

