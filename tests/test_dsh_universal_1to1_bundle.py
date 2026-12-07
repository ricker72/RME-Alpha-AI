"""Contract tests for the universal 1-to-1 DSH bundle.

The bundle ships a skill, not Python runtime code, so these tests protect the
DSH-facing contract that makes the skill discoverable: the package manifest,
the Cordis patch, and the Markdown skill format.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
BUNDLE = REPO_ROOT / "dsh-bundle-universal-1to1-skill"
PATCH = BUNDLE / "cordis.patch.yml"
SKILL = BUNDLE / "skills" / "universal-1to1-skill-builder-git-branch" / "SKILL.md"
LEGACY_JSONL = (
    BUNDLE / "skills" / "universal_1_to_1_skill_builder_git_branch.skill.jsonl"
)
PACKAGE_NAME = "@local/dsh-universal-1to1-skill"
SKILL_NAME = "universal-1to1-skill-builder-git-branch"
SKILL_FILESYSTEM_KEYS = {
    "providerName",
    "includeDefaultRoots",
    "dshHome",
    "agentsHome",
    "customSkillDirs",
    "watch",
    "watchUsePolling",
    "watchStabilityThresholdMs",
    "watchPollIntervalMs",
    "watchMaxProjects",
    "watchFollowSymlinks",
    "bundledSkillDir",
}


class CordisLoader(yaml.SafeLoader):
    """Safe loader that keeps Cordis `!!js` expressions as their source text."""


CordisLoader.add_constructor(
    "tag:yaml.org,2002:js",
    lambda loader, node: loader.construct_scalar(node),
)


def _load_patch() -> list:
    return yaml.load(PATCH.read_text(encoding="utf-8"), Loader=CordisLoader)


def _inserted_rows(documents: list) -> list[dict]:
    rows: list[dict] = []
    for document in documents:
        if not isinstance(document, dict):
            continue
        inserted = document.get("insert")
        if isinstance(inserted, list):
            rows.extend(row for row in inserted if isinstance(row, dict))
    return rows


def _walk_keys(value) -> set[str]:
    keys: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            keys.add(str(key))
            keys.update(_walk_keys(child))
    elif isinstance(value, list):
        for child in value:
            keys.update(_walk_keys(child))
    return keys


def test_package_manifest_declares_patch_and_skill_tree():
    manifest = json.loads((BUNDLE / "package.json").read_text(encoding="utf-8"))

    assert manifest["dsh"]["bundle"]["patch"] == "./cordis.patch.yml"
    assert "skills/**" in manifest["files"]
    assert not any(entry.endswith(".jsonl") for entry in manifest["files"])
    # The patch resolves its skill directory through this subpath export.
    assert manifest["exports"]["./package.json"] == "./package.json"


def test_patch_mounts_one_isolated_skill_provider():
    rows = _inserted_rows(_load_patch())

    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == "universal-1to1-skill-filesystem"
    assert row["name"] == "@deepseek-ai/dsh-skill-filesystem"

    config = row["config"]
    assert set(config) <= SKILL_FILESYSTEM_KEYS
    assert config["providerName"] == "universal-1to1"
    assert config["includeDefaultRoots"] is False
    assert isinstance(config["customSkillDirs"], list)
    assert len(config["customSkillDirs"]) == 1
    directory = config["customSkillDirs"][0]
    assert PACKAGE_NAME + "/package.json" in directory
    assert "'skills'" in directory
    assert "skillPaths" not in _walk_keys(rows)


def test_patch_does_not_replace_shipped_presets():
    rows = _inserted_rows(_load_patch())

    assert all(row["name"] != "@deepseek-ai/dsh-agent-preset" for row in rows)
    assert all(not str(row.get("id", "")).startswith("preset-") for row in rows)


def test_skill_markdown_is_discoverable_and_complete():
    text = SKILL.read_text(encoding="utf-8")

    assert text.startswith("---\n")
    header, body = text[4:].split("\n---\n", 1)
    frontmatter = yaml.safe_load(header)

    assert frontmatter["name"] == SKILL_NAME
    assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", frontmatter["name"])
    assert frontmatter["description"].strip()
    for marker in ("R1", "R2", "R3", "R4", "R5"):
        assert marker in body
    assert "main" in body and "master" in body


def test_legacy_jsonl_skill_is_removed():
    assert not LEGACY_JSONL.exists()
    assert not list((BUNDLE / "skills").rglob("*.jsonl"))
