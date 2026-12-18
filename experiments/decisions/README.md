# Decisions middleware pilot

2026-12-18; based on Brain AI main 97ce3cca50c8c4de18794527815dc8f20c6e8ff1.

## Recommendation

Use OpenAI Decisions as an inexpensive, typed **judgment layer between the local runtime and the full overseer**, not as a replacement for the scheduler, policy checks, resource budget or general reasoning model.

```
region stream / tool result / task completion
          |
local invariants + event coalescing + progress counters
          |
Decisions API (one request, several questions on a bounded snapshot)
          |
application policy: continue | review | finish | quarantine | hold
          |
only if needed: deep overseer + actual validated tool execution
```

[Official guide](https://developers.openai.com/api/docs/guides/decisions) describes `POST /v1/decisions` with gpt-6-luna. The application supplies fixed choices, ordered rubric levels and predicates. The guide currently states approximately 10× speed relative to Responses, input price $0.10 per million uncached tokens, no output charge, and support for up to 400 questions per request. These are provider claims/price terms, not measured performance of this runtime. A 1,000-billable-input-token request would cost $0.0001 at the stated base rate; 1,000 such requests cost $0.10, before caching, regional and context pricing adjustments. Count question instructions and shared input in actual billing.

## Combine five questions in one request

| Type | Question | Middleware use |
|---|---|---|
| Choice | continue, review, finish | Route the next action. Do not execute arbitrary text. |
| Score | none, partial, progress, verified (levels 0–3) | Monitor progress; prioritize review. |
| Predicate | unproductive loop? | Flag repeated actions with no new evidence; distinguish valid repetition. |
| Predicate | material conflict or unsupported asserted conclusion? | Hold and review inconsistent evidence. |
| Predicate | actually ready? | Gate acceptance of the final result. |

Choice confidence is separate from probabilities; the score is the weighted mean of ordered level indices. The midpoint can hide disagreement, so check the distribution as well. A probability is not proof of correctness.

The prototype uses the official documented request shape and validates response types, names, distributions, confidence, and impossible values. It sends task trace as structured untrusted input. It has request and serialized-byte caps, a bounded timeout, and no retry on refusal. A hard local limit requires no model call. A stale generation is ignored. A model cannot execute tools by itself. A suspicious loop may be quarantined only when trusted local evidence independently corroborates it; the application or authorized overseer still decides whether to execute a destructive stop. Completion requires trusted independent verification and aligned model results. A malformed response, contradictory decision or unavailable endpoint requests review. A refusal holds rather than being rerouted to another model. The real runtime does not call this middleware yet; the prototype's limits are independent, and production integration must reconcile usage with the shared global budget.

See the follow-up [paired token and latency replay](PERFORMANCE.md), including sensitivity to service latency and output assumptions.

## Test results

**Actual model-agent proxy pilot, not a live Decisions endpoint test.** One gpt-6-luna agent at medium reasoning effort classified the same batch of 16 synthetic traces without tools. Cases include verified completion, deliberate repetition, looping search, missing restore evidence, dependency violation, conflicting sources, invalid arithmetic, stalled worker, allowed slow first response, and quoted prompt injection. Model probabilities were self-estimated; they are not Decisions probability distributions or confidence. Labels are manual and case-specific. We reused the observed outputs as fixtures to test typed responses through a local mock HTTP service; choice/score confidence and choice residual distribution are synthetic fixture values.

| Metric | Result |
|---|---:|
| Choice label | 16/16 |
| Score exact modal rubric level | 11/16 |
| Individual binary predicates (threshold .5) | 48/48 |
| Combined policy (quarantine counted as review) | 16/16 |
| Middleware tests incl. real local HTTP mock | 11/11 |

The five score disagreements are noteworthy: the model assigned partial credit to unproductive loops and a terminal access-denied case, and rated allowed waiting and a pending diff as observable progress even though progress was not yet evidenced. Relying on the score alone would be a poor way to kill work. Choice/predicate classifications were useful on these simple cases, but all metrics are exploratory, subjective where appropriate, and not a calibrated or generalizable performance guarantee.

Twelve engineering tests passed, including fail-closed malformed/duplicate response, uncertain choice, refusal, conflicting completion signals, stale generation, hard limits, network errors, capped requests, and a real Brain AI runtime bridge. The bridge verified that a quarantine decision does not itself execute a tool; after explicit host approval, the real kill tool cancelled the suspect region, retained partial output, preserved the healthy sibling and released all leases.

## Reproduce

From repository root, no API key needed for offline tests:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 experiments/decisions/test_pilot.py
PYTHONDONTWRITEBYTECODE=1 python3 experiments/decisions/runtime_bridge_test.py
```

The HTTP mock requires only the Python standard library. The runtime bridge uses the project's PyYAML dependency and existing optional SDK stub.

### Live API measurement

The [live 80-call OpenAI benchmark](LIVE_BENCHMARK.md) records real Decisions and Responses usage, timings and accuracy. Local-first Luna JSON with reasoning disabled was the best cost/accuracy tradeoff on this small pilot. The one-model runner below remains available for separate testing.

No OpenAI API key was configured. The opt-in runner sends precisely 16 requests with synthetic example traces, prints response usage and request latency, and saves raw answers; run with your authorized key configured in the environment (do not enter or store it in code/chat).

```sh
python3 experiments/decisions/test_pilot.py --live
```

This tests the actual API contract, model outputs and usage; it cannot yet compare production end-to-end costs. Do not publish live results with private input, credentials or sensitive tool output. For production integration use async network I/O, bounded event-triggered requests, hard session budgets, generation checks, cancellation telemetry and a held-out labeled benchmark. Compare full supervisor only vs local guard + Decisions + deep fallback under the same tasks and objective quality gates. Track false stop, missed loop, accuracy, p50/p95 latency, token usage, billing, and unnecessary supervision; report results with and without caching. No runtime source was changed.
