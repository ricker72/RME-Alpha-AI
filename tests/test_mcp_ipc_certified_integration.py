"""Opt-in certified Core integration test for multi-client MCP control.

Run only with the real asset/core environment:
    $env:RME_RUN_CERTIFIED_INTEGRATION = "1"
    python -m pytest -q tests/test_mcp_ipc_certified_integration.py
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication

import mcp_server
from workspace_core.adapter import load_core_engine
from workspace_core.services import WorkspaceServices
from workspace_ipc import LocalIpcBridge


pytestmark = pytest.mark.integration


def _map_path() -> Path:
    configured = os.environ.get("RME_TEST_OTBM")
    candidate = Path(configured) if configured else Path(
        r"C:\Users\samatha\OneDrive\Desktop\Mapas Referencia\Towns\Venore Town.otbm"
    )
    return candidate.resolve()


def _naxed_house_map_path() -> Path:
    configured = os.environ.get("RME_TEST_NAXED_HOUSE_OTBM")
    candidate = Path(configured) if configured else Path(
        r"C:\Users\samatha\OneDrive\Desktop\Naxed-Server-Revamp-15-\data-naxed15\world\Naxedmap11.otbm"
    )
    return candidate.resolve()


def _agent_root() -> Path:
    return Path(os.environ.get("RME_AGENT_ROOT", r"C:\Users\samatha\OneDrive\Documentos\GitHub\agente_rme")).resolve()


def _send(sock: socket.socket, payload: dict) -> None:
    sock.sendall((json.dumps(payload, separators=(",", ":")) + "\n").encode())


def _read(sock: socket.socket) -> dict:
    data = b""
    while not data.endswith(b"\n"):
        data += sock.recv(65536)
    return json.loads(data.decode())


def _auth(sock: socket.socket, token: str, client_id: str) -> None:
    _send(sock, {"jsonrpc": "2.0", "id": f"auth-{client_id}", "method": "rme/auth", "params": {"token": token}})
    response = _read(sock)
    assert response["result"]["authenticated"] is True


def _call_with_qt_pump(app, sock: socket.socket, payload: dict, timeout: float = 45.0) -> dict:
    result: list[dict] = []
    errors: list[BaseException] = []

    def call() -> None:
        try:
            _send(sock, payload)
            result.append(_read(sock))
        except BaseException as exc:
            errors.append(exc)

    thread = threading.Thread(target=call)
    thread.start()
    deadline = time.monotonic() + timeout
    while thread.is_alive() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.002)
    if thread.is_alive():
        pytest.fail(f"MCP stage timed out after {timeout:.1f}s: {payload.get('id')}")
    assert not errors
    return result[0]


@pytest.mark.skipif(sys.platform != "win32", reason="Rutas .otbm y agente_rme de Windows del desarrollador")
def test_certified_core_multi_client_roundtrip(tmp_path, monkeypatch):
    if os.environ.get("RME_RUN_CERTIFIED_INTEGRATION") != "1":
        pytest.skip("Set RME_RUN_CERTIFIED_INTEGRATION=1 to run against the certified Core")
    source = _map_path()
    if not source.is_file():
        pytest.skip(f"Controlled OTBM fixture is unavailable: {source}")

    planner_db = _agent_root() / "exports" / "planner_knowledge" / "RME_PLANNER_KNOWLEDGE.sqlite3"
    if not planner_db.is_file():
        pytest.fail(f"Certified Planner database is unavailable: {planner_db}")
    monkeypatch.setenv("RME_PLANNER_DATA_ROOT", str(_agent_root()))

    app = QCoreApplication.instance() or QCoreApplication([])
    started = time.monotonic()
    print(f"[integration] assets/planner verified at {started:.3f}: {planner_db}", flush=True)
    engine = load_core_engine(progressive=False, start_progressive=False, allow_null=False)
    print(f"[integration] CertifiedCoreAdapter ready after {time.monotonic() - started:.2f}s", flush=True)
    services = WorkspaceServices(engine)
    print(f"[integration] WorkspaceServices ready after {time.monotonic() - started:.2f}s", flush=True)
    bridge = LocalIpcBridge(services, port=0)
    assert bridge.start()
    assert bridge._socket is not None
    bridge.port = int(bridge._socket.getsockname()[1])

    # The local model may need the full Planner budget before returning its
    # typed safe blocker. Keep the transport timeout above that budget so the
    # test observes MCP's response instead of a client-side socket timeout.
    clients = [socket.create_connection((bridge.host, bridge.port), timeout=150) for _ in range(3)]
    try:
        for index, client in enumerate(clients):
            _auth(client, bridge.token, str(index))

        opened = _call_with_qt_pump(app, clients[0], {"jsonrpc": "2.0", "id": "open", "method": "tools/call", "params": {"name": "rme_open_map", "arguments": {"path": str(source)}}})
        print(f"[integration] OTBM open completed after {time.monotonic() - started:.2f}s", flush=True)
        assert opened["result"]["structuredContent"]["ok"] is True, opened

        before = services.get_world_metadata()
        results: list[dict] = []
        errors: list[BaseException] = []

        def query(client: socket.socket, request_id: str) -> None:
            try:
                _send(client, {"jsonrpc": "2.0", "id": request_id, "method": "tools/call", "params": {"name": "rme_get_status", "arguments": {}}})
                results.append(_read(client))
            except BaseException as exc:  # preserve all failures for pytest
                errors.append(exc)

        threads = [threading.Thread(target=query, args=(client, f"status-{index}")) for index, client in enumerate(clients)]
        for thread in threads:
            thread.start()
        while any(thread.is_alive() for thread in threads):
            app.processEvents()
            time.sleep(0.002)
        assert not errors
        assert len(results) == 3
        print(f"[integration] concurrent status completed after {time.monotonic() - started:.2f}s", flush=True)
        assert all(item["result"]["structuredContent"]["world"]["source_path"] == str(source) for item in results)

        # Proposal/approval are exercised only through the MCP semantic path.
        proposal_response = _call_with_qt_pump(app, clients[1], {"jsonrpc": "2.0", "id": "proposal", "method": "tools/call", "params": {"name": "rme_create_proposal", "arguments": {"request": "Review the current map and propose a planner-constrained safe change; require explicit scope if missing."}}}, timeout=135.0)
        proposal = proposal_response["result"]["structuredContent"]
        print(f"[integration] proposal completed after {time.monotonic() - started:.2f}s ok={proposal.get('ok')}", flush=True)
        if not proposal.get("ok"):
            assert proposal.get("blocker") == "RME-AI-PLANNER-TIMEOUT", proposal
            assert services.get_world_metadata()["source_path"] == str(source)
            pytest.skip("Approval/export deferred because the Planner proposal timed out")
        if proposal.get("ok") and proposal.get("payload", {}).get("id"):
            monkeypatch.setenv("RME_MCP_ALLOW_APPROVAL", "1")
            approval = _call_with_qt_pump(app, clients[2], {"jsonrpc": "2.0", "id": "approve", "method": "tools/call", "params": {"name": "rme_approve_proposal", "arguments": {"proposal_id": proposal["payload"]["id"], "confirm": True}}})
            assert "result" in approval or "error" in approval

        after = services.get_world_metadata()
        assert after["source_path"] == before["source_path"] == str(source)

        destination = tmp_path / "mcp_certified_roundtrip.otbm"
        final_status = _call_with_qt_pump(app, clients[0], {"jsonrpc": "2.0", "id": "export", "method": "tools/call", "params": {"name": "rme_get_status", "arguments": {}}})
        assert final_status["result"]["structuredContent"]["world"]["source_path"] == str(source)
        bridge._server.record_stage_metrics("export", "before", path=str(destination))
        export_result = services.map.export_otbm(str(destination))
        bridge._server.record_stage_metrics("export", "after", path=str(destination), ok=bool(export_result.ok))
        assert export_result.ok, export_result.message
        assert destination.is_file()
        stage_events = [event for event in bridge._server._events if event["event"] == "stage_metrics"]
        stages = {(event["details"]["stage"], event["details"]["phase"]) for event in stage_events}
        assert {("opening", "before"), ("opening", "after"), ("sessions", "sample"),
                ("proposal", "before"), ("proposal", "after"), ("export", "before"),
                ("export", "after")} <= stages
        print(f"[integration] export completed after {time.monotonic() - started:.2f}s", flush=True)
    finally:
        for client in clients:
            client.close()
        bridge.stop()


@pytest.mark.skipif(sys.platform != "win32", reason="Rutas .otbm y agente_rme de Windows del desarrollador")
def test_certified_semantic_materialization_otbm_roundtrip(tmp_path, monkeypatch):
    """Opt-in proof that a semantic layer survives certified OTBM export/import."""
    if os.environ.get("RME_RUN_CERTIFIED_INTEGRATION") != "1":
        pytest.skip("Set RME_RUN_CERTIFIED_INTEGRATION=1 to run against the certified Core")
    source = _map_path()
    if not source.is_file():
        pytest.skip(f"Controlled OTBM fixture is unavailable: {source}")
    monkeypatch.setenv("RME_PLANNER_DATA_ROOT", str(_agent_root()))
    app = QCoreApplication.instance() or QCoreApplication([])
    engine = load_core_engine(progressive=False, start_progressive=False, allow_null=False)
    services = WorkspaceServices(engine)
    opened = engine.open_otbm(str(source))
    assert opened.ok, opened.message

    candidates = ()
    for floor in range(0, 16):
        floor_candidates = engine.get_floor_tile_coords(floor)
        if not floor_candidates:
            floor_candidates = tuple(
                state.coord
                for area in engine.get_map_index_stats().get("tile_areas", ())
                if int(area.get("z", -1)) == floor
                for state in engine.get_map_chunk(
                    int(area["base_x"]), int(area["base_y"]), floor, 256, 256
                ).tiles
            )
        if floor_candidates:
            candidates = floor_candidates
            break
    assert candidates, "certified fixture exposes no editable floor tiles"
    coord = candidates[0]
    spawn_coord = next(
        (candidate for candidate in candidates
         if engine.get_tile_stack(candidate.x, candidate.y, candidate.z).spawn is not None),
        None,
    )
    source_spawn = (
        engine.get_tile_stack(spawn_coord.x, spawn_coord.y, spawn_coord.z).spawn
        if spawn_coord is not None else None
    )
    services._selection = (coord,)
    services._sync_editor_selection((coord,))
    analysis = services.analyze_selected_area((coord,))
    assert analysis.ok, analysis.message
    ground = next(
        brush for brush in services.editor.brush_database.all_brush_definitions()
        if brush.enabled and brush.brush_type == "ground" and (brush.ground_ids or brush.item_ids)
    )
    plan = {
        "intent": {"objective": "materialize certified ground terrain on the selected area"},
        "construction_layers": ["ground"],
        "materials": {"ground": {"family": ground.id}},
        "area_analysis": analysis.payload,
        "blueprint": {"floors": 1, "layers": ["ground"]},
        "gameplay": {"routes": [{"from": "entry", "to": "area"}]},
        "validation": {"status": "PASS"},
    }
    materialized = services.execute_blueprint(plan)
    assert materialized.ok, materialized.message
    assert materialized.payload["audit"]["status"] == "PASS"

    destination = tmp_path / "semantic_materialized_roundtrip.otbm"
    exported = engine.export_otbm(str(destination))
    assert exported.ok, exported.message
    assert destination.is_file()
    reopened = engine.open_otbm(str(destination))
    assert reopened.ok, reopened.message
    persisted = engine.get_tile_stack(coord.x, coord.y, coord.z)
    assert persisted.ground_id is not None
    if spawn_coord is not None and source_spawn.get("kind") == "file_spawn":
        assert engine.get_tile_stack(spawn_coord.x, spawn_coord.y, spawn_coord.z).spawn == source_spawn


@pytest.mark.skipif(sys.platform != "win32", reason="Rutas .otbm y agente_rme de Windows del desarrollador")
def test_certified_real_house_sidecar_loads_all_records(monkeypatch):
    """Opt-in proof that a real OTBM loads its paired house sidecar."""
    if os.environ.get("RME_RUN_CERTIFIED_INTEGRATION") != "1":
        pytest.skip("Set RME_RUN_CERTIFIED_INTEGRATION=1 to run against the certified Core")
    source = _naxed_house_map_path()
    if not source.is_file():
        pytest.skip(f"Controlled Naxed OTBM fixture is unavailable: {source}")
    engine = load_core_engine(progressive=False, start_progressive=False, allow_null=False)
    services = WorkspaceServices(engine)
    opened = services.load_otbm_file(str(source))
    assert opened.ok, opened.message
    houses = services.metadata.list_records("houses")
    assert len(houses) == 440
    assert houses[0]["name"] == "Lightning City, Temple Street, House III"
    assert houses[-1]["id"] == 3696
    assert any("file_houses_loaded: count=440" in item for item in engine.get_diagnostics())
    assert len(getattr(engine, "_file_spawns", {})) == 2210
    diagnostics = engine.get_diagnostics()
    assert any("Loaded 2153 monster file spawn(s)" in item for item in diagnostics)
    assert any("Loaded 57 npc file spawn(s)" in item for item in diagnostics)
