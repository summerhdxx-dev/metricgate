"""MetricGate — metric guardrails for LLM data agents.

Governed metric registry · execution gate · trust tiers · golden replay ·
permission ceilings. The LLM proposes; the gate disposes.
"""

from .ceiling import ALL, CeilingDecision, Principal, apply_ceiling
from .gate import Gate, Outcome, Policy, Refused, Resolved
from .registry import Registry, RegistryError
from .replay import ReplayReport, run_replay
from .spec import GoldenCase, MetricSpec, ParamSpec, Resolver, Trust

__version__ = "0.1.0"

__all__ = [
    "ALL",
    "CeilingDecision",
    "Gate",
    "GoldenCase",
    "MetricSpec",
    "Outcome",
    "ParamSpec",
    "Policy",
    "Principal",
    "Refused",
    "Registry",
    "RegistryError",
    "ReplayReport",
    "Resolved",
    "Resolver",
    "Trust",
    "apply_ceiling",
    "run_replay",
]
