"""Regresión de generación procedural de mapas.

Cubre dos fallos reproducidos en la Fase 1:
  BUG 1: plan_procedural_area con enabled_layers=None (default) iteraba sobre
         None y lanzaba TypeError (services.py pasaba None explícito).
  BUG 2: NullCoreEngine no define get_item_type_catalog y AIService.__init__
         lo exigía sin guard -> WorkspaceServices no construible en modo Null.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from procedural_map_generator import (  # noqa: E402
    DEFAULT_LAYER_ORDER,
    ProceduralParams,
)
from workspace_core.adapter import NullCoreEngine  # noqa: E402
from workspace_core.interfaces import CoreOperationResult  # noqa: E402
from workspace_core.services import AIService  # noqa: E402


def test_params_default_enabled_layers():
    assert ProceduralParams().enabled_layers == DEFAULT_LAYER_ORDER


def test_params_none_enabled_layers_normalizes():
    params = ProceduralParams(seed=1, bounds=(0, 0, 16, 16), enabled_layers=None)
    assert params.enabled_layers == DEFAULT_LAYER_ORDER


def test_ai_service_constructs_with_null_engine():
    service = AIService(NullCoreEngine())
    assert service is not None


def test_plan_procedural_area_default_args_returns_result():
    service = AIService(NullCoreEngine())
    result = service.plan_procedural_area(seed=1, bounds=(0, 0, 16, 16))
    assert isinstance(result, CoreOperationResult)
    if not result.ok:
        assert result.blocker is not None
        assert result.blocker.startswith("RME-PROC-")


def test_plan_procedural_area_invalid_layer_rejected():
    service = AIService(NullCoreEngine())
    result = service.plan_procedural_area(
        seed=1, bounds=(0, 0, 16, 16), enabled_layers=("bogus",)
    )
    assert not result.ok
    assert result.blocker == "RME-PROC-PARAMS"
