"""Run the fixed-workflow provider-drift feasibility protocol."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from automationbench.provider_drift.engine import AutomationBenchExecutor, run_episode
from automationbench.provider_drift.policies import HistoryRouter, StaticPolicy
from automationbench.provider_drift.report import aggregate, markdown_report
from automationbench.provider_drift.scenarios import (
    PREFERENCES,
    SCENARIOS,
    canonical_sha256,
    stable_scenario,
)
from automationbench.provider_drift.skills import build_monolithic_skill, build_procedure_skill

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = ROOT / "datasets/phase_one"
CALIBRATION_SEED_OFFSET = 1_000_000_000


def save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n")


def save_jsonl(path: Path, values: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(
            json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str) + "\n"
            for value in values
        )
    )


def load_records(split: str, limit: int | None = None) -> list[dict[str, Any]]:
    manifest = json.loads((DATA_ROOT / "manifest.json").read_text())
    rows = [
        row for row in manifest if row["environment"] == "automationbench" and row["split"] == split
    ]
    if limit is not None:
        rows = rows[:limit]
    records = []
    for row in rows:
        path = DATA_ROOT / row["payload"]
        record = json.loads(path.read_text())
        if canonical_sha256(record) != row["payload_sha256"]:
            raise ValueError(f"payload hash mismatch: {row['task_id']}")
        records.append(record)
    return records


def calibrate(records: list[dict[str, Any]], seeds: list[int]) -> HistoryRouter:
    router = HistoryRouter(frozen=False)
    scenario = stable_scenario()
    preference = PREFERENCES["balanced-v1"]
    for seed in seeds:
        calibration_seed = seed + CALIBRATION_SEED_OFFSET
        for record in records:
            run_episode(record, scenario, preference, router, calibration_seed)
    return router


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--allow-test", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--seeds", type=int, nargs="+", default=[11, 23, 47])
    parser.add_argument(
        "--scenarios", nargs="+", choices=sorted(SCENARIOS), default=sorted(SCENARIOS)
    )
    parser.add_argument(
        "--preferences", nargs="+", choices=sorted(PREFERENCES), default=["balanced-v1"]
    )
    parser.add_argument("--live-replay", action="store_true")
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.split == "test" and not args.allow_test:
        raise SystemExit("Refusing test split without --allow-test; freeze the protocol first.")
    if args.limit is not None and args.limit < 1:
        raise SystemExit("--limit must be positive")
    evaluation_records = load_records(args.split, args.limit)
    calibration_records = load_records("dev")
    if not evaluation_records:
        raise SystemExit("No AutomationBench workflows selected")

    # Provider history and skill construction are always restricted to dev.
    # Unlocking test changes only the evaluation records; it never trains on test.
    calibration = calibrate(calibration_records, args.seeds)
    procedure_skill = build_procedure_skill(calibration_records)
    monolithic_skill = build_monolithic_skill(procedure_skill, calibration.export_history())
    save_json(args.output_dir / "skills/provider_independent.json", procedure_skill)
    save_json(args.output_dir / "skills/monolithic_snapshot.json", monolithic_skill)
    save_json(args.output_dir / "calibration_history.json", calibration.export_history())

    episodes = []
    for scenario_id in args.scenarios:
        scenario = SCENARIOS[scenario_id]
        for preference_id in args.preferences:
            preference = PREFERENCES[preference_id]
            for seed in args.seeds:
                policies = [
                    calibration.clone(frozen=True),
                    calibration.clone(frozen=False),
                    StaticPolicy("economy"),
                    StaticPolicy("fast"),
                    StaticPolicy("reliable"),
                ]
                for policy in policies:
                    for record in evaluation_records:
                        executor = AutomationBenchExecutor(record) if args.live_replay else None
                        episode = run_episode(
                            record,
                            scenario,
                            preference,
                            policy,
                            seed,
                            executor=executor,
                        ).to_dict()
                        episode["scenario_id"] = scenario_id
                        episodes.append(episode)

    config = {
        "schema_version": "1.0",
        "evidence_scope": "controlled_simulation",
        "split": args.split,
        "workflow_count": len(evaluation_records),
        "task_ids": [record["task_id"] for record in evaluation_records],
        "calibration_split": "dev",
        "calibration_task_ids": [record["task_id"] for record in calibration_records],
        "seeds": args.seeds,
        "calibration_seeds": [seed + CALIBRATION_SEED_OFFSET for seed in args.seeds],
        "scenario_ids": args.scenarios,
        "preference_ids": args.preferences,
        "policies": sorted({episode["policy_id"] for episode in episodes}),
        "execution_mode": "live_replay" if args.live_replay else "counterfactual",
        "test_split_explicitly_unlocked": args.allow_test,
    }
    config["config_sha256"] = canonical_sha256(config)
    rows = aggregate(episodes)
    save_json(args.output_dir / "config.json", config)
    save_jsonl(args.output_dir / "episodes.jsonl", episodes)
    save_json(args.output_dir / "summary.json", rows)
    (args.output_dir / "report.md").write_text(markdown_report(config, rows))
    print(f"Wrote {len(episodes)} episodes to {args.output_dir}")


if __name__ == "__main__":
    main()
