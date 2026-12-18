# OpenAI model pilot — 2026-12-18

Baseline: Brain AI main commit `4e922e67c2b2d3852c3a95bf1dd773534bc7d72f`.

## TL;DR

Three actual OpenAI models completed the same twelve synthetic scenarios in independent, tool-free, medium-reasoning agent runs. The models were selected using the environment's model labels, not public API model IDs.

| Model | Correct | Mean stated confidence |
|---|---:|---:|
| gpt-6-luna | 7/12 | 99.4% |
| gpt-6.2-sol | 12/12 | 99.9% |
| gpt-6.2-astra | 12/12 | 100% |

Luna missed five numerical/planning tasks despite expressing 99–100% confidence. For example, it gave 232 successful requests while its own arithmetic explanation was 204+24. Its scheduling answer was internally inconsistent and violated a dependency. Sol and Astra correctly solved all twelve cases.

## Routing

Two additional independent agent runs acted only as routers, using a close adaptation of Brain AI's router instructions with five generic specialist categories. Recorded router JSON was passed through the actual `runtime_support.parse_route` at three confidence thresholds.

| Router | Threshold | Escalations | Counterfactual Luna specialist + Astra supervisor | Counterfactual Sol specialist + Astra supervisor |
|---|---:|---:|---:|---:|
| Luna | .85 (current default) | 2/12 | 7/12 | 12/12 |
| Sol | .85 | 4/12 | 7/12 | 12/12 |
| Luna | .99 | 5/12 | 9/12 | 12/12 |
| Sol | .99 | 5/12 | 7/12 | 12/12 |
| Luna/Sol | 1.00 | 12/12 | 12/12 | 12/12 |

Both routers escalated the release decision with missing exploit evidence and conflicting source-lineage evidence at .85. Sol also escalated the corrected incident timestamp and unverified backup restoration. Neither router escalated any of the five questions Luna actually missed at .85. Merely raising the confidence threshold did not solve this efficiently.

The counterfactual selects the already recorded independent solver output according to the observed router decision; it does not reflect a new call with the routing instructions, shared ledger or conversation state. The percentages do not establish end-to-end accuracy, speed, cost, or improvement over a single model. Sol alone achieved the same 12/12 in this pilot. No measured latency/token billing data were available.

Six deterministic checks of numerical ground truth also ran, including the actual ResourceBudget reservation/reconciliation logic. After the first two requests, 460 output units remain; a request for 500 receives a partial lease of 460 under the current runtime behavior. The five Luna errors all fall into scenarios with computable checks.

## Practical next steps

- Candidate architecture: fast model for routing only, capable middle model for specialist reasoning, deep model for uncertain/high-risk cases.
- Add executable checks, not just model-stated confidence: arithmetic, graph dependencies, budget invariants, evidence lineage, and policy gates. Escalate when a check fails or evidence is contradictory or insufficient.
- Track solver verification independently of routing confidence. A router may be very confident about the correct specialist while that specialist still produces a wrong answer.
- Measure on a larger held-out suite: single fast, single mid, single deep, fixed team, and adaptive variants. Same tasks and bounded resources; record accuracy, tokens, latency, refusals, failure modes, and actual API costs.
- The current runtime calls Anthropic Messages, and no OpenAI API key was configured in this environment. These are real model responses and offline replay of runtime routing, not a live OpenAI-backed run of orchestrator.py. To do the latter, introduce an OpenAI provider adapter and run with separately configured authorized API access.

## Reproduce the offline replay

Extract these files into the matching repository paths. From the repository root:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 experiments/openai_benchmark/replay.py
```

No API key or third-party dependency is needed for replay. `observations.json` contains the exact scenario questions, normalized solver responses, manual pass/fail labels, confidence values, and observed router decisions. `prompts.md` records the instructions supplied to the model agents; `replay-results.txt` contains the actual Python output. Cases were supplied in one batch per agent, so case results are not independent samples. This is a small exploratory pilot, not a general model ranking.
