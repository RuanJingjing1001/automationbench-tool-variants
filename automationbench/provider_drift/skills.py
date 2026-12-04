"""Deterministic skill artifacts for the stable-vs-volatile knowledge ablation."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from automationbench.provider_drift.engine import decision_slots
from automationbench.provider_drift.scenarios import canonical_sha256

FORBIDDEN_VOLATILE_KEYS = {
    "provider_id",
    "providers",
    "successes",
    "pre_execution_failures",
    "selections",
    "posterior_timeout_mean",
    "cost_units",
    "latency_ms",
}


def build_procedure_skill(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Build provider-independent task procedure knowledge without model invention."""
    workflows = []
    for record in records:
        workflows.append(
            {
                "task_id": record["task_id"],
                "instruction": record["instruction"],
                "procedure": [
                    {
                        "step": slot.slot_index,
                        "application": slot.application,
                        "api": slot.api,
                        "method": slot.method,
                        "risk_class": slot.risk_class,
                        "required_assurance": slot.required_assurance,
                    }
                    for slot in decision_slots(record)
                ],
            }
        )
    artifact = {
        "schema_version": "1.0",
        "artifact_type": "provider_independent_procedure",
        "construction": "deterministic extraction from replay-verified workflows",
        "contains_model_generated_claims": False,
        "retry_contract": (
            "Retry or switch providers only after an explicit pre-execution failure. "
            "Stop on execution errors whose side effects are unknown."
        ),
        "workflows": workflows,
    }
    audit_provider_independence(artifact, provider_ids=("economy", "fast", "reliable"))
    return artifact


def build_monolithic_skill(
    procedure_skill: dict[str, Any], structured_history: dict[str, Any]
) -> dict[str, Any]:
    """Create the comparison artifact that embeds volatile provider facts."""
    return {
        "schema_version": "1.0",
        "artifact_type": "monolithic_procedure_and_provider_history",
        "construction": "deterministic composition; no LLM-generated evidence",
        "procedure": procedure_skill,
        "provider_history_snapshot": structured_history,
        "snapshot_sha256": canonical_sha256(structured_history),
    }


def audit_provider_independence(artifact: Any, provider_ids: Iterable[str]) -> None:
    provider_ids = tuple(provider_ids)

    def visit(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key in FORBIDDEN_VOLATILE_KEYS:
                    raise ValueError(f"volatile provider key in independent skill: {path}.{key}")
                visit(child, f"{path}.{key}")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{path}[{index}]")
        elif isinstance(value, str):
            lowered = value.lower()
            for provider_id in provider_ids:
                if provider_id.lower() in lowered:
                    raise ValueError(
                        f"provider identifier in independent skill: {path}: {provider_id}"
                    )

    visit(artifact, "$")
