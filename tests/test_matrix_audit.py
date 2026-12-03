"""Matrix audit: bounded scan, rule hits with file:line, live metrics."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from workspace_core import matrix_audit
from workspace_core.matrix_audit import (
    collect_live_metrics,
    format_report,
    run_render_benchmark,
    scan_codebase,
)


def test_scan_finds_render_hotspots_with_lines(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "viewport").mkdir(parents=True)
    (root / "viewport" / "map_scene.py").write_text(
        "        self._animation_timer.setInterval(33)\n"
        "        items.sort(key=lambda e: e[0])\n",
        encoding="utf-8",
    )
    (root / "viewport" / "map_scene.py.bak-light-control").write_text(
        "setInterval(33)\n", encoding="utf-8",
    )
    monkeypatch.setattr(matrix_audit, "SCAN_DIRS", ("viewport",))
    monkeypatch.setattr(matrix_audit, "SCAN_FILES", ())
    report = scan_codebase(root)
    assert report.files_scanned == 1  # .bak excluido
    assert report.files_skipped >= 1
    by_id = {hit.rule_id for entry in report.files for hit in entry.hits}
    assert "TIMER_INTERVAL" in by_id
    assert "TICK_SORT" in by_id
    for entry in report.files:
        for hit in entry.hits:
            assert hit.line_no >= 1 and hit.line and hit.why


def test_scan_empty_root_never_raises(tmp_path):
    report = scan_codebase(tmp_path / "vacio")
    assert report.files_scanned == 0
    assert "Matrix Render Audit" in format_report(report)


def test_live_metrics_without_scene():
    metrics = collect_live_metrics(None)
    assert metrics["available"] is False
    assert "sin escena viva" in format_report(
        scan_codebase(), metrics, {"available": False}
    )


def test_report_sections_present(tmp_path, monkeypatch):
    monkeypatch.setattr(matrix_audit, "SCAN_DIRS", ("viewport",))
    monkeypatch.setattr(matrix_audit, "SCAN_FILES", ())
    (tmp_path / "viewport").mkdir(exist_ok=True)
    (tmp_path / "viewport" / "a.py").write_text("x = 1\n", encoding="utf-8")
    text = format_report(scan_codebase(tmp_path))
    assert "== VEREDICTO ==" in text
    assert "== TOP ARCHIVOS" in text
    assert "== LIVE" in text
    assert "== BENCHMARK" in text


def _assets_available() -> bool:
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root

        return resolve_appearances_file(resolve_asset_root()) is not None
    except Exception:
        return False


def test_benchmark_smoke(synthetic_client_assets):
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    outcome = run_render_benchmark(tiles=20, ground_id=100)
    assert outcome["available"] is True
    assert outcome["cold_ok"] == 20 and outcome["cached_ok"] == 20
    assert outcome["cold_ms_per_tile"] >= 0
    assert outcome["cached_ms_per_tile"] >= 0


def test_snapshot_roundtrip_and_fallback(tmp_path, monkeypatch):
    from workspace_core.matrix_audit import (
        load_snapshot,
        save_snapshot,
        scan_with_fallback,
    )

    root = tmp_path / "repo"
    (root / "viewport").mkdir(parents=True)
    (root / "viewport" / "m.py").write_text("x.sort(key=lambda e: e)\n", encoding="utf-8")
    monkeypatch.setattr(matrix_audit, "SCAN_DIRS", ("viewport",))
    monkeypatch.setattr(matrix_audit, "SCAN_FILES", ())
    snap = tmp_path / "snap.json"
    saved = save_snapshot(scan_codebase(root), snap)
    assert saved == snap
    loaded = load_snapshot(snap)
    assert loaded is not None and loaded.files_scanned == 1
    assert loaded.total_hits >= 1

    # Raíz vacía + snapshot disponible -> fallback con fecha.
    monkeypatch.setattr(
        matrix_audit, "snapshot_path", lambda _path=None: snap
    )
    report, source = scan_with_fallback(tmp_path / "vacio")
    assert source == "snapshot"
    assert report.files_scanned == 1
    assert "snapshot:" in report.root

    # Sin snapshot tampoco -> vacío explícito, sin excepción.
    monkeypatch.setattr(
        matrix_audit, "snapshot_path", lambda _path=None: tmp_path / "nope.json"
    )
    report2, source2 = scan_with_fallback(tmp_path / "vacio")
    assert source2 == "empty" and report2.files_scanned == 0


def test_hud_empty_scan_shows_guidance(monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    import panels.matrix_audit_hud as hud_module
    from panels.matrix_audit_hud import MatrixAuditHud
    from workspace_core.matrix_audit import CodebaseReport

    monkeypatch.setattr(
        hud_module, "scan_with_fallback",
        lambda _root=None: (CodebaseReport(root="x", files_scanned=0, files_skipped=0, elapsed_ms=1.0), "empty"),
    )
    hud = MatrixAuditHud(None)
    hud.run_scan()
    assert hud._table.rowCount() == 0
    assert "sin fuentes" in hud._code.toPlainText()
    assert "0 archivos" in hud._status.text()


def test_benchmark_prefers_scene_samples():
    from types import SimpleNamespace

    from workspace_core.matrix_audit import run_render_benchmark, sample_stacks_from_scene

    made = []

    class _FakeRenderer:
        class _Cache:
            @staticmethod
            def stats():
                return {"pixmaps_cached": 1, "pixmap_hits": 1, "pixmap_misses": 1, "pixmap_hit_ratio": 0.5}

        pixmap_cache = _Cache()

        def draw_commands(self, stack, context):
            return [SimpleNamespace(layer="Ground")]

        def render(self, stack, context):
            made.append(stack)
            return SimpleNamespace(pixmap=SimpleNamespace())

    from workspace_core.interfaces import TileCoord, TileStack

    scene = SimpleNamespace(_animated_tile_states={
        (1, 2, 7): TileStack(coord=TileCoord(1, 2, 7), ground_id=999, items=(), flags=0),
    })
    samples = sample_stacks_from_scene(scene)
    assert len(samples) == 1 and samples[0].ground_id == 999
    outcome = run_render_benchmark(_FakeRenderer(), tiles=10, sample_stacks=samples)
    assert outcome["available"] is True
    assert outcome["source"] == "scene tiles (1 distinct)"
    assert outcome["cold_ok"] == 10 and outcome["cached_ok"] == 10
    assert len(made) == 20
    assert sample_stacks_from_scene(None) == []
    assert sample_stacks_from_scene(SimpleNamespace()) == []


def test_hud_scan_filter_and_copy():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from panels.matrix_audit_hud import MatrixAuditHud

    hud = MatrixAuditHud(None)
    hud.run_scan()
    assert hud._report is not None and hud._report.files_scanned > 10
    assert hud._table.rowCount() > 0
    hud._filter_edit.setText("zzzz-sin-match-zzzz")
    assert hud._table.rowCount() == 0
    hud._filter_edit.setText("map_scene")
    assert hud._table.rowCount() >= 1
    assert "Matrix Render Audit" in hud.report_text()
    hud.copy_report()
    clipboard = QApplication.clipboard()
    assert clipboard is not None and "Matrix Render Audit" in clipboard.text()
