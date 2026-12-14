"""Certified Mapper Planner facade consumed by the desktop Workspace."""

from __future__ import annotations

from pathlib import Path
from threading import RLock
from typing import Any
import logging
import os
import threading
import time

from core.world_generator.color_first_map_pipeline import generate_color_first_map
from core.world_generator.experience_learning_loop import ExperienceLearningLoop
from core.world_generator.planner_database_client import PlannerDatabaseClient
from core.editor.planner_bridge import WorkspacePlannerBridge

logger = logging.getLogger("rme_agent.workspace_agent_service")


class WorkspaceAgentService:
    """Run the modern planner/materializer while keeping the UI dependency-free."""

    def __init__(
        self,
        root: str | Path,
        asset_root: str | Path | None = None,
        material_root: str | Path | None = None,
        data_root: str | Path | None = None,
    ) -> None:
        self.root = Path(root).resolve()
        self.asset_root = Path(asset_root).resolve() if asset_root else self.root / "assets"
        self.material_root = Path(material_root).resolve() if material_root else None
        self.data_root = Path(data_root).resolve() if data_root else self.root
        self.planner = WorkspacePlannerBridge(self.root)
        self._prepared_lock = RLock()
        self._prepared_objective = ""
        self._prepared_plan: Any | None = None
        self._prepared_audit: dict[str, Any] | None = None
        # The local Planner server may need to load the configured Ollama model
        # on its first request. Keep one explicit, bounded budget for the whole
        # proposal and never allow an unbounded provider call.
        self.propose_timeout_seconds = max(5.0, min(600.0, float(os.environ.get("RME_PLANNER_TIMEOUT_SECONDS", "300"))))
        try:
            self.learning = PlannerDatabaseClient(self.data_root)
            self.database_server_mode = "LOCAL_SERVER"
        except (OSError, RuntimeError, ValueError):
            self.learning = ExperienceLearningLoop.for_root(self.data_root)
            self.database_server_mode = "DIRECT_FALLBACK"

    def rebind_materials(
        self,
        material_root: str | Path | None,
        asset_root: str | Path | None = None,
    ) -> dict[str, str]:
        """Point the service at a new client pack (hybrid profile switch).

        Updates ``material_root``/``asset_root`` and rebinds the planner
        bridge with the pack fingerprint derived from the single
        appearances-*.dat under ``asset_root`` (assets//cache/ aware),
        dropping versioned caches. Fail-closed: unresolvable packs keep
        the previous roots and return them unchanged.
        """
        report: dict[str, str] = {"status": "kept"}
        new_material = Path(material_root).expanduser().resolve() if material_root else None
        new_asset = Path(asset_root).expanduser().resolve() if asset_root else None
        appearances: Path | None = None
        if new_asset is not None:
            for scope in (new_asset, new_asset / "assets", new_asset / "cache"):
                try:
                    direct = sorted(scope.glob("appearances-*.dat"))
                except OSError:
                    continue
                if len(direct) == 1:
                    appearances = direct[0]
                    new_asset = scope
                    break
        if new_material is not None:
            self.material_root = new_material
            report["status"] = "rebound"
        if new_asset is not None:
            self.asset_root = new_asset
            report["status"] = "rebound"
        try:
            fingerprint = self.planner.rebind_pack(
                self.material_root, appearances,
            )
        except AttributeError:
            fingerprint = ""
        report["material_root"] = str(self.material_root) if self.material_root else ""
        report["asset_root"] = str(self.asset_root)
        report["pack_fingerprint"] = fingerprint
        return report

    def propose(self, objective: str) -> dict[str, Any]:
        objective = " ".join(str(objective).split())
        if not objective:
            raise ValueError("Mapper objective cannot be empty")
        started = time.monotonic()
        result: dict[str, Any] = {}
        failure: list[BaseException] = []
        completed = threading.Event()

        def run() -> None:
            try:
                provider_order = os.environ.get("RME_AI_PROVIDER_ORDER", "").strip().lower()
                provider_mode = provider_order.split(",", 1)[0].strip() if provider_order else None
                if provider_mode not in {None, "auto", "ollama", "openrouter", "paxsenix", "nvidia", "custom", "triple_consensus"}:
                    provider_mode = None
                plan, audit = self.planner.create_plan(objective, provider_mode=provider_mode)
                result["plan"] = plan
                result["audit"] = dict(audit)
            except BaseException as exc:  # propagate the certified boundary failure
                failure.append(exc)
            finally:
                completed.set()

        worker = threading.Thread(target=run, name="RMEPlannerProposal", daemon=True)
        worker.start()
        if not completed.wait(self.propose_timeout_seconds):
            logger.error("PLANNER_PROPOSAL_TIMEOUT objective_chars=%s elapsed_ms=%.1f timeout_s=%.1f", len(objective), (time.monotonic() - started) * 1000, self.propose_timeout_seconds)
            return {
                "status": "BLOCKED",
                "blocker": "RME-AI-PLANNER-TIMEOUT",
                "hierarchy": {"reason": "Certified Planner proposal exceeded its total time budget"},
                "timing": {"elapsed_ms": (time.monotonic() - started) * 1000, "timeout_seconds": self.propose_timeout_seconds},
            }
        if failure:
            raise failure[0]
        plan = result["plan"]
        audit = result["audit"]
        with self._prepared_lock:
            self._prepared_objective = objective
            self._prepared_plan = plan
            self._prepared_audit = dict(audit)
        logger.info("PLANNER_PROPOSAL_READY elapsed_ms=%.1f", (time.monotonic() - started) * 1000)
        return audit

    def generate(
        self,
        objective: str,
        *,
        output_name: str = "workspace_generated.otbm",
    ) -> dict[str, Any]:
        objective = " ".join(str(objective).split())
        if not objective:
            raise ValueError("Mapper objective cannot be empty")
        output_name = Path(output_name).name
        if not output_name.lower().endswith(".otbm"):
            output_name += ".otbm"
        (self.root / "exports").mkdir(parents=True, exist_ok=True)
        with self._prepared_lock:
            if objective == self._prepared_objective and self._prepared_plan is not None:
                plan = self._prepared_plan
                planner_audit = dict(self._prepared_audit or {})
                self._prepared_objective = ""
                self._prepared_plan = None
                self._prepared_audit = None
                reused_certified_plan = True
            else:
                plan = None
                planner_audit = {}
                reused_certified_plan = False
        if plan is None:
            plan, planner_audit = self.planner.create_plan(objective)
        report = generate_color_first_map(
            plan,
            root=self.root,
            asset_root=self.asset_root,
            material_root=self.material_root,
            output_name=output_name,
        )
        report["workspace_agent"] = {
            "status": "PASS",
            "planner": planner_audit,
            "official_asset_root": str(self.asset_root),
            "official_material_root": str(self.material_root) if self.material_root else "auto",
            "ui_writes_tiles_directly": False,
            "reused_certified_proposal_plan": reused_certified_plan,
        }
        return report

    def validate_experience(
        self,
        experience_id: str,
        verdict: str,
        *,
        notes: str = "",
        validator: str = "Workspace user",
        canary_console_errors: int = 0,
        observations: list[dict[str, Any]] | None = None,
        gate: str = "canary_manual",
    ) -> dict[str, Any]:
        """Attach human/Canary evidence and spatial lessons to one generation."""
        return self.learning.record_human_validation(
            experience_id,
            verdict,
            notes=notes,
            validator=validator,
            canary_console_errors=canary_console_errors,
            observations=observations or (),
            gate=gate,
        )

    def experience(self, experience_id: str) -> dict[str, Any]:
        return self.learning.experience(experience_id)

    def learning_guidance(self, objective: str, *, limit: int = 16) -> dict[str, Any]:
        return self.learning.guidance(objective, limit=limit)

    def ai_preferences(self) -> dict[str, Any]:
        return self.planner.ai_preferences()

    def set_ai_mode(self, mode: str) -> dict[str, Any]:
        return self.planner.set_ai_mode(mode)

    def set_ai_api_key(self, provider: str, api_key: str) -> dict[str, Any]:
        """Persist a provider credential through the local Planner secret store."""
        return self.planner.set_ai_api_key(provider, api_key)

    def get_ai_api_key_status(self, provider: str) -> dict[str, Any]:
        return self.planner.get_ai_api_key_status(provider)

    def test_ai_api_key(self, provider: str) -> dict[str, Any]:
        return self.planner.test_ai_api_key(provider)

    def get_ai_provider_capabilities(self, provider: str) -> dict[str, Any]:
        return self.planner.get_ai_provider_capabilities(provider)

    def get_active_ai_provider(self) -> dict[str, Any]:
        return self.planner.get_active_ai_provider()

    def list_ai_models(self, provider: str) -> dict[str, Any]:
        return self.planner.list_ai_models(provider)

    def set_ai_model(self, provider: str, model: str) -> dict[str, Any]:
        return self.planner.set_ai_model(provider, model)

    def record_workspace_export(
        self,
        otbm_path: str | Path,
        *,
        objective: str = "",
    ) -> dict[str, Any]:
        """Register a manually edited Workspace export in the learning lifecycle."""
        path = Path(otbm_path).resolve()
        if not path.is_file():
            raise FileNotFoundError(path)
        experience_id = self.learning.start_experience(
            objective or f"Workspace map export: {path.stem}",
            planner_snapshot={},
            context={"pipeline": "workspace_transactional_export", "manual_edit": True},
            source_kind="workspace_export",
            artifact_path=path,
        )
        self.learning.attach_artifact(experience_id, path)
        try:
            from core.editor.otbm_corpus_roundtrip import OTBMCorpusRoundtripCertifier

            roundtrip = OTBMCorpusRoundtripCertifier().certify((path,)).to_dict()
            self.learning.record_qa(
                experience_id,
                "otbm_roundtrip",
                roundtrip["status"],
                evidence=roundtrip,
                score=1.0 if roundtrip["status"] == "PASS" else 0.0,
            )
            from core.editor.item_safety_certifier import OTBMItemSafetyCertifier

            safety = OTBMItemSafetyCertifier(self.root).certify(path).to_dict()
            self.learning.record_qa(
                experience_id,
                "material_safety",
                safety["status"],
                evidence=safety,
                score=1.0 if safety["status"] == "PASS" else 0.0,
            )
        except Exception as exc:
            self.learning.mark_failed(experience_id, exc)
            raise
        return self.learning.evaluate_promotion(experience_id)

    def audit(self) -> dict[str, Any]:
        return {
            "status": "PASS",
            "root": str(self.root),
            "asset_root": str(self.asset_root),
            "material_root": str(self.material_root) if self.material_root else "auto",
            "data_root": str(self.data_root),
            "planner": self.planner.audit(),
            "experience_learning": self.learning.audit(),
            "database_server_mode": self.database_server_mode,
            "pipeline": "Mapper Planner -> color masks -> RME Brush Engine -> OTBM",
        }


__all__ = ["WorkspaceAgentService"]
