"""Ownership de propuesta de IA entre clientes MCP (Claude, Codex, OpenCode...).

Antes: `_current_proposal` era un slot global sin dueno. Si un cliente creaba
una propuesta y, antes de que se aprobara/rechazara, otro cliente creaba otra,
la primera quedaba huerfana en silencio y el segundo cliente terminaba
aprobando/rechazando lo que no era suyo.

Ahora: RmeMcpServer recuerda que client_name (tomado del `clientInfo.name` del
handshake MCP estandar) creo la propuesta pendiente, y bloquea con
RME-AI-PROPOSAL-OWNED a cualquier otro cliente que intente crear, aprobar o
rechazar mientras siga pendiente (fail-closed).
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["RME_MCP_ALLOW_APPROVAL"] = "1"

from types import SimpleNamespace

import mcp_server
from workspace_core.interfaces import AiProposal, CoreOperationResult


class _AiStub:
    def __init__(self):
        self._proposal = None

    def generate_proposal(self, prompt):
        self._proposal = AiProposal(id="p1", prompt=prompt, plan=None, status="proposed")
        return CoreOperationResult(True, "created", payload=self._proposal)

    def approve_proposal(self, proposal_id=None):
        if self._proposal is not None:
            self._proposal = AiProposal(self._proposal.id, self._proposal.prompt, self._proposal.plan, status="approved")
        return CoreOperationResult(True, "approved")

    def reject_proposal(self, proposal_id=None):
        if self._proposal is not None:
            self._proposal = AiProposal(self._proposal.id, self._proposal.prompt, self._proposal.plan, status="rejected")
        return CoreOperationResult(True, "rejected")

    @property
    def current_proposal(self):
        return self._proposal

    @property
    def current_diff(self):
        return None


def _make_server() -> mcp_server.RmeMcpServer:
    services = SimpleNamespace(ai=_AiStub())
    return mcp_server.RmeMcpServer(services)


def test_second_client_cannot_create_proposal_while_first_is_pending():
    server = _make_server()

    first = server.call("rme_create_proposal", {"request": "abrir muro norte"}, client_name="claude-desktop")
    assert first["ok"]

    second = server.call("rme_create_proposal", {"request": "otra cosa"}, client_name="codex")
    assert second["ok"] is False
    assert second["blocker"] == "RME-AI-PROPOSAL-OWNED"
    assert server.services.ai.current_proposal.prompt == "abrir muro norte"


def test_same_client_can_iterate_its_own_pending_proposal():
    server = _make_server()

    server.call("rme_create_proposal", {"request": "v1"}, client_name="opencode")
    second = server.call("rme_create_proposal", {"request": "v2"}, client_name="opencode")

    assert second["ok"]
    assert server.services.ai.current_proposal.prompt == "v2"


def test_other_client_cannot_approve_a_proposal_it_does_not_own():
    server = _make_server()
    server.call("rme_create_proposal", {"request": "abrir muro norte"}, client_name="claude-desktop")

    blocked = server.call(
        "rme_approve_proposal", {"proposal_id": "p1", "confirm": True}, client_name="codex",
    )
    assert blocked["ok"] is False
    assert blocked["blocker"] == "RME-AI-PROPOSAL-OWNED"
    assert server.services.ai.current_proposal.status == "proposed"


def test_owner_can_approve_and_then_a_new_client_can_create():
    server = _make_server()
    server.call("rme_create_proposal", {"request": "abrir muro norte"}, client_name="claude-desktop")

    approved = server.call(
        "rme_approve_proposal", {"proposal_id": "p1", "confirm": True}, client_name="claude-desktop",
    )
    assert approved["ok"]

    next_one = server.call("rme_create_proposal", {"request": "siguiente"}, client_name="codex")
    assert next_one["ok"]


def test_owner_can_reject_freeing_the_slot_for_others():
    server = _make_server()
    server.call("rme_create_proposal", {"request": "abrir muro norte"}, client_name="claude-desktop")

    rejected = server.call("rme_reject_proposal", {"proposal_id": "p1"}, client_name="claude-desktop")
    assert rejected["ok"]

    next_one = server.call("rme_create_proposal", {"request": "siguiente"}, client_name="opencode")
    assert next_one["ok"]


def test_client_name_missing_is_treated_as_a_distinct_anonymous_owner():
    server = _make_server()
    server.call("rme_create_proposal", {"request": "abrir muro norte"}, client_name="claude-desktop")

    blocked = server.call("rme_create_proposal", {"request": "otra"}, client_name=None)
    assert blocked["ok"] is False
    assert blocked["blocker"] == "RME-AI-PROPOSAL-OWNED"
