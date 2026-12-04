# Recorded development validation

This directory contains the compact, reproducible summary of the development run committed with the provider-drift environment. It is evidence that the execution and scorer path works; it is not a held-out research result.

```sh
uv run python -m automationbench.scripts.provider_drift_eval \
  --split dev --seeds 11 \
  --scenarios stable-v1 reliability-drift-v1 latency-drift-v1 \
  --preferences balanced-v1 --live-replay \
  --output-dir experiments/provider_drift_dev_live
```

- `config.json`: frozen run inputs and content hash.
- `summary.json` and `report.md`: grouped results.
- `calibration_history.json`: structured provider evidence learned on a disjoint calibration fault tape.

The command also generates `episodes.jsonl` and two files under `skills/` locally. They are intentionally not committed: the episode file expands complete workflow/API traces, while the source fixed-workflow release already provides the provenance needed to reproduce them.

The `test` split was not executed.
