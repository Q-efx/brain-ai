# Overseer fault-injection benchmark

Baseline: Brain AI main commit 4e922e67c2b2d3852c3a95bf1dd773534bc7d72f. Tested 2026-12-18.

## TL;DR

Overseeing a runaway specialist can save substantial **local time and synthetic generated output**. Supervising everything with additional model calls can also cost more than it saves. A cheap deterministic monitor is a promising first line of defense.

These tests execute the actual Brain AI asyncio region, resource budget, router parser, controller kill-tool dispatch and cancellation paths. All provider responses are scripted fault injections. Output is measured in synthetic token units (16 per emitted region chunk, 24 per mock router response and 40 per mock deep call). Local elapsed time is measured; provider-side time and billing are not. Neither an OpenAI nor Anthropic API key was configured. The watchdog is deliberately accelerated to 100 ms versus the production default of 6 seconds; the synthetic session deadline is 1.4 seconds. Do not extrapolate these percentages directly to actual inference.

## Results (medians of 3 runs)

| Case | No overseer output / ms | Guarded mock overseer output / ms | Experimental local guard output / ms |
| --- | ---: | ---: | ---: |
| Normal | 128 / 57.9 | 176 / 74.2 | 128 / 58.2 |
| Long productive | 576 / 258.5 | 672 / 285.0 | 576 / 261.5 |
| Runaway repetition | 1024 / 460.8 | 456 / 183.3 | 64 / 36.3 |
| Stalled after first chunk | 16 / 1402.0 | 192 / 293.9 | 16 / 283.3 |
| Recoverable pause | 192 / 637.6 | 360 / 655.2 | 192 / 639.1 |
| Intentional repetition | 512 / 232.5 | 608 / 256.4 | 512 / 231.9 |
| Slow initial reasoning | 128 / 558.7 | 272 / 575.8 | 128 / 558.9 |
| Repetition with progress | 512 / 231.3 | 608 / 255.8 | 512 / 234.1 |

- Runaway: guarded mock overseer saves 55.5% simulated output and 60.2% local elapsed time; local monitor saves 93.75% output and 92.1% time.
- Stall: both interventions save about 79–80% local time. The mock model overseer generates additional control output; the local monitor does not.
- Normal: model-based supervision adds 37.5% output and 28.1% local elapsed time. The local monitor adds no output and about 0.5% local elapsed time in this run.
- For an illustrative serial mix of *only* normal and repeating-runaway cases, the mock-model supervisor breaks even at roughly 7.8% runaway tasks for generated output units, or 5.5% for time, given the above artificial costs. This is not a measured real-world threshold.
- Current conservative reservation accounting charges all 1024 region units when final usage is missing. For the runaway, no overseer is charged 1024, the mock overseer 1176 (including control), and the local monitor 1024. Therefore **local cancellation does not prove a reduction in the internal charged budget or actual provider bill**. Retain the conservative accounting until trustworthy final usage is available; track observed output separately.

## Correctness and false positives

Each of the eight scenarios was run three times for each of four policies (96 fault-injection runs); plus one concurrent isolation test.

| Policy | True faulty streams stopped early (6) | False kills of productive streams (18) |
| --- | ---: | ---: |
| No overseer (still bounded by hard cap/deadline) | 0 | 0 |
| Naive mock overseer | 6 | 9 |
| Guarded mock overseer | 6 | 0 |
| Experimental local guard | 6 | 0 |

The naive detector wrongly kills intentionally repeated output, a recoverable pause and slow first output. The guarded tests supply explicit task contracts allowing these behaviors. This is not a validated general-purpose loop detector; real workloads may have unknown pauses, hidden reasoning, paraphrased loops or legitimate repeats. Treat missing progress as a request for review rather than proof of a fault unless a verified deadline or invariant permits cancellation.

For each early termination the real region stream context exited via cancellation; no new chunks appeared afterward, shared resource reservations were released, and available partial output was retained in the evidence ledger. A separate concurrent run killed the runaway at 64 units, discarded two queued tasks, and left a healthy specialist to complete all 576 units. No shared leases leaked.

## Proposed next architecture

1. Keep the existing hard global budget and per-call output limit as backstops.
2. Build a deterministic local progress monitor with structured task contracts, monotonic progress markers, repeated action/input hashes, deadlines, and heartbeat/no-progress counters. Use event-based waits so the guard adds no extra model tokens.
3. For ambiguous stalls or suspected semantic loops, request a targeted supervisor review rather than always polling a model. Require persistence of the same symptom; allow expected long thinking and legitimate repeated outputs.
4. Save partial evidence and provenance, and quarantine/reschedule still-needed queued tasks rather than silently dropping them. The current kill tool discards that mailbox; the test verifies the behavior, not a desired recovery policy.
5. For provider tests, record final usage when present, estimate observed streamed output independently, record cancellation-to-stream-close time, and measure provider-side cancellation/billing separately. Never assume unreported usage is zero. Compare equal-quality completion on single model vs adaptive runtime over repeated held-out tasks.

## Reproduce

Extract this directory into the repository from the baseline commit. Run from repository root:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 experiments/overseer/benchmark.py
PYTHONDONTWRITEBYTECODE=1 python3 experiments/overseer/local_watchdog.py
```

Requires Python >=3.11 and existing PyYAML import (Anthropic SDK is optionally stubbed by the existing lifecycle probe). No model API calls. The benchmark writes CSV logs; timing naturally varies. Existing 7 lifecycle checks and 17 adaptive runtime tests also passed without runtime changes. The local guard is a test-only candidate. No production runtime was changed.
