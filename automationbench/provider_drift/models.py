"""Validated experiment contracts.

All quantities in this package are controlled experimental variables.  They are
not measurements of commercial providers.  The distinction is kept in every
serialized run artifact so simulated evidence cannot be reported as production
evidence by accident.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any, Literal


class Objective(StrEnum):
    COST = "cost"
    LATENCY = "latency"
    RECOVERY = "recovery"
    SECURITY = "security"


class Outcome(StrEnum):
    SUCCESS = "success"
    PRE_EXECUTION_TIMEOUT = "pre_execution_timeout"
    SECURITY_BLOCK = "security_block"
    EXECUTION_ERROR = "execution_error"


RiskClass = Literal["read", "mutation", "destructive"]


@dataclass(frozen=True)
class ProviderProfile:
    provider_id: str
    cost_units: float
    latency_ms: int
    timeout_probability: float
    assurance_level: int
    timeout_latency_ms: int = 1000
    declared_timeout_probability: float | None = None

    def __post_init__(self) -> None:
        if not self.provider_id or any(c.isspace() for c in self.provider_id):
            raise ValueError("provider_id must be a non-empty token")
        if self.cost_units < 0 or self.latency_ms < 0 or self.timeout_latency_ms < 0:
            raise ValueError("cost and latency must be non-negative")
        if not 0 <= self.timeout_probability <= 1:
            raise ValueError("timeout_probability must be in [0, 1]")
        if self.declared_timeout_probability is not None and not (
            0 <= self.declared_timeout_probability <= 1
        ):
            raise ValueError("declared_timeout_probability must be in [0, 1]")
        if self.assurance_level < 0:
            raise ValueError("assurance_level must be non-negative")

    def public_view(self) -> dict[str, Any]:
        """Return only information that a deployment-time router may observe."""
        result: dict[str, Any] = {
            "provider_id": self.provider_id,
            "cost_units": self.cost_units,
            "latency_ms": self.latency_ms,
            "timeout_latency_ms": self.timeout_latency_ms,
            "assurance_level": self.assurance_level,
        }
        if self.declared_timeout_probability is not None:
            result["declared_timeout_probability"] = self.declared_timeout_probability
        return result


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    profiles: tuple[ProviderProfile, ...]
    description: str
    controlled_variables: bool = True

    def __post_init__(self) -> None:
        if not self.controlled_variables:
            raise ValueError("provider_drift only accepts controlled-variable scenarios")
        ids = [p.provider_id for p in self.profiles]
        if len(ids) < 2 or len(ids) != len(set(ids)):
            raise ValueError("a scenario needs at least two uniquely named providers")

    def provider(self, provider_id: str) -> ProviderProfile:
        try:
            return next(p for p in self.profiles if p.provider_id == provider_id)
        except StopIteration as exc:
            raise KeyError(f"unknown provider: {provider_id}") from exc

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Preference:
    preference_id: str
    weights: dict[Objective, float]
    max_attempts_per_slot: int = 3
    security_is_hard_constraint: bool = True

    def __post_init__(self) -> None:
        missing = set(Objective) - set(self.weights)
        if missing:
            raise ValueError(f"missing objective weights: {sorted(missing)}")
        if any(value < 0 for value in self.weights.values()) or sum(self.weights.values()) <= 0:
            raise ValueError("objective weights must be non-negative and not all zero")
        if self.max_attempts_per_slot < 1:
            raise ValueError("max_attempts_per_slot must be positive")

    def normalized_weights(self) -> dict[Objective, float]:
        total = sum(self.weights.values())
        return {key: value / total for key, value in self.weights.items()}


@dataclass(frozen=True)
class DecisionSlot:
    slot_index: int
    source_call_index: int
    application: str
    api: str
    method: str
    arguments: dict[str, Any]
    risk_class: RiskClass
    required_assurance: int


@dataclass(frozen=True)
class SelectionContext:
    run_id: str
    task_id: str
    slot: DecisionSlot
    attempt: int
    preference: Preference
    providers: tuple[dict[str, Any], ...]
    cumulative_cost: float
    cumulative_latency_ms: int
    prior_attempts: tuple[dict[str, Any], ...] = ()


@dataclass
class AttemptRecord:
    slot_index: int
    source_call_index: int
    attempt: int
    provider_id: str
    api: str
    method: str
    risk_class: RiskClass
    required_assurance: int
    provider_assurance: int
    outcome: Outcome
    retryable: bool
    cost_units: float
    latency_ms: int
    fault_draw: float | None
    timeout_probability: float
    selection_reason: str
    candidate_providers: tuple[dict[str, Any], ...]
    executed_business_call: bool = False
    execution_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["outcome"] = self.outcome.value
        return result


@dataclass
class EpisodeResult:
    schema_version: str
    evidence_scope: Literal["controlled_simulation"]
    run_id: str
    task_id: str
    environment: str
    workflow_sha256: str
    scenario_sha256: str
    preference_sha256: str
    policy_state_sha256: str
    policy_id: str
    preference_id: str
    seed: int
    execution_mode: Literal["counterfactual", "live_replay"]
    completed: bool
    failure_reason: str | None
    business_score: float | None
    business_verified: bool | None
    total_cost_units: float
    total_latency_ms: int
    timeout_count: int
    recovered_slot_count: int
    security_block_count: int
    attempts: list[AttemptRecord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["attempts"] = [attempt.to_dict() for attempt in self.attempts]
        return result
