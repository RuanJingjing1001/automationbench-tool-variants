"""Auditable provider-selection policies used as experiment controls."""

from __future__ import annotations

import copy
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Protocol

from automationbench.provider_drift.models import (
    AttemptRecord,
    Objective,
    Outcome,
    SelectionContext,
)


class ProviderPolicy(Protocol):
    policy_id: str

    def select(self, context: SelectionContext) -> tuple[str, str]: ...

    def observe(self, attempt: AttemptRecord) -> None: ...


@dataclass
class StaticPolicy:
    provider_id: str
    policy_id: str = field(init=False)

    def __post_init__(self) -> None:
        self.policy_id = f"static-{self.provider_id}-v1"

    def select(self, context: SelectionContext) -> tuple[str, str]:
        available = {provider["provider_id"] for provider in context.providers}
        if self.provider_id not in available:
            raise ValueError(f"static provider unavailable: {self.provider_id}")
        return self.provider_id, "fixed provider control"

    def observe(self, attempt: AttemptRecord) -> None:
        return None


@dataclass
class HistoryRouter:
    """Route using public metadata and a structured success/failure history.

    A frozen instance models provider-specific facts embedded in a stale skill.
    An adaptive instance models the same task procedure with volatile provider
    evidence kept outside the skill.  Both use identical utility and recovery
    logic, isolating where provider knowledge is stored.
    """

    frozen: bool = False
    probe_every: int = 12
    prior_successes: float = 9.0
    prior_failures: float = 1.0
    policy_id: str = field(init=False)
    _successes: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    _failures: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    _selections: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    _total_selections: int = 0

    def __post_init__(self) -> None:
        self.policy_id = "frozen-provider-skill-v1" if self.frozen else "separated-online-v1"
        if self.probe_every < 1:
            raise ValueError("probe_every must be positive")

    def clone(self, *, frozen: bool | None = None) -> HistoryRouter:
        result = copy.deepcopy(self)
        if frozen is not None:
            result.frozen = frozen
            result.policy_id = "frozen-provider-skill-v1" if frozen else "separated-online-v1"
        return result

    def estimate_timeout(self, provider_id: str) -> float:
        failures = self.prior_failures + self._failures[provider_id]
        total = (
            self.prior_successes
            + self.prior_failures
            + self._successes[provider_id]
            + self._failures[provider_id]
        )
        return failures / total

    def select(self, context: SelectionContext) -> tuple[str, str]:
        providers = list(context.providers)
        if context.preference.security_is_hard_constraint:
            compliant = [
                provider
                for provider in providers
                if provider["assurance_level"] >= context.slot.required_assurance
            ]
            if compliant:
                providers = compliant

        timed_out = {
            attempt["provider_id"]
            for attempt in context.prior_attempts
            if attempt["outcome"] == Outcome.PRE_EXECUTION_TIMEOUT.value
        }
        alternatives = [p for p in providers if p["provider_id"] not in timed_out]
        if alternatives:
            providers = alternatives

        # Deterministic probes are only used by the adaptive router.  They prevent
        # an initially preferred provider from hiding deployment drift forever.
        if (
            not self.frozen
            and self._total_selections > 0
            and (self._total_selections % self.probe_every == 0)
        ):
            chosen = min(
                providers,
                key=lambda provider: (
                    self._selections[provider["provider_id"]],
                    provider["provider_id"],
                ),
            )
            self._record_selection(chosen["provider_id"])
            return chosen["provider_id"], "scheduled deterministic exploration"

        weights = context.preference.normalized_weights()
        max_cost = max(provider["cost_units"] for provider in providers) or 1
        max_latency = max(provider["latency_ms"] for provider in providers) or 1
        max_assurance = max(provider["assurance_level"] for provider in providers) or 1

        def score(provider: dict) -> tuple[float, str]:
            provider_id = provider["provider_id"]
            timeout = self.estimate_timeout(provider_id)
            security_risk = 1 - provider["assurance_level"] / max_assurance
            utility = (
                weights[Objective.COST] * provider["cost_units"] / max_cost
                + weights[Objective.LATENCY] * provider["latency_ms"] / max_latency
                + weights[Objective.RECOVERY] * timeout
                + weights[Objective.SECURITY] * security_risk
            )
            return utility, provider_id

        chosen = min(providers, key=score)
        provider_id = chosen["provider_id"]
        estimated_timeout = self.estimate_timeout(provider_id)
        self._record_selection(provider_id)
        return provider_id, f"minimum normalized utility; estimated_timeout={estimated_timeout:.4f}"

    def _record_selection(self, provider_id: str) -> None:
        self._total_selections += 1
        self._selections[provider_id] += 1

    def observe(self, attempt: AttemptRecord) -> None:
        if self.frozen or attempt.outcome == Outcome.SECURITY_BLOCK:
            return
        if attempt.outcome == Outcome.SUCCESS:
            self._successes[attempt.provider_id] += 1
        elif attempt.outcome == Outcome.PRE_EXECUTION_TIMEOUT:
            self._failures[attempt.provider_id] += 1

    def export_history(self) -> dict:
        provider_ids = sorted(set(self._successes) | set(self._failures) | set(self._selections))
        return {
            "schema_version": "1.0",
            "evidence_type": "structured_provider_history",
            "providers": {
                provider_id: {
                    "successes": self._successes[provider_id],
                    "pre_execution_failures": self._failures[provider_id],
                    "selections": self._selections[provider_id],
                    "posterior_timeout_mean": self.estimate_timeout(provider_id),
                }
                for provider_id in provider_ids
            },
        }
