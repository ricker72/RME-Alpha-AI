from __future__ import annotations

from generation_governance import DegradationGuard, HumanPattern, QualityScore, ReproducibilityManifest, stable_seed


def test_human_pattern_rejects_unapproved_copy():
    pattern = HumanPattern("demo", "town", "balanced", "organic", "medium", "balanced", "soft", "rooms", "copy:map.otbm")
    assert "direct map copying is forbidden" in pattern.validate()


def test_manifest_is_reproducible():
    a = ReproducibilityManifest(stable_seed("x"), "x", "planner-1", "qwen", (), (), ("1,2,7",), ())
    b = ReproducibilityManifest(stable_seed("x"), "x", "planner-1", "qwen", (), (), ("1,2,7",), ())
    assert a.fingerprint() == b.fingerprint()


def test_quality_score_never_auto_approves_blockers():
    score = QualityScore(100, 100, 100, 100, 100, 100, 100, 0, ("validation blocker",))
    assert not score.can_approve


def test_degradation_guard_rejects_out_of_scope_and_loss():
    guard = DegradationGuard({"town", "temple"}, {"town", "temple", "road"})
    errors = guard.validate_changes({"town", "road", "unknown"})
    assert any("outside requested scope" in item for item in errors)
    assert any("existing structures" in item for item in errors)
