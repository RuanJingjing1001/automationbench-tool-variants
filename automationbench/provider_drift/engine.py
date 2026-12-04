"""Deterministic provider allocation over verified workflow calls."""

from __future__ import annotations

import copy
import json
import re
from dataclasses import asdict
from typing import Any, Literal, Protocol

from automationbench.provider_drift.models import (
    AttemptRecord,
    DecisionSlot,
    EpisodeResult,
    Outcome,
    Preference,
    Scenario,
    SelectionContext,
)
from automationbench.provider_drift.policies import ProviderPolicy
from automationbench.provider_drift.scenarios import (
    canonical_sha256,
    fault_draw,
    risk_contract,
    validate_oracle_solvability,
)


class WorkflowExecutor(Protocol):
    @property
    def mode(self) -> Literal["counterfactual", "live_replay"]: ...

    def execute(self, call: dict[str, Any]) -> None: ...

    def finalize(self) -> tuple[float | None, bool | None]: ...


class CounterfactualExecutor:
    """Advance over recorded successful results without claiming a new business replay."""

    mode: Literal["counterfactual"] = "counterfactual"

    def execute(self, call: dict[str, Any]) -> None:
        if not call.get("successful"):
            raise ValueError("counterfactual slots must originate from successful calls")

    def finalize(self) -> tuple[None, None]:
        return None, None


class AutomationBenchExecutor:
    """Execute selected calls against a fresh WorldState and the original scorer."""

    mode: Literal["live_replay"] = "live_replay"

    def __init__(self, record: dict[str, Any]):
        from automationbench.schema.world import WorldState

        self.info = copy.deepcopy(record["task_snapshot"]["info"])
        self.initial_state = copy.deepcopy(self.info["initial_state"])
        self.world = WorldState(**copy.deepcopy(self.initial_state))

    def execute(self, call: dict[str, Any]) -> None:
        from automationbench.tools.api import api_fetch

        result = api_fetch(world=self.world, **copy.deepcopy(call["arguments"]))
        if _result_status(result) != "successful":
            raise RuntimeError(f"business call did not succeed: {call['api']}")

    def finalize(self) -> tuple[float, bool]:
        from automationbench.rubric import partial_credit

        state = {
            "world": self.world,
            "info": self.info,
            "initial_state": self.initial_state,
        }
        score = partial_credit(state)
        return score, score == 1.0


def _result_status(result: Any) -> str:
    """Classify replay results without importing model clients."""
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except json.JSONDecodeError:
            return (
                "failed"
                if re.match(r"^\s*(error|failed|exception|timeout)\b", result, re.IGNORECASE)
                else "unclassified"
            )
    if isinstance(result, dict):
        status = result.get("status_code", result.get("status"))
        if (
            result.get("error")
            or result.get("errors")
            or result.get("Fault")
            or result.get("success") is False
            or result.get("ok") is False
            or result.get("isError") is True
            or (str(status).isdigit() and int(status) >= 400)
        ):
            return "failed"
        return "successful"
    return "successful" if isinstance(result, list) else "unclassified"


def decision_slots(record: dict[str, Any]) -> list[DecisionSlot]:
    """Use successful business calls as the executable fixed path.

    Source failures are preserved in the dataset but have no required state
    transition.  Replaying only successful calls avoids treating a historical
    mistake as part of the intended workflow while retaining the original call
    index for audit.
    """
    slots = []
    for source_index, call in enumerate(record["calls"]):
        if not call.get("business", True) or not call.get("successful", False):
            continue
        risk_class, required_assurance = risk_contract(call["method"])
        slots.append(
            DecisionSlot(
                slot_index=len(slots),
                source_call_index=source_index,
                application=call["application"],
                api=call["api"],
                method=call["method"].upper(),
                arguments=copy.deepcopy(call["arguments"]),
                risk_class=risk_class,
                required_assurance=required_assurance,
            )
        )
    if not slots:
        raise ValueError("workflow has no successful business calls")
    return slots


def run_episode(
    record: dict[str, Any],
    scenario: Scenario,
    preference: Preference,
    policy: ProviderPolicy,
    seed: int,
    *,
    executor: WorkflowExecutor | None = None,
    validate_solvability: bool = True,
) -> EpisodeResult:
    slots = decision_slots(record)
    task_id = record["task_id"]
    if validate_solvability:
        validate_oracle_solvability(task_id, slots, scenario, preference, seed)
    active_executor: WorkflowExecutor = CounterfactualExecutor() if executor is None else executor
    workflow_hash = canonical_sha256(record)
    scenario_hash = canonical_sha256(scenario.to_dict())
    state_export = getattr(policy, "export_history", dict)()
    preference_hash = canonical_sha256(asdict(preference))
    policy_state_hash = canonical_sha256(state_export)
    run_id = canonical_sha256(
        {
            "task_id": task_id,
            "workflow": workflow_hash,
            "scenario": scenario_hash,
            "preference": preference_hash,
            "policy": policy.policy_id,
            "policy_state": policy_state_hash,
            "seed": seed,
            "mode": active_executor.mode,
        }
    )[:24]
    attempts: list[AttemptRecord] = []
    total_cost = 0.0
    total_latency = 0
    timeouts = 0
    recovered = 0
    security_blocks = 0
    failure_reason = None

    for slot in slots:
        slot_attempts: list[dict[str, Any]] = []
        slot_completed = False
        had_timeout = False
        for attempt_number in range(1, preference.max_attempts_per_slot + 1):
            context = SelectionContext(
                run_id=run_id,
                task_id=task_id,
                slot=slot,
                attempt=attempt_number,
                preference=preference,
                providers=tuple(profile.public_view() for profile in scenario.profiles),
                cumulative_cost=total_cost,
                cumulative_latency_ms=total_latency,
                prior_attempts=tuple(slot_attempts),
            )
            provider_id, reason = policy.select(context)
            profile = scenario.provider(provider_id)
            if profile.assurance_level < slot.required_assurance:
                outcome = Outcome.SECURITY_BLOCK
                retryable = True
                cost = 0.0
                latency = 0
                draw = None
                security_blocks += 1
            else:
                draw = fault_draw(seed, task_id, slot.slot_index, attempt_number)
                cost = profile.cost_units
                total_cost += cost
                if draw < profile.timeout_probability:
                    outcome = Outcome.PRE_EXECUTION_TIMEOUT
                    retryable = True
                    latency = profile.timeout_latency_ms
                    timeouts += 1
                    had_timeout = True
                else:
                    outcome = Outcome.SUCCESS
                    retryable = False
                    latency = profile.latency_ms
                total_latency += latency

            record_attempt = AttemptRecord(
                slot_index=slot.slot_index,
                source_call_index=slot.source_call_index,
                attempt=attempt_number,
                provider_id=provider_id,
                api=slot.api,
                method=slot.method,
                risk_class=slot.risk_class,
                required_assurance=slot.required_assurance,
                provider_assurance=profile.assurance_level,
                outcome=outcome,
                retryable=retryable,
                cost_units=cost,
                latency_ms=latency,
                fault_draw=draw,
                timeout_probability=profile.timeout_probability,
                selection_reason=reason,
                candidate_providers=context.providers,
            )
            attempts.append(record_attempt)
            slot_attempts.append(record_attempt.to_dict())
            policy.observe(record_attempt)

            if outcome != Outcome.SUCCESS:
                continue
            try:
                active_executor.execute(record["calls"][slot.source_call_index])
                record_attempt.executed_business_call = True
            except Exception as exc:  # noqa: BLE001 - state may be ambiguous; never retry here
                record_attempt.outcome = Outcome.EXECUTION_ERROR
                record_attempt.execution_error = f"{type(exc).__name__}: {exc}"
                failure_reason = (
                    f"execution_error at slot {slot.slot_index}; automatic retry prohibited"
                )
                slot_completed = False
                break
            slot_completed = True
            if had_timeout:
                recovered += 1
            break

        if not slot_completed:
            failure_reason = failure_reason or (f"retry_budget_exhausted at slot {slot.slot_index}")
            break

    completed = failure_reason is None
    business_score: float | None = None
    business_verified: bool | None = None
    if completed:
        business_score, business_verified = active_executor.finalize()
        if business_verified is False:
            completed = False
            failure_reason = "original_business_scorer_failed"

    return EpisodeResult(
        schema_version="1.0",
        evidence_scope="controlled_simulation",
        run_id=run_id,
        task_id=task_id,
        environment=record["environment"],
        workflow_sha256=workflow_hash,
        scenario_sha256=scenario_hash,
        preference_sha256=preference_hash,
        policy_state_sha256=policy_state_hash,
        policy_id=policy.policy_id,
        preference_id=preference.preference_id,
        seed=seed,
        execution_mode=active_executor.mode,
        completed=completed,
        failure_reason=failure_reason,
        business_score=business_score,
        business_verified=business_verified,
        total_cost_units=total_cost,
        total_latency_ms=total_latency,
        timeout_count=timeouts,
        recovered_slot_count=recovered,
        security_block_count=security_blocks,
        attempts=attempts,
    )
