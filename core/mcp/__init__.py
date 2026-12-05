"""Certified MCP surface: contracts only, no transport.

The STDIO server, authenticated local IPC and Qt process bridge stay in the
desktop Workspace (``mcp_server.py`` / ``workspace_ipc.py``), which is the
only place holding live map documents. This package owns the portable
kernel every host must enforce identically:

- :mod:`core.mcp.tool_registry`: the 14 semantic tool contracts, resources
  and prompt, verbatim from the desktop server (models never get a direct
  tile/OTBM write primitive).
- :mod:`core.mcp.proposal_ownership`: the single-proposal multi-client
  guard (``RME-AI-PROPOSAL-OWNED``, fail-closed).
"""

from __future__ import annotations

from core.mcp.proposal_ownership import ProposalOwnershipGuard
from core.mcp.tool_registry import PROMPT, RESOURCES, TOOLS

__all__ = ["PROMPT", "RESOURCES", "TOOLS", "ProposalOwnershipGuard"]
