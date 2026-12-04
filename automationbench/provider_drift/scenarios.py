"""Versioned controlled scenarios and deterministic fault tapes."""

from __future__ import annotations

import hashlib
import random
from collections.abc import Iterable

from automationbench.provider_drift.models import (
    DecisionSlot,
    Objective,
    Preference,
    ProviderProfile,
    RiskClass,
    Scenario,
)


def stable_scenario() -> Scenario:
    return Scenario(
        scenario_id="stable-v1",
        description="Original controlled cost/latency/reliability ordering.",
        profiles=(
            ProviderProfile("economy", 1, 300, 0.10, 1),
            ProviderProfile("fast", 2, 100, 0.10, 2),
            ProviderProfile("reliable", 2, 300, 0.01, 3),
        ),
    )


def reliability_drift_scenario() -> Scenario:
    return Scenario(
        scenario_id="reliability-drift-v1",
        description=(
            "Controlled deployment drift: the historically reliable provider degrades while "
            "the economy provider improves. Rates are experimental variables, not measurements."
        ),
        profiles=(
            ProviderProfile("economy", 1, 300, 0.01, 1),
            ProviderProfile("fast", 2, 100, 0.10, 2),
            ProviderProfile("reliable", 2, 300, 0.25, 3),
        ),
    )


def latency_drift_scenario() -> Scenario:
    return Scenario(
        scenario_id="latency-drift-v1",
        description="Controlled deployment drift that reverses the historical latency ordering.",
        profiles=(
            ProviderProfile("economy", 1, 100, 0.10, 1),
            ProviderProfile("fast", 2, 600, 0.10, 2),
            ProviderProfile("reliable", 2, 300, 0.01, 3),
        ),
    )


SCENARIOS = {
    scenario.scenario_id: scenario
    for scenario in (stable_scenario(), reliability_drift_scenario(), latency_drift_scenario())
}

PREFERENCES = {
    "balanced-v1": Preference(
        "balanced-v1",
        {
            Objective.COST: 0.25,
            Objective.LATENCY: 0.25,
            Objective.RECOVERY: 0.35,
            Objective.SECURITY: 0.15,
        },
    ),
    "cost-v1": Preference(
        "cost-v1",
        {
            Objective.COST: 0.70,
            Objective.LATENCY: 0.10,
            Objective.RECOVERY: 0.15,
            Objective.SECURITY: 0.05,
        },
    ),
    "latency-v1": Preference(
        "latency-v1",
        {
            Objective.COST: 0.10,
            Objective.LATENCY: 0.70,
            Objective.RECOVERY: 0.15,
            Objective.SECURITY: 0.05,
        },
    ),
    "recovery-v1": Preference(
        "recovery-v1",
        {
            Objective.COST: 0.10,
            Objective.LATENCY: 0.10,
            Objective.RECOVERY: 0.70,
            Objective.SECURITY: 0.10,
        },
    ),
    "security-v1": Preference(
        "security-v1",
        {
            Objective.COST: 0.05,
            Objective.LATENCY: 0.05,
            Objective.RECOVERY: 0.10,
            Objective.SECURITY: 0.80,
        },
    ),
}


def risk_contract(method: str) -> tuple[RiskClass, int]:
    """Map observable HTTP semantics to an explicit security constraint.

    This contract does not infer data sensitivity.  It only distinguishes reads,
    mutations, and destructive calls.  Domain-specific security experiments must
    replace it with reviewed annotations rather than silently guessing.
    """
    method = method.upper()
    if method in {"GET", "HEAD", "OPTIONS"}:
        return "read", 1
    if method == "DELETE":
        return "destructive", 3
    return "mutation", 2


def fault_draw(seed: int, task_id: str, slot_index: int, attempt: int) -> float:
    """Return a policy/provider-independent common random number."""
    key = f"provider-drift-v1:{seed}:{task_id}:{slot_index}:{attempt}"
    return random.Random(key).random()


def canonical_sha256(value: object) -> str:
    import json

    payload = json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def validate_oracle_solvability(
    task_id: str,
    slots: Iterable[DecisionSlot],
    scenario: Scenario,
    preference: Preference,
    seed: int,
) -> None:
    """Reject a tape if no compliant provider can complete a slot within the retry budget."""
    for slot in slots:
        solvable = False
        for attempt in range(1, preference.max_attempts_per_slot + 1):
            draw = fault_draw(seed, task_id, slot.slot_index, attempt)
            if any(
                profile.assurance_level >= slot.required_assurance
                and draw >= profile.timeout_probability
                for profile in scenario.profiles
            ):
                solvable = True
                break
        if not solvable:
            raise ValueError(
                f"unsolvable scenario tape for {task_id} slot={slot.slot_index} seed={seed}"
            )
