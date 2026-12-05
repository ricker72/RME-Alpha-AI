"""
core.agents — Real multi-agent pipeline for Agente RME.

All agents use real engines (no mocks, no fallbacks, no simulations).
"""

from .agent_registry import BaseAgent, AgentRegistry
from .architect_agent import ArchitectAgent
from .export_agent import ExportAgent
from .expansion_agent import ExpansionAgent
from .map_orchestrator import (
    MapBiomeOrchestrator,
    MapGenerationPlan,
    ModelLoad,
    ModelRole,
    BiomaTask,
    DesignArea,
    OrchestratorResult,
)
from .mapper_agent import MapperAgent
from .orchestrator_agent import OrchestratorAgent
from .playtest_agent import PlaytestAgent
from .qa_agent import QAAgent
from .quest_agent import QuestAgent
from .critic_agent import CriticAgent

__all__ = [
    "BaseAgent",
    "AgentRegistry",
    "ArchitectAgent",
    "ExportAgent",
    "ExpansionAgent",
    "MapBiomeOrchestrator",
    "MapGenerationPlan",
    "ModelLoad",
    "ModelRole",
    "BiomaTask",
    "DesignArea",
    "OrchestratorResult",
    "MapperAgent",
    "OrchestratorAgent",
    "PlaytestAgent",
    "QAAgent",
    "QuestAgent",
    "CriticAgent",
]
