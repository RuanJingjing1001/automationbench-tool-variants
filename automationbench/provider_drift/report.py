"""Aggregation and transparent Markdown reporting for feasibility runs."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from statistics import mean
from typing import Any


def aggregate(episodes: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for episode in episodes:
        key = (episode["scenario_id"], episode["preference_id"], episode["policy_id"])
        groups[key].append(episode)
    rows = []
    for (scenario, preference, policy), values in sorted(groups.items()):
        business_evaluated = [v for v in values if v["business_verified"] is not None]
        rows.append(
            {
                "scenario_id": scenario,
                "preference_id": preference,
                "policy_id": policy,
                "episodes": len(values),
                "completion_rate": mean(v["completed"] for v in values),
                "mean_cost_units": mean(v["total_cost_units"] for v in values),
                "mean_latency_ms": mean(v["total_latency_ms"] for v in values),
                "mean_timeouts": mean(v["timeout_count"] for v in values),
                "mean_recovered_slots": mean(v["recovered_slot_count"] for v in values),
                "mean_security_blocks": mean(v["security_block_count"] for v in values),
                "business_replays": len(business_evaluated),
                "business_pass_rate": (
                    mean(v["business_verified"] for v in business_evaluated)
                    if business_evaluated
                    else None
                ),
            }
        )
    return rows


def markdown_report(config: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    lines = [
        "# Provider-drift feasibility report",
        "",
        (
            "> Evidence scope: controlled simulation over replay-verified fixed workflows. "
            "The provider rates are experimental variables, not production measurements."
        ),
        "",
        f"- Dataset split: `{config['split']}`",
        f"- Workflows: {config['workflow_count']}",
        f"- Seeds: {', '.join(map(str, config['seeds']))}",
        f"- Execution mode: `{config['execution_mode']}`",
        f"- Config SHA-256: `{config['config_sha256']}`",
        "",
        (
            "| Scenario | Preference | Policy | N | Completion | Mean cost | Mean latency | "
            "Timeouts | Recovered | Security blocks | Business replay pass |"
        ),
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        business = (
            "n/a"
            if row["business_pass_rate"] is None
            else f"{row['business_pass_rate']:.3f} ({row['business_replays']})"
        )
        lines.append(
            f"| {row['scenario_id']} | {row['preference_id']} | {row['policy_id']} | "
            f"{row['episodes']} | {row['completion_rate']:.3f} | "
            f"{row['mean_cost_units']:.2f} | {row['mean_latency_ms']:.1f} | "
            f"{row['mean_timeouts']:.2f} | {row['mean_recovered_slots']:.2f} | "
            f"{row['mean_security_blocks']:.2f} | {business} |"
        )
    lines.extend(
        [
            "",
            "## Interpretation boundary",
            "",
            (
                "Counterfactual mode validates allocation, deterministic failures, recovery and "
                "accounting but does not claim a fresh business execution. Live-replay mode runs "
                "the chosen successful calls against a new AutomationBench WorldState and reports "
                "the original scorer result. No result in this report measures a real provider."
            ),
            "",
        ]
    )
    return "\n".join(lines)
