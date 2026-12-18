# Brain AI: initial experiments

For the follow-up implementation and verification, see [Adaptive runtime](ADAPTIVE_RUNTIME.md). This file records the first experiment's historical baseline. The subsequent [OpenAI model pilot](openai_benchmark/README.md) records real model-agent answers and offline router replay. The [overseer fault-injection benchmark](overseer/README.md) tests runaway/stalled streams and supervision overhead. The [Decisions middleware pilot](decisions/README.md) and [performance replay](decisions/PERFORMANCE.md) compare typed judgment with deep/fast routing. The [live 80-call benchmark](decisions/LIVE_BENCHMARK.md) supersedes simulated savings assumptions for the tested synthetic snapshots.

Based on Q-efx/brain-ai, commit d521cf8be440cba3b8a7f431fd958eeb35b482b7. Experimental branch; the lifecycle candidate is already applied to orchestrator.py. The main branch is not changed.

## TL;DR

The useful hypothesis is not that an AI becomes conscious. It is that a lightweight scheduler can allocate expensive reasoning only when it is needed, while a few specialists work concurrently. That trades computation, response time, and accuracy against one another. The model simulations below illustrate the trade-off; no Claude inference or real model-quality comparison was performed.

### 1. Tested the actual streaming lifecycle

`lifecycle_probe.py` imports the real orchestrator, using a local deterministic fake stream (no network, no API key). The original passed 3 of 7 invariants; the local candidate patch passed 7 of 7. These are engineering tests, not intelligence measurements.

| Invariant | Original | Candidate |
|---|---|---|
| A scheduled region is immediately visible as active | FAIL | PASS |
| Re-spawning an existing ID does not orphan a stream | FAIL | PASS |
| A canceled region's partial output is available in its next request | FAIL | PASS |
| Focus changes the next request's token budget | PASS | PASS |
| Status board separates old output from the new turn | FAIL | PASS |
| Canceling a stream closes the fake stream | PASS | PASS |
| Explicit kill/respawn carries the recent output forward | PASS | PASS |

A duplicate original spawn overwrote the only reference to the original task, so the first task could keep running and using tokens even though it had disappeared from the board. A re-task canceled the stream and restarted generation, but the prior partial text was absent from the model's conversation. The patch rejects duplicate live IDs, marks pending tasks active, carries interrupted text explicitly, separates the current turn from the legacy tail, and uses generation IDs to prevent obsolete output from committing to a replacement. It also bounds the carryover buffer. Conversation history remains unbounded.

This still does not inject inputs into an active model HTTP request. Re-tasking cancels and reissues the request. The fake cancels locally; provider-side cancellation latency or billing was not measured.

### 2. Simulated fast/slow recruitment

`routing_benchmark.py` evaluates 100,000 seeded hypothetical tasks (75% easy / 25% hard) using common paired draws. Fast-only, deep-only, always specialist team, and different adaptive routing thresholds see the same synthetic population. Assumptions are at the top of the file, including quality and token/time budgets. These are NOT empirical model quality, latency, or cost figures.

| Strategy | Accuracy | Hard-task accuracy | Mean token units | Mean latency |
|---|---:|---:|---:|---:|
| Fast only | 79.93% | 34.67% | 500 | 0.40 s |
| Deep only | 96.38% | 90.06% | 3200 | 2.40 s |
| Always specialist team | 97.63% | 95.05% | 5600 | 2.80 s |
| Adaptive (90% sensitivity, 10% false alarm) | 93.81% | 89.24% | 2188 | 1.24 s |
| Adaptive (96% sensitivity, 20% false alarm) | 94.94% | 92.69% | 2696 | 1.50 s |

Under these assumptions the 90%-sensitivity router spends about 61% fewer token units and cuts mean latency about 56% compared with the always-on specialist team, but loses 3.82 percentage points of accuracy overall and 5.81 points on hard tasks. Compared with the deep single model, it spends about 32% fewer tokens with lower accuracy. The higher sensitivity policy is closer on hard cases but pays more for unnecessary escalation. P95 latency is also recorded in the CSV; an escalated request includes the initial fast pass and may be slower than going directly deep.

The cost benefit depends heavily on the easy-task fraction, router calibration, and actual outcome correlation. Specialist roles do not necessarily imply independent or more accurate predictions if the same model shares the same blind spots.

### 3. Oversight latency

The existing main loop waits up to six seconds when monitoring active regions, and cannot dispatch new perceptions while awaiting a supervisor response. In a toy model where a change occurs uniformly between polls, the polling-only mean detection delay is 3.0s and P95 is 5.7s. An assumed 100ms event-dispatch debounce cuts that queueing delay; it does not cut model inference duration. Use coalesced events on first output, completion, externally observed changes, or a watchdog deadline rather than a new expensive supervisor call for every token.

### 4. What I would implement next

- A small permission-free event router: explicit priorities, a debounced status bus, a bounded mailbox per region. Default to queueing new stimulus; interrupt only on a documented high-priority condition. Never infer that arbitrary generated text is an emergency command.
- Make the cheap supervisor return a typed decision (route, uncertainty, rationale), and reserve expensive specialist recruitment for hard/ambiguous tasks. Hard-coded safety gates should escalate high-risk actions regardless of the model's confidence. A provider refusal is not an invitation to bypass it with another model.
- A shared evidence ledger: distinct hypotheses, source, confidence, disagreement, and a final answer. Preserve structured facts across restart instead of relying exclusively on the final 1000 characters; stale or incorrect partial output is not necessarily a useful memory.
- Keep a hard cap on concurrent regions, requests, time and input/output tokens. The existing per-turn budget is not a global budget. Add event trace IDs and cancellation telemetry. Final answer metrics should use the visible speech/output channel, not all intermediate region text.
- A real, paired evaluation: use a held-out mix of easy fact retrieval, code/constraint puzzles, ambiguous multi-evidence tasks and interruptions. Run single fast, single deep, fixed multi-agent fanout and adaptive recruitment under equal model and budget constraints. Measure objectively graded correctness, p50/p95 latency, total billed input/output tokens, cancellations, false escalation, missed escalations and consistency after interruptions. Report uncertainty across repeated runs. This is the experiment needed to establish an actual benefit.

## Reproduce

On the experimental branch, run the seven strict lifecycle checks and deterministic routing simulation:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 experiments/lifecycle_probe.py --strict
python3 experiments/routing_benchmark.py
```

To reproduce the baseline without modifying your checkout, use the original orchestrator from commit d521cf8be440cba3b8a7f431fd958eeb35b482b7 in a temporary directory:

```sh
baseline=$(mktemp -d)
mkdir -p "$baseline/experiments"
git show d521cf8be440cba3b8a7f431fd958eeb35b482b7:orchestrator.py > "$baseline/orchestrator.py"
cp experiments/lifecycle_probe.py "$baseline/experiments/"
PYTHONDONTWRITEBYTECODE=1 python3 "$baseline/experiments/lifecycle_probe.py"
```

Expected baseline: 4 FAIL, 3 PASS; candidate: 7 PASS. The patch file is retained for review or applying the candidate to a separate copy of the original commit; do not apply it again to this branch.

The fake client requires the project's existing PyYAML import, but stubs the Anthropic SDK if absent. No credentials or paid API calls are needed.
