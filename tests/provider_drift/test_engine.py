"""Provider-drift invariants: determinism, causality, safety, and real replay."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from automationbench.provider_drift.engine import AutomationBenchExecutor, run_episode
from automationbench.provider_drift.models import Objective, Preference, ProviderProfile, Scenario
from automationbench.provider_drift.policies import HistoryRouter, StaticPolicy
from automationbench.provider_drift.scenarios import PREFERENCES, stable_scenario
from automationbench.provider_drift.skills import (
    audit_provider_independence,
    build_monolithic_skill,
    build_procedure_skill,
)
from automationbench.scripts import provider_drift_eval

ROOT = Path(__file__).resolve().parents[2]


def minimal_record(method: str = "GET") -> dict:
    return {
        "environment": "automationbench",
        "task_id": "unit.task",
        "instruction": "Execute the verified operation.",
        "calls": [
            {
                "index": 0,
                "business": True,
                "successful": True,
                "application": "unit",
                "api": "unit.operation",
                "method": method,
                "arguments": {"method": method, "url": "https://unit.invalid/operation"},
                "result": {"success": True},
            }
        ],
    }


def test_episode_is_exactly_reproducible_with_fresh_policy():
    first = run_episode(
        minimal_record(), stable_scenario(), PREFERENCES["balanced-v1"], HistoryRouter(), 17
    ).to_dict()
    second = run_episode(
        minimal_record(), stable_scenario(), PREFERENCES["balanced-v1"], HistoryRouter(), 17
    ).to_dict()
    assert first == second


def test_common_random_number_is_provider_independent():
    fast = run_episode(
        minimal_record(), stable_scenario(), PREFERENCES["balanced-v1"], StaticPolicy("fast"), 3
    )
    reliable = run_episode(
        minimal_record(),
        stable_scenario(),
        PREFERENCES["balanced-v1"],
        StaticPolicy("reliable"),
        3,
    )
    assert fast.attempts[0].fault_draw == reliable.attempts[0].fault_draw


def test_mutation_security_block_happens_before_cost_or_execution():
    result = run_episode(
        minimal_record("POST"),
        stable_scenario(),
        PREFERENCES["security-v1"],
        StaticPolicy("economy"),
        5,
    )
    assert not result.completed
    assert result.security_block_count == PREFERENCES["security-v1"].max_attempts_per_slot
    assert result.total_cost_units == 0
    assert result.total_latency_ms == 0
    assert all(not attempt.executed_business_call for attempt in result.attempts)


def test_unsolvable_fault_tape_is_rejected_before_run():
    scenario = Scenario(
        "impossible-v1",
        (
            ProviderProfile("one", 1, 1, 1.0, 3),
            ProviderProfile("two", 1, 1, 1.0, 3),
        ),
        "Every provider always fails before execution.",
    )
    with pytest.raises(ValueError, match="unsolvable scenario tape"):
        run_episode(minimal_record(), scenario, PREFERENCES["balanced-v1"], StaticPolicy("one"), 1)


def test_execution_error_is_not_retried():
    class AmbiguousExecutor:
        mode = "live_replay"

        def execute(self, call):
            raise RuntimeError("connection dropped after request")

        def finalize(self):
            raise AssertionError("must not finalize")

    no_faults = Scenario(
        "no-faults-v1",
        (
            ProviderProfile("one", 1, 1, 0, 3),
            ProviderProfile("two", 1, 1, 0, 3),
        ),
        "No injected failures.",
    )
    result = run_episode(
        minimal_record(),
        no_faults,
        PREFERENCES["balanced-v1"],
        StaticPolicy("one"),
        1,
        executor=AmbiguousExecutor(),
    )
    assert len(result.attempts) == 1
    assert result.failure_reason == "execution_error at slot 0; automatic retry prohibited"


def test_provider_independent_skill_audit_and_monolithic_control():
    skill = build_procedure_skill([minimal_record()])
    encoded = json.dumps(skill)
    assert "economy" not in encoded and "posterior_timeout_mean" not in encoded
    monolithic = build_monolithic_skill(
        skill,
        {
            "evidence_type": "structured_provider_history",
            "providers": {"economy": {"posterior_timeout_mean": 0.1}},
        },
    )
    assert monolithic["provider_history_snapshot"]["providers"]
    with pytest.raises(ValueError, match="provider identifier"):
        audit_provider_independence({"note": "use economy"}, ("economy",))


def test_preference_requires_all_four_objectives():
    with pytest.raises(ValueError, match="missing objective"):
        Preference("bad", {Objective.COST: 1.0})


def test_calibration_and_evaluation_fault_tapes_do_not_overlap(monkeypatch):
    observed = []

    def capture(record, scenario, preference, policy, seed):
        observed.append(seed)

    monkeypatch.setattr(provider_drift_eval, "run_episode", capture)
    provider_drift_eval.calibrate([minimal_record()], [11, 23])
    assert observed == [
        11 + provider_drift_eval.CALIBRATION_SEED_OFFSET,
        23 + provider_drift_eval.CALIBRATION_SEED_OFFSET,
    ]


def test_live_replay_reaches_original_scorer():
    path = ROOT / "datasets/phase_one/automationbench/finance.airtable_expense_approval.json"
    record = json.loads(path.read_text())
    result = run_episode(
        record,
        stable_scenario(),
        PREFERENCES["balanced-v1"],
        StaticPolicy("reliable"),
        11,
        executor=AutomationBenchExecutor(record),
    )
    assert result.completed
    assert result.business_score == 1.0
    assert result.business_verified is True
