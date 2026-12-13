from __future__ import annotations

import pytest

from map_generation_pipeline import DesignArea, HierarchicalMapPlan, validate_connectivity


def test_hierarchical_plan_requires_scope_and_style():
    plan = HierarchicalMapPlan("demo", "coast", "Venore", (DesignArea("harbor", "district", "100x100", "100,100,7"),), style_constraints="organic streets")
    prompt = plan.prompt()
    assert "Stages:" in prompt
    assert "official catalog/material/brush" in prompt


def test_incomplete_plan_fails_closed():
    plan = HierarchicalMapPlan("", "", "", (), style_constraints="")
    with pytest.raises(ValueError):
        plan.prompt()


def test_connectivity_reports_unreachable_area():
    report = validate_connectivity(("town", "temple", "dungeon"), (("town", "temple"),), "town")
    assert not report.ok
    assert report.unreachable == frozenset({"dungeon"})


def test_connectivity_passes_for_connected_plan():
    report = validate_connectivity(("town", "temple", "dungeon"), (("town", "temple"), ("temple", "dungeon")), "town")
    assert report.ok
