"""Version catalog scheme: v1.0.1-alpha -> v1.0.2-alpha -> ..."""
from __future__ import annotations

from scripts.build.release_version import VERSION_RE, recommend_next, recommendation_text


def test_bare_alpha_scheme():
    assert VERSION_RE.fullmatch("v1.0.1-alpha")
    assert VERSION_RE.fullmatch("v1.0.2-alpha")
    assert recommend_next("v1.0.1-alpha") == "v1.0.2-alpha"
    assert recommend_next("v1.0.2-alpha") == "v1.0.3-alpha"
    assert recommend_next("v1.0.9-beta") == "v1.0.10-beta"


def test_legacy_migration_to_catalog():
    assert recommend_next("v1.0.0-alpha.1") == "v1.0.0-alpha.2"
    assert recommend_next("v1.0.0-alpha.2") == "v1.0.1-alpha"
    assert recommend_next("v1.0.0") == "v1.0.1"
    text = recommendation_text("v1.0.0-alpha.2")
    assert "v1.0.1-alpha" in text


def test_updater_accepts_bare_alpha():
    from workspace_core.updater import _SEMVER, _version_key

    assert _SEMVER.fullmatch("v1.0.1-alpha")
    assert _SEMVER.fullmatch("v1.0.0-alpha.2")
    assert _version_key("v1.0.2-alpha") > _version_key("v1.0.1-alpha")
    assert _version_key("v1.0.1-alpha") > _version_key("v1.0.0-alpha.2")


def test_bump_script_syncs_updater_and_notes(tmp_path, monkeypatch):
    import re
    import scripts.build.bump_version as bump

    fake_updater = tmp_path / "updater.py"
    fake_updater.write_text('CURRENT_RELEASE = "v1.0.0-alpha.2"\n', encoding="utf-8")
    fake_notes = tmp_path / "ReleaseNotes.md"
    fake_notes.write_text(
        "**Version:** 1.0.0 Alpha 2 (`v1.0.0-alpha.2`)\n"
        "**Date:** 2026-09-30 (rev. 9 — x)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(bump, "UPDATER", fake_updater)
    monkeypatch.setattr(bump, "NOTES", fake_notes)
    monkeypatch.setattr(
        "sys.argv",
        ["bump_version.py", "v1.0.1-alpha", "--rev", "10", "--summary", "hybrid test"],
    )
    assert bump.main() == 0
    updater_text = fake_updater.read_text(encoding="utf-8")
    assert 'CURRENT_RELEASE = "v1.0.1-alpha"' in updater_text
    notes_text = fake_notes.read_text(encoding="utf-8")
    assert "`v1.0.1-alpha`" in notes_text
    assert re.search(r"rev\. 10", notes_text)
