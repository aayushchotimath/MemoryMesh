"""Predicate registry and arbitration policy loading."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .config import POLICIES_PATH

DEFAULT_POLICIES: dict[str, Any] = {
    "defaults": {
        "min_conflict_confidence": 0.30,
        "min_score": 0.55,
        "min_margin": 0.15,
        "human_margin": 0.25,
        "auto_resolve": False,
        "allow_llm": False,
        "half_life_days": {"stable": None, "evolving": 365, "volatile": 90},
    },
    "predicates": {
        "uses_runtime": {
            "cardinality": "one",
            "conflict_mode": "exclusive",
            "volatility": "evolving",
            "arbitration": "authority_then_recency",
            "description": "Runtime or language version used by a component",
        },
        "uses_cache": {
            "cardinality": "one",
            "conflict_mode": "exclusive",
            "volatility": "evolving",
            "arbitration": "authority_then_recency",
            "description": "Cache technology used by a component",
        },
        "uses_database": {
            "cardinality": "one",
            "conflict_mode": "exclusive",
            "volatility": "evolving",
            "arbitration": "authority_then_recency",
            "description": "Primary database used by a component",
        },
        "owned_by": {
            "cardinality": "one",
            "conflict_mode": "exclusive",
            "volatility": "evolving",
            "arbitration": "manual",
            "description": "Team or owner responsible for a component",
        },
        "status": {
            "cardinality": "one",
            "conflict_mode": "exclusive",
            "volatility": "volatile",
            "arbitration": "recency",
            "description": "Operational status",
        },
        "deployed_on": {
            "cardinality": "many",
            "conflict_mode": "multi",
            "volatility": "evolving",
            "arbitration": "authority",
            "description": "Deployment target",
        },
        "depends_on": {
            "cardinality": "many",
            "conflict_mode": "multi",
            "volatility": "evolving",
            "arbitration": "confidence",
            "description": "Dependency relationship",
        },
        "has_tag": {
            "cardinality": "many",
            "conflict_mode": "multi",
            "volatility": "stable",
            "arbitration": "confidence",
            "description": "Classification tag",
        },
        "calls": {
            "cardinality": "many",
            "conflict_mode": "none",
            "volatility": "stable",
            "arbitration": "confidence",
            "description": "Code call edge imported from Graphify",
        },
        "imports": {
            "cardinality": "many",
            "conflict_mode": "none",
            "volatility": "stable",
            "arbitration": "confidence",
            "description": "Code import edge imported from Graphify or AST",
        },
        "contains": {
            "cardinality": "many",
            "conflict_mode": "none",
            "volatility": "stable",
            "arbitration": "confidence",
            "description": "Repository, directory, or module containment edge",
        },
        "defines": {
            "cardinality": "many",
            "conflict_mode": "none",
            "volatility": "stable",
            "arbitration": "confidence",
            "description": "File or class defines a symbol, method, or endpoint",
        },
        "inherits": {
            "cardinality": "many",
            "conflict_mode": "none",
            "volatility": "stable",
            "arbitration": "confidence",
            "description": "Class or type inheritance relationship",
        },
        "implements": {
            "cardinality": "many",
            "conflict_mode": "none",
            "volatility": "stable",
            "arbitration": "confidence",
            "description": "Class or struct implements an interface or protocol",
        },
        "configured_by": {
            "cardinality": "many",
            "conflict_mode": "multi",
            "volatility": "evolving",
            "arbitration": "recency",
            "description": "Component configured by a config, manifest, workflow, or env file",
        },
        "documented_by": {
            "cardinality": "many",
            "conflict_mode": "multi",
            "volatility": "evolving",
            "arbitration": "confidence",
            "description": "Entity documented by a README, guide, or ADR",
        },
        "tested_by": {
            "cardinality": "many",
            "conflict_mode": "none",
            "volatility": "stable",
            "arbitration": "confidence",
            "description": "Module or symbol exercised by a test file or test case",
        },
        "modified_by": {
            "cardinality": "many",
            "conflict_mode": "none",
            "volatility": "evolving",
            "arbitration": "recency",
            "description": "File or symbol modified by a repository commit",
        },
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


@lru_cache(maxsize=8)
def load_policies(path: str | None = None) -> dict[str, Any]:
    policy_path = Path(path) if path else POLICIES_PATH
    if not policy_path.exists():
        return DEFAULT_POLICIES
    try:
        loaded = yaml.safe_load(policy_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return DEFAULT_POLICIES
    return _deep_merge(DEFAULT_POLICIES, loaded)


def defaults(policies: dict[str, Any] | None = None) -> dict[str, Any]:
    return (policies or load_policies()).get("defaults", DEFAULT_POLICIES["defaults"])


def predicate_config(predicate: str, policies: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return predicate settings; unknown predicates are conservative many/multi."""

    policies = policies or load_policies()
    known = policies.get("predicates", {})
    config = {
        "cardinality": "many",
        "conflict_mode": "multi",
        "volatility": "evolving",
        "arbitration": "manual",
        "description": "",
    }
    config.update(known.get(predicate, {}))
    return config


def all_predicates(policies: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    policies = policies or load_policies()
    return {name: predicate_config(name, policies) for name in policies.get("predicates", {})}
