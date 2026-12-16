"""Cached bridge between desktop clients and planner knowledge services."""

from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
import struct
import logging
import re
import time
from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from core.world_generator.planner_knowledge_database import PlannerKnowledgeDatabase
from core.world_generator.planner_visual_memory import PlannerVisualMemoryCache
from core.world_generator.experience_learning_loop import ExperienceLearningLoop
from core.world_generator.planner_database_client import PlannerDatabaseClient
from core.world_generator.planner_material_brief import CertifiedMaterialBriefBuilder
from core.ai.model_provider_orchestrator import ModelProviderOrchestrator

logger = logging.getLogger("rme_agent.planner_bridge")

if TYPE_CHECKING:
    from core.world_generator.mapper_planner import MapperPlan


class WorkspacePlannerBridge:
    def __init__(self, root: str | Path = ".", *, query_cache_limit: int = 128) -> None:
        self.root = Path(root).resolve()
        self.database_path = self.root / "exports" / "planner_knowledge" / "RME_PLANNER_KNOWLEDGE.sqlite3"
        self.experience_path = self.root / "exports" / "planner_knowledge" / "RME_PLANNER_EXPERIENCE.sqlite3"
        self.memory_path = self.root / "exports" / "planner_visual_memory" / "VISUAL_MEMORY_CACHE.json"
        self.database = PlannerKnowledgeDatabase(self.database_path)
        try:
            self.experience = PlannerDatabaseClient(self.root)
            self.database_server_mode = "LOCAL_SERVER"
        except (OSError, RuntimeError, ValueError):
            self.experience = ExperienceLearningLoop(self.experience_path)
            self.database_server_mode = "DIRECT_FALLBACK"
        self.visual_memory = PlannerVisualMemoryCache(self.memory_path)
        self.model_orchestrator = ModelProviderOrchestrator(self.root)
        self.query_cache_limit = max(1, int(query_cache_limit))
        self._query_cache: OrderedDict[tuple[str, int, int, str], tuple[dict[str, Any], ...]] = OrderedDict()
        self._memory_cache: dict[str, Any] | None = None
        self._memory_mtime_ns = -1
        # Active client pack this bridge serves (hybrid parity with the
        # desktop Workspace, which rebinds on every asset-profile switch).
        # The fingerprint joins every cache key so rows resolved for one
        # appearances-*.dat can never leak into another pack's proposals.
        self.pack_fingerprint = ""
        self.material_root: Path | None = None
        self.cache_hits = 0
        self.cache_misses = 0
        self.last_error = ""

    def memory(self) -> dict[str, Any]:
        mtime = self.memory_path.stat().st_mtime_ns if self.memory_path.is_file() else -1
        if self._memory_cache is not None and mtime == self._memory_mtime_ns:
            self.cache_hits += 1
            return copy.deepcopy(self._memory_cache)
        self.cache_misses += 1
        payload = self.visual_memory.load()
        self._memory_cache = dict(payload)
        self._memory_mtime_ns = mtime
        return copy.deepcopy(payload)

    @staticmethod
    def fingerprint_appearances(appearances_path: str | Path | None) -> str:
        """Cheap pack identity (name + mtime + size, no full-file hash)."""
        if appearances_path is None:
            return ""
        try:
            candidate = Path(appearances_path).expanduser()
            stat = candidate.stat()
        except OSError:
            return ""
        return f"{candidate.name}:{stat.st_mtime_ns}:{stat.st_size}"

    def rebind_pack(
        self,
        material_root: str | Path | None = None,
        appearances_path: str | Path | None = None,
        *,
        fingerprint: str = "",
    ) -> str:
        """Point the bridge at a new client pack and drop versioned caches.

        Returns the active fingerprint. Direct ``_query_cache.clear()``
        calls keep working; this method is the version-aware entry point
        the desktop Workspace prefers on profile switch.
        """
        if material_root is not None:
            try:
                self.material_root = Path(material_root).expanduser().resolve()
            except OSError:
                pass
        self.pack_fingerprint = fingerprint or self.fingerprint_appearances(appearances_path)
        self._query_cache.clear()
        self._memory_cache = None
        return self.pack_fingerprint

    def search_materials(self, query: str, limit: int = 50) -> list[dict[str, Any]]:
        normalized = " ".join(str(query).lower().split())
        if not normalized or not self.database_path.is_file():
            return []
        mtime = self.database_path.stat().st_mtime_ns
        key = (normalized, max(1, min(500, int(limit))), mtime, self.pack_fingerprint)
        cached = self._query_cache.pop(key, None)
        if cached is not None:
            self.cache_hits += 1
            self._query_cache[key] = cached
            return [dict(row) for row in cached]
        self.cache_misses += 1
        try:
            if self.database_server_mode == "LOCAL_SERVER":
                rows = tuple(dict(row) for row in self.experience.search_materials(normalized, key[1]))
            else:
                rows = tuple(dict(row) for row in self.database.search_materials(normalized, key[1]))
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            return []
        self._query_cache[key] = rows
        while len(self._query_cache) > self.query_cache_limit:
            self._query_cache.popitem(last=False)
        return [dict(row) for row in rows]

    def create_plan(self, objective: str, *, provider_mode: str | None = None) -> tuple["MapperPlan", dict[str, Any]]:
        from core.world_generator.hierarchical_architectural_planner import HierarchicalArchitecturalPlanner
        from core.world_generator.mapper_planner import build_mapper_plan

        governed_objective = objective
        objective, _marker, _contract = objective.partition("[[RME_GOVERNANCE_CONTRACT]]")
        objective = objective.strip() or governed_objective
        started = time.monotonic()
        logger.info(
            "PLANNER_STAGE_BEGIN stage=memory objective_chars=%s governed_chars=%s",
            len(objective), len(governed_objective),
        )
        memory = self.memory()
        logger.info("PLANNER_STAGE_END stage=memory elapsed_ms=%.1f", (time.monotonic() - started) * 1000)
        stage_started = time.monotonic()
        experience_guidance = self.experience.guidance(objective)
        logger.info("PLANNER_STAGE_END stage=experience_guidance elapsed_ms=%.1f", (time.monotonic() - stage_started) * 1000)
        reference_archetypes: list[dict[str, Any]] = []
        reference_scans: list[dict[str, Any]] = []
        world_town_scans: list[dict[str, Any]] = []
        quest_script_patterns: list[dict[str, Any]] = []
        if self.database_path.is_file():
            stage_started = time.monotonic()
            queries = (
                ("reference_archetypes", self.database.reference_archetypes),
                ("reference_scans", self.database.reference_scans),
                ("world_town_scans", self.database.world_town_scans),
                ("quest_script_patterns", self.database.quest_script_patterns),
            )
            results: dict[str, list[dict[str, Any]]] = {}
            for name, query in queries:
                try:
                    results[name] = query(objective)
                except (OSError, sqlite3.Error, ValueError, json.JSONDecodeError) as exc:
                    self.last_error = f"{name}: {type(exc).__name__}: {exc}"
                    results[name] = []
            reference_archetypes = results["reference_archetypes"]
            reference_scans = results["reference_scans"]
            world_town_scans = results["world_town_scans"]
            quest_script_patterns = results["quest_script_patterns"]
            logger.info("PLANNER_STAGE_END stage=knowledge_queries elapsed_ms=%.1f", (time.monotonic() - stage_started) * 1000)
        ai_context = {
            "positive_rule_count": len(experience_guidance.get("positive_rules", ())),
            "negative_constraint_count": len(experience_guidance.get("negative_constraints", ())),
            "reference_names": [row.get("name", "") for row in reference_archetypes[:12]],
            "town_names": [row.get("town", "") for row in world_town_scans[:12]],
            "visual_tags": sorted(memory.get("learned_priors", {}).get("profiles_by_tag", {}))[:20],
        }
        from core.knowledge.tibia_external_knowledge import TibiaExternalKnowledge
        external = TibiaExternalKnowledge(self.root)
        if external.wiki_url:
            ai_context["tibia_external_knowledge"] = external.query(objective)
        # The objective is whitespace-normalised to ONE line before it gets here, so the old
        # "until end of line" regex swallowed the whole prompt. Use the quoted directive instead.
        from core.world_generator.image_blueprint import parse_image_directive

        image_directive = parse_image_directive(objective)
        if image_directive:
            ai_context["reference_image_path"] = image_directive["path"]
            ai_context["visual_reference_policy"] = {
                "mode": "analyze_then_reconstruct",
                "allow_pixel_copy": False,
                "low_detail_behavior": "report uncertainty and create an original variant",
            }
        material_brief: dict[str, Any] = {}
        reference_brief: dict[str, Any] = {}
        technical_grammar: dict[str, Any] = {}
        try:
            stage_started = time.monotonic()
            material_brief = (
                self.experience.material_brief(objective)
                if self.database_server_mode == "LOCAL_SERVER"
                else CertifiedMaterialBriefBuilder(self.database_path).build(objective)
            )
        except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
            self.last_error = f"Material brief: {type(exc).__name__}: {exc}"
        logger.info("PLANNER_STAGE_END stage=material_brief elapsed_ms=%.1f", (time.monotonic() - stage_started) * 1000)
        try:
            stage_started = time.monotonic()
            if self.database_server_mode == "LOCAL_SERVER":
                reference_brief = self.experience.reference_brief(objective)
            else:
                from core.world_generator.planner_reference_brief import CertifiedReferenceBriefBuilder

                reference_brief = CertifiedReferenceBriefBuilder(self.database_path).build(objective)
        except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
            self.last_error = f"Reference brief: {type(exc).__name__}: {exc}"
        logger.info("PLANNER_STAGE_END stage=reference_brief elapsed_ms=%.1f", (time.monotonic() - stage_started) * 1000)
        # Fallback for portable builds whose server database has not been rebuilt.
        # The reference OTBM is analysed abstractly; source coordinates never enter the plan.
        if reference_brief.get("status") != "PASS":
            from core.world_generator.reference_map_corpus import ReferenceMapCorpusAnalyzer

            reference_match = re.search(r"(?:Referencia|Reference)\s*:\s*[\"']?([^\"'\n]+\.otbm)", objective, re.IGNORECASE)
            candidates = [Path(reference_match.group(1).strip())] if reference_match else []
            if "krailos" in objective.casefold():
                candidates.append(self.root / "projects" / "Mapas Referencia" / "Krailos" / "Krailos.otbm")
            analyzer = ReferenceMapCorpusAnalyzer(self.root)
            for candidate in candidates:
                try:
                    if candidate.is_file() and candidate.resolve().is_relative_to(analyzer.corpus_root):
                        profile = analyzer.analyze_path(candidate)
                        reference_brief = {
                            "status": profile.get("status", "BLOCKED"),
                            "source": "direct_reference_fallback",
                            "brief_hash": profile.get("source_sha256", ""),
                            "reference_maps": [profile],
                            "world_towns": [],
                        }
                        break
                except (OSError, ValueError, struct.error):
                    continue
        try:
            stage_started = time.monotonic()
            technical_grammar = self.database.rme_technical_grammar(objective)
        except (OSError, RuntimeError, ValueError, sqlite3.Error, json.JSONDecodeError) as exc:
            self.last_error = f"RME grammar: {type(exc).__name__}: {exc}"
        logger.info("PLANNER_STAGE_END stage=technical_grammar elapsed_ms=%.1f", (time.monotonic() - stage_started) * 1000)
        ai_context["certified_material_brief"] = material_brief
        ai_context["certified_reference_brief"] = reference_brief
        visual_knowledge = []
        for reference in reference_brief.get("reference_maps", [])[:8]:
            source = Path(str(reference.get("source", "")))
            candidates = [self.root / "exports" / "reference_learning" / f"{source.stem}.visual.json"]
            candidates += list((self.root / "exports" / "reference_learning").glob(f"{source.stem}*.visual.json"))
            for package_path in candidates:
                if package_path.is_file():
                    try:
                        visual_knowledge.append(json.loads(package_path.read_text(encoding="utf-8")))
                    except (OSError, json.JSONDecodeError):
                        pass
                    break
        ai_context["reference_visual_knowledge"] = {
            "format": "rme-reference-visual-v1",
            "packages": visual_knowledge,
            "instruction": "Use every available floor, official minimap colors, roles, connectors, and transitions; never replay coordinates.",
        }
        neon_started = time.monotonic()
        try:
            from core.world_generator.neon_reference_store import NeonReferenceStore
            neon = NeonReferenceStore()
            if neon.enabled:
                ai_context["shared_reference_knowledge"] = neon.search(objective, limit=6)
                logger.info(
                    "NEON_SEARCH_OK rows=%s terms=%s elapsed_ms=%.1f",
                    len(ai_context["shared_reference_knowledge"]), neon.search_terms(objective),
                    (time.monotonic() - neon_started) * 1000,
                )
        except Exception as exc:  # noqa: BLE001 - psycopg errors are not OSError/RuntimeError
            ai_context["shared_reference_knowledge"] = []
            logger.warning(
                "NEON_SEARCH_FAILED error_type=%s detail=%s elapsed_ms=%.1f",
                type(exc).__name__, str(exc)[:160], (time.monotonic() - neon_started) * 1000,
            )
        ai_context["certified_rme_grammar"] = technical_grammar
        ai_context["validated_experience_rules"] = experience_guidance
        try:
            stage_started = time.monotonic()
            ai_proposal = (
                    self.experience.ai_plan(governed_objective, context=ai_context, mode=provider_mode)
                    if self.database_server_mode == "LOCAL_SERVER"
                    else self.model_orchestrator.propose(governed_objective, context=ai_context, mode=provider_mode)
            )
        except (OSError, RuntimeError, ValueError) as exc:
            self.last_error = f"AI gateway: {type(exc).__name__}: {exc}"
            ai_proposal = self.model_orchestrator.propose(governed_objective, context=ai_context)
        logger.info("PLANNER_STAGE_END stage=ai_proposal elapsed_ms=%.1f", (time.monotonic() - stage_started) * 1000)
        stage_started = time.monotonic()
        plan = build_mapper_plan(
            city_blueprint={},
            hunt_blueprint={},
            semantic_plan=SimpleNamespace(objective=objective),
            world_style_profile={
                "visual_memory": memory.get("learned_priors", {}),
                "memory_format": memory.get("format", ""),
                "reference_corpus": {
                    "archetypes": reference_archetypes,
                    "scanner_reports": reference_scans,
                    "world_town_scans": world_town_scans,
                    "variation_policy": "resample proportions and topology; never replay source coordinates",
                    "similarity_guard_required": True,
                },
                "reference_visual_knowledge": ai_context["reference_visual_knowledge"],
                "quest_script_knowledge": {
                    "patterns": quest_script_patterns,
                    "source": "sqlite",
                    "executes_lua": False,
                    "returns_source_code": False,
                },
                "certified_material_catalog": {
                    "status": material_brief.get("status", "UNAVAILABLE"),
                    "catalog_hash": material_brief.get("catalog_hash", ""),
                    "materials": {
                        str(row.get("key")): {
                            "name": str(row.get("name", "")),
                            "type": str(row.get("type", "")),
                        }
                        for row in material_brief.get("brushes", ())
                        if isinstance(row, dict) and row.get("key")
                    },
                    "contains_raw_ids": False,
                },
                "certified_rme_grammar": technical_grammar,
                "certified_reference_grammar": {
                    "status": reference_brief.get("status", "UNAVAILABLE"),
                    "brief_hash": reference_brief.get("brief_hash", ""),
                    "reference_maps": [row.get("name", "") for row in reference_brief.get("reference_maps", ())],
                    "world_towns": [row.get("town", "") for row in reference_brief.get("world_towns", ())],
                    "source_geometry_included": False,
                },
                "reference_profile": (
                    reference_brief.get("reference_maps", [{}])[0]
                    if reference_brief.get("reference_maps") else {}
                ),
            },
            experience_guidance=experience_guidance,
            semantic_ai_guidance=ai_proposal.get("guidance", {}),
        )
        plan.reference_style.setdefault("semantic_ai", {})["proposal_id"] = str(ai_proposal.get("proposal_id", ""))
        if image_directive:
            plan.policies["image_reference"] = image_directive
            logger.info(
                "IMAGE_REFERENCE_ACTIVE file=%s tiles=%sx%s floor=%s",
                Path(image_directive["path"]).name, image_directive["cols"], image_directive["rows"] or "auto", image_directive["floor"],
            )
        logger.info("PLANNER_STAGE_END stage=build_mapper_plan elapsed_ms=%.1f total_ms=%.1f", (time.monotonic() - stage_started) * 1000, (time.monotonic() - started) * 1000)
        try:
            hierarchy = HierarchicalArchitecturalPlanner(self.root).enrich(plan)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            hierarchy = {"status": "BLOCKED", "reason": self.last_error}
        hierarchy_status = str(hierarchy.get("status", "BLOCKED")).upper()
        return plan, {
            "status": "PASS" if hierarchy_status in {"PASS", "NOT_REQUESTED"} else "BLOCKED",
            "proposal_only": True,
            "writes_tiles_directly": False,
            "knowledge_database": str(self.database_path),
            "visual_memory": str(self.memory_path),
            "experience_database": str(self.experience_path),
            "database_server_mode": self.database_server_mode,
            "experience_guidance": {
                "positive_rules": len(experience_guidance.get("positive_rules", ())),
                "negative_constraints": len(experience_guidance.get("negative_constraints", ())),
                "stores_source_geometry": experience_guidance.get("stores_source_geometry"),
            },
            "semantic_ai": {
                "status": ai_proposal.get("status"),
                "provider": ai_proposal.get("provider"),
                "model": ai_proposal.get("model"),
                "applied": bool(plan.policies.get("semantic_ai_applied")),
                "writes_tiles_directly": False,
                "errors": ai_proposal.get("errors", []),
                "contributors": ai_proposal.get("contributors", []),
                "agreement": ai_proposal.get("agreement", {}),
                "material_grounding": {
                    "status": material_brief.get("status", "UNAVAILABLE"),
                    "catalog_hash": material_brief.get("catalog_hash", ""),
                    "allowed_key_count": len(material_brief.get("allowed_material_keys", ())),
                    "model_writes_ids": False,
                    "placement_authority": "RME Brush Engine",
                },
                "reference_grounding": {
                    "status": reference_brief.get("status", "UNAVAILABLE"),
                    "brief_hash": reference_brief.get("brief_hash", ""),
                    "reference_maps": [row.get("name", "") for row in reference_brief.get("reference_maps", ())],
                    "world_towns": [row.get("town", "") for row in reference_brief.get("world_towns", ())],
                    "source_geometry_included": False,
                },
                "proposal_id": ai_proposal.get("proposal_id", ""),
            },
            "reproducibility": {
                "objective_sha256": hashlib.sha256(objective.encode("utf-8", errors="replace")).hexdigest(),
                "objective_seed": plan.policies.get("objective_seed"),
                "layout_variant": plan.policies.get("layout_variant"),
                "provider": ai_proposal.get("provider", ""),
                "model": ai_proposal.get("model", ""),
                "status": ai_proposal.get("status", ""),
                "fallback": ai_proposal.get("status") == "DETERMINISTIC_FALLBACK",
                "reference_brief_hash": reference_brief.get("brief_hash", ""),
            },
            "reference_archetypes": [row["name"] for row in reference_archetypes],
            "reference_scans": [row["map"] for row in reference_scans],
            "world_town_scans": [row["town"] for row in world_town_scans],
            "quest_script_patterns": [row["name"] for row in quest_script_patterns],
            "reference_scanner": {
                "source": "sqlite",
                "loads_world_otbm": False,
                "returns_source_layout": False,
            },
            "world_town_scanner": {
                "source": "sqlite",
                "loads_world_otbm": False,
                "floors": list(range(16)),
                "krailos_excluded": True,
            },
            "quest_script_scanner": {
                "source": "sqlite",
                "loads_server_scripts": False,
                "executes_lua": False,
                "returns_source_code": False,
            },
            "hierarchy": hierarchy,
            "plan": plan.to_report(),
        }

    def audit(self) -> dict[str, object]:
        return {
            "planner_bridge_ready": True,
            "database_available": self.database_path.is_file(),
            "visual_memory_available": self.memory_path.is_file(),
            "experience_learning": self.experience.audit(),
            "semantic_ai": self.model_orchestrator.audit(),
            "database_server_mode": self.database_server_mode,
            "reference_corpus_available": self.database_path.is_file(),
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
            "pack_fingerprint": self.pack_fingerprint,
            "material_root": str(self.material_root) if self.material_root else "",
            "last_error": self.last_error,
        }

    def ai_preferences(self) -> dict[str, Any]:
        if self.database_server_mode == "LOCAL_SERVER":
            return self.experience.ai_preferences()
        return {"status": "PASS", "mode": "auto"}

    def set_ai_mode(self, mode: str) -> dict[str, Any]:
        if self.database_server_mode != "LOCAL_SERVER":
            raise RuntimeError("AI preferences require the local Planner server")
        return self.experience.set_ai_mode(mode)

    def set_ai_api_key(self, provider: str, api_key: str) -> dict[str, Any]:
        if self.database_server_mode != "LOCAL_SERVER":
            raise RuntimeError("AI credentials require the local Planner server")
        return self.experience.set_ai_api_key(provider, api_key)

    def get_ai_api_key_status(self, provider: str) -> dict[str, Any]:
        if self.database_server_mode != "LOCAL_SERVER":
            return {"status": "FAIL", "provider": provider, "configured": False, "error": "local_server_required"}
        return self.experience.get_ai_api_key_status(provider)

    def test_ai_api_key(self, provider: str) -> dict[str, Any]:
        if self.database_server_mode != "LOCAL_SERVER":
            return {"status": "FAIL", "provider": provider, "error": "local_server_required"}
        return self.experience.test_ai_api_key(provider)

    def get_ai_provider_capabilities(self, provider: str) -> dict[str, Any]:
        if self.database_server_mode != "LOCAL_SERVER":
            return {"status": "FAIL", "provider": provider, "error": "local_server_required"}
        return self.experience.get_ai_provider_capabilities(provider)

    def get_active_ai_provider(self) -> dict[str, Any]:
        if self.database_server_mode != "LOCAL_SERVER":
            return {"status": "PASS", "active_provider": "none"}
        return self.experience.get_active_ai_provider()

    def list_ai_models(self, provider: str) -> dict[str, Any]:
        if self.database_server_mode != "LOCAL_SERVER":
            return {"status": "FAIL", "provider": provider, "models": [], "error": "local_server_required"}
        return self.experience.list_ai_models(provider)

    def set_ai_model(self, provider: str, model: str) -> dict[str, Any]:
        if self.database_server_mode != "LOCAL_SERVER":
            raise RuntimeError("AI model selection requires the local Planner server")
        return self.experience.set_ai_model(provider, model)


__all__ = ["WorkspacePlannerBridge"]
