"""Version materials — carpetas por versión + resolución + AI context."""
from __future__ import annotations

import json
from pathlib import Path

from workspace_core.asset_versions import (
    active_asset_version,
    active_material_root,
    ai_version_context,
    clear_version_caches,
    items_xml_for_version,
    material_root_for_version,
    version_material_tag,
)
from workspace_core.material_sync.items_sync import parse_canary_items

RESOURCES = Path(__file__).resolve().parents[1] / "resources"


def test_version_material_tag():
    assert version_material_tag("15.33.6ef2e8") == "15.33"
    assert version_material_tag("15.33.8f27df") == "15.33"
    assert version_material_tag("15.30") == "15.30"
    assert version_material_tag("15.24.95dcf3") == "15.24"
    assert version_material_tag(None) is None
    assert version_material_tag("garbage") is None
    assert version_material_tag("") is None


def test_material_root_for_version():
    # data-<tag>/ full trees win when valid; there are no materials-<tag>/
    # dirs anymore (each version self-contains its Canary layout).
    assert material_root_for_version("15.30") == RESOURCES / "data-15.30"
    assert material_root_for_version("15.33.6ef2e8") == RESOURCES / "data-15.33"
    assert material_root_for_version("15.33.8f27df") == RESOURCES / "data-15.33"
    assert material_root_for_version("15.24.95dcf3").name == "materials"
    assert material_root_for_version("99.99").name == "materials"
    assert material_root_for_version(None).name == "materials"
    for folder in (
        RESOURCES / "materials",
        RESOURCES / "data-15.30",
        RESOURCES / "data-15.33",
    ):
        assert folder.is_dir(), folder


def test_live_client_build_fingerprint():
    """The live 15.33.8f27df pack resolves (was: unidentified)."""
    from workspace_core.asset_versions import lookup_version

    entry = lookup_version(
        "2dfa943b548472a1ddc7bc5afe97945bc75e14f1f41d74f728f8e622f5dae7e2"
    )
    assert entry is not None
    assert entry["version"] == "15.33.8f27df"
    assert version_material_tag(entry["version"]) == "15.33"
    assert material_root_for_version(entry["version"]) == RESOURCES / "data-15.33"
    assert items_xml_for_version(entry["version"]) == RESOURCES / "data-15.33" / "items.xml"


def test_data_trees_are_valid_roots():
    from workspace_core.runtime import _valid_material_root

    for folder in ("data-15.30", "data-15.33"):
        assert _valid_material_root(RESOURCES / folder), folder


def test_version_manifests():
    for folder in ("materials", "data-15.30", "data-15.33"):
        manifest = json.loads((RESOURCES / folder / "VERSION.json").read_text(encoding="utf-8"))
        assert manifest.get("version"), folder
        assert manifest.get("label"), folder


def test_items_xml_per_version():
    assert items_xml_for_version("15.30") == RESOURCES / "data-15.30" / "items.xml"
    # 15.33 ya ampliado: la raíz manda sobre el vendor.
    assert items_xml_for_version("15.33.6ef2e8") == RESOURCES / "data-15.33" / "items.xml"
    assert items_xml_for_version("15.24.95dcf3") is None
    assert items_xml_for_version("nope") is None
    import re

    text = (RESOURCES / "data-15.30" / "items.xml").read_text(
        encoding="utf-8", errors="ignore")
    ids = {int(match.group(1)) for match in re.finditer(r'\bid="(\d+)"', text)}
    assert max(ids) >= 51978, "data-15.30"
    vendor_doc = parse_canary_items(
        RESOURCES / "data-15.33" / "items" / "items.xml")
    assert len(vendor_doc.entries) > 30000, "data-15.33"


def test_active_material_root_follows_default(monkeypatch):
    # Hermético: sin pack activo se usa la base, exista el pack que exista
    # en las Preferencias de la máquina.
    import workspace_core.asset_versions as versions

    monkeypatch.setattr(versions, "active_asset_version", lambda: None)
    clear_version_caches()
    root = active_material_root()
    assert root.is_dir()
    assert root.name == "materials"


def test_ai_version_context_mentions_active_pack():
    clear_version_caches()
    context = ai_version_context()
    info = active_asset_version()
    if info is None:
        assert context == ""
    else:
        assert context.startswith("[Active client:")
        assert "Use only item ids present in this pack." in context


def test_ai_proposal_carries_version_context():
    from workspace_core.interfaces import CoreOperationResult
    from workspace_core.services import AIService

    clear_version_caches()

    class _StubEngine:
        def __init__(self):
            self.prompts = []

        def propose_ai_changes(self, prompt):
            self.prompts.append(prompt)
            return CoreOperationResult(True, "ok")

        def get_item_type_catalog(self):
            return None

    engine = _StubEngine()
    service = AIService(engine)
    service.generate_proposal("build a house")
    assert len(engine.prompts) == 1
    prompt = engine.prompts[0]
    assert prompt.startswith("build a house")
    assert "[[RME_GOVERNANCE_CONTRACT]]" in prompt
    if active_asset_version() is not None:
        assert "[Active client:" in prompt


def test_blank_tileset_stale_id_fixed():
    text = (RESOURCES / "materials" / "tilesets" / "blank.xml").read_text(
        encoding="utf-8", errors="ignore"
    )
    assert 'id="336831"' not in text
    assert 'id="36831"' in text
