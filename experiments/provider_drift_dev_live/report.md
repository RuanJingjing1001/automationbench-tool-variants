# Provider-drift feasibility report

> Evidence scope: controlled simulation over replay-verified fixed workflows. The provider rates are experimental variables, not production measurements.

- Dataset split: `dev`
- Workflows: 6
- Seeds: 11
- Execution mode: `live_replay`
- Config SHA-256: `65e2d0321f2cbd3a878fb9ef4e5dbf6462b3796a0af6dd001192650e3317594b`

| Scenario | Preference | Policy | N | Completion | Mean cost | Mean latency | Timeouts | Recovered | Security blocks | Business replay pass |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| latency-drift-v1 | balanced-v1 | frozen-provider-skill-v1 | 6 | 1.000 | 23.67 | 3700.0 | 0.67 | 0.67 | 0.00 | 1.000 (6) |
| latency-drift-v1 | balanced-v1 | separated-online-v1 | 6 | 1.000 | 24.00 | 3766.7 | 0.67 | 0.67 | 0.00 | 1.000 (6) |
| latency-drift-v1 | balanced-v1 | static-economy-v1 | 6 | 0.000 | 9.17 | 1516.7 | 0.67 | 0.67 | 3.00 | n/a |
| latency-drift-v1 | balanced-v1 | static-fast-v1 | 6 | 1.000 | 35.00 | 11233.3 | 1.83 | 1.83 | 0.00 | 1.000 (6) |
| latency-drift-v1 | balanced-v1 | static-reliable-v1 | 6 | 1.000 | 32.00 | 5033.3 | 0.33 | 0.33 | 0.00 | 1.000 (6) |
| reliability-drift-v1 | balanced-v1 | frozen-provider-skill-v1 | 6 | 1.000 | 36.00 | 4166.7 | 2.33 | 1.83 | 0.00 | 1.000 (6) |
| reliability-drift-v1 | balanced-v1 | separated-online-v1 | 6 | 1.000 | 34.17 | 4133.3 | 2.17 | 1.67 | 0.00 | 1.000 (6) |
| reliability-drift-v1 | balanced-v1 | static-economy-v1 | 6 | 0.000 | 8.83 | 2883.3 | 0.33 | 0.33 | 3.00 | n/a |
| reliability-drift-v1 | balanced-v1 | static-fast-v1 | 6 | 1.000 | 35.00 | 3400.0 | 1.83 | 1.83 | 0.00 | 1.000 (6) |
| reliability-drift-v1 | balanced-v1 | static-reliable-v1 | 6 | 0.833 | 36.00 | 8550.0 | 4.50 | 3.33 | 0.00 | 1.000 (5) |
| stable-v1 | balanced-v1 | frozen-provider-skill-v1 | 6 | 1.000 | 35.00 | 3766.7 | 1.83 | 1.83 | 0.00 | 1.000 (6) |
| stable-v1 | balanced-v1 | separated-online-v1 | 6 | 1.000 | 33.67 | 4066.7 | 1.83 | 1.83 | 0.00 | 1.000 (6) |
| stable-v1 | balanced-v1 | static-economy-v1 | 6 | 0.000 | 9.17 | 3216.7 | 0.67 | 0.67 | 3.00 | n/a |
| stable-v1 | balanced-v1 | static-fast-v1 | 6 | 1.000 | 35.00 | 3400.0 | 1.83 | 1.83 | 0.00 | 1.000 (6) |
| stable-v1 | balanced-v1 | static-reliable-v1 | 6 | 1.000 | 32.00 | 5033.3 | 0.33 | 0.33 | 0.00 | 1.000 (6) |

## Interpretation boundary

Counterfactual mode validates allocation, deterministic failures, recovery and accounting but does not claim a fresh business execution. Live-replay mode runs the chosen successful calls against a new AutomationBench WorldState and reports the original scorer result. No result in this report measures a real provider.
