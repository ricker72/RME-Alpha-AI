"""Single-proposal multi-client ownership guard (fail-closed).

Mirrors the desktop ``mcp_server.py`` semantics: while one MCP client owns
a pending (``proposed``) proposal, any other client is blocked from
creating, approving or rejecting with ``RME-AI-PROPOSAL-OWNED``. Ownership
releases when the owner approves, rejects, or a client acts with no pending
proposal. Hosts pass a ``pending`` predicate over their own proposal state;
this kernel holds no map or transport state.
"""

from __future__ import annotations

from typing import Any, Callable

BLOCKER = "RME-AI-PROPOSAL-OWNED"


class ProposalOwnershipGuard:
    """Track which MCP client owns the pending proposal, if any."""

    def __init__(self) -> None:
        self.owner: str | None = None

    def pending_elsewhere(
        self, client_name: str | None, *, is_pending: Callable[[], bool]
    ) -> bool:
        """True when another client owns a still-pending proposal."""
        try:
            pending = bool(is_pending())
        except Exception:
            return True
        return pending and self.owner not in (None, client_name)

    def check_create(
        self, client_name: str | None, *, is_pending: Callable[[], bool]
    ) -> dict[str, Any] | None:
        """Block creating while another client's proposal awaits review."""
        if not self.pending_elsewhere(client_name, is_pending=is_pending):
            return None
        return {
            "ok": False,
            "message": (
                f"A proposal from '{self.owner}' is still pending review. "
                "Approve or reject it before creating another one."
            ),
            "blocker": BLOCKER,
        }

    def require_owner(
        self, client_name: str | None, *, is_pending: Callable[[], bool]
    ) -> dict[str, Any] | None:
        """Block approve/reject from anyone but the owning client."""
        if not self.pending_elsewhere(client_name, is_pending=is_pending):
            return None
        return {
            "ok": False,
            "message": (
                f"This proposal belongs to '{self.owner}'; only that client "
                "can approve or reject it."
            ),
            "blocker": BLOCKER,
        }

    def claim(self, client_name: str | None) -> None:
        self.owner = client_name or "unknown"

    def release(self) -> None:
        self.owner = None


__all__ = ["BLOCKER", "ProposalOwnershipGuard"]
