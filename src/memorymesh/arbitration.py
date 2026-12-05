"""Deterministic arbitration.

Scores are transparent and reproducible. Nothing here calls an LLM. The engine
produces a *suggestion*; conflicts remain open unless a human resolves them or
auto-resolution is explicitly enabled in policy.
"""

from __future__ import annotations

import math
from typing import Any

from .clock import age_days
from .policy import defaults as policy_defaults

WEIGHTS: dict[str, dict[str, float]] = {
    "authority_then_recency": {
        "authority": 0.40,
        "recency": 0.25,
        "confidence": 0.20,
        "corroboration": 0.10,
        "specificity": 0.05,
    },
    "authority": {
        "authority": 0.45,
        "recency": 0.20,
        "confidence": 0.20,
        "corroboration": 0.10,
        "specificity": 0.05,
    },
    "recency": {
        "authority": 0.15,
        "recency": 0.45,
        "confidence": 0.20,
        "corroboration": 0.15,
        "specificity": 0.05,
    },
    "confidence": {
        "authority": 0.20,
        "recency": 0.15,
        "confidence": 0.45,
        "corroboration": 0.15,
        "specificity": 0.05,
    },
    "corroboration": {
        "authority": 0.20,
        "recency": 0.15,
        "confidence": 0.20,
        "corroboration": 0.40,
        "specificity": 0.05,
    },
    "specificity": {
        "authority": 0.15,
        "recency": 0.15,
        "confidence": 0.20,
        "corroboration": 0.10,
        "specificity": 0.40,
    },
    "manual": {
        "authority": 0.35,
        "recency": 0.20,
        "confidence": 0.25,
        "corroboration": 0.15,
        "specificity": 0.05,
    },
    "policy": {
        "authority": 0.30,
        "recency": 0.20,
        "confidence": 0.25,
        "corroboration": 0.20,
        "specificity": 0.05,
    },
}


def _weights(mode: str) -> dict[str, float]:
    return WEIGHTS.get(mode, WEIGHTS["policy"])


def recency_score(fact: dict[str, Any], predicate_config: dict[str, Any], policy: dict[str, Any]) -> float:
    half_lives = policy.get("half_life_days", {})
    half_life = half_lives.get(predicate_config.get("volatility", "evolving"))
    if not half_life:
        return 1.0
    anchor = fact.get("recorded_at") or fact.get("valid_from")
    age = age_days(anchor)
    return round(math.exp(-math.log(2) * age / float(half_life)), 6)


def score_fact(
    fact: dict[str, Any],
    predicate_config: dict[str, Any],
    policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    policy = policy or policy_defaults()
    mode = predicate_config.get("arbitration", "manual")
    weights = _weights(mode)
    evidence_count = int(fact.get("evidence_count") or 0)
    components = {
        "authority": float(fact.get("source_authority") or 0.0),
        "recency": recency_score(fact, predicate_config, policy),
        "confidence": float(fact.get("confidence") or 0.0),
        "corroboration": min(1.0, evidence_count / 3.0),
        "specificity": 1.0 if fact.get("scope_key") else 0.55,
    }
    total = sum(weights[name] * components[name] for name in weights)
    return {
        "fact_id": fact["fact_id"],
        "score": round(total, 4),
        "components": {name: round(value, 4) for name, value in components.items()},
        "weights": weights,
        "mode": mode,
        "evidence_count": evidence_count,
        "authority": components["authority"],
        "confidence": components["confidence"],
        "recorded_at": fact.get("recorded_at"),
        "valid_from": fact.get("valid_from"),
    }


def decide(
    facts: list[dict[str, Any]],
    predicate_config: dict[str, Any],
    policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a deterministic arbitration decision."""

    policy = policy or policy_defaults()
    viable = [f for f in facts if f.get("status") not in {"retracted", "superseded", "expired"}]
    scored = sorted(
        (score_fact(f, predicate_config, policy) for f in viable),
        key=lambda item: (item["score"], item["authority"], item["confidence"], item["fact_id"]),
        reverse=True,
    )
    if not scored:
        return {
            "winner_fact_id": None,
            "scores": [],
            "margin": None,
            "auto_resolve_ok": False,
            "reason": "No viable fact remains.",
            "mode": predicate_config.get("arbitration", "manual"),
        }

    top = scored[0]
    second = scored[1] if len(scored) > 1 else None
    margin = round(top["score"] - second["score"], 4) if second else 1.0
    mode = predicate_config.get("arbitration", "manual")
    min_score = float(policy.get("min_score", 0.55))
    min_margin = float(policy.get("min_margin", 0.15))
    human_margin = float(policy.get("human_margin", 0.25))

    trusted_pair = bool(
        second
        and top["authority"] >= 0.9
        and second["authority"] >= 0.9
        and margin < human_margin
    )

    auto_ok = (
        mode != "manual"
        and top["score"] >= min_score
        and margin >= min_margin
        and not trusted_pair
        and bool(policy.get("auto_resolve", False))
    )

    def _factor_summary() -> str:
        if not second:
            return "single viable contender"
        top_c = top.get("components") or {}
        sec_c = second.get("components") or {}
        leads: list[str] = []
        for name in ("authority", "confidence", "recency", "corroboration", "specificity"):
            tv = float(top_c.get(name, 0.0))
            sv = float(sec_c.get(name, 0.0))
            if tv - sv >= 0.05:
                leads.append(f"higher {name} ({tv:.2f} vs {sv:.2f})")
        if not leads:
            leads.append(
                f"authority {top_c.get('authority', 0.0):.2f} vs {sec_c.get('authority', 0.0):.2f}, "
                f"confidence {top_c.get('confidence', 0.0):.2f} vs {sec_c.get('confidence', 0.0):.2f}"
            )
        return ", ".join(leads)

    if mode == "manual":
        factors = _factor_summary()
        reason = (
            f"Policy for this predicate is manual ({factors}; score {top['score']:.3f}"
            + (f" vs {second['score']:.3f}" if second else "")
            + f", margin {margin:.3f}). Conflicts are not auto-resolved; human review required."
        )
        suggested = top["fact_id"]
    elif top["score"] < min_score:
        reason = (
            f"Top score {top['score']:.3f} is below the minimum {min_score:.2f}; "
            "keeping conflict open for human review."
        )
        suggested = None
    elif margin < min_margin:
        reason = (
            f"Margin {margin:.3f} is below the required {min_margin:.2f}; too close to call "
            "without human confirmation."
        )
        suggested = None
    elif trusted_pair:
        reason = "Both sources are highly trusted; a human must decide."
        suggested = None
    else:
        factors = _factor_summary()
        reason = (
            f"Recommended under {mode} policy ({factors}; score {top['score']:.3f}"
            + (f" vs {second['score']:.3f}" if second else "")
            + f", margin {margin:.3f}). Conflicts are not auto-resolved on score or confidence alone; "
            "human confirmation is required."
        )
        suggested = top["fact_id"]

    return {
        "winner_fact_id": suggested,
        "scores": scored,
        "margin": margin,
        "auto_resolve_ok": auto_ok,
        "reason": reason,
        "mode": mode,
    }
