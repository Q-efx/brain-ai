# Live OpenAI routing benchmark (2026-12-18)

## Takeaway

The previous mock timing/token result does **not** carry over to real requests. The best
cost/accuracy tradeoff for this small pilot was a deterministic local gate followed by
GPT-6 Luna Responses with reasoning effort `none`, escalating only when necessary to
GPT-6.2 Sol. The five-question Decisions endpoint was faster per request and generated
zero output tokens, but consumed many more input tokens and escalated too often at
the prototype's conservative confidence thresholds. Keep Decisions as an optional
classifier; do not make it the default overseer based on this evidence.

## Methods and comparability

- 16 fixed, synthetic, labeled snapshots from [pilot.json](pilot.json).
- 48 real API requests: each event once through `/v1/decisions` with GPT-6 Luna
  (choice, score, three predicates), once through GPT-6 Luna Responses (JSON schema,
  default reasoning effort), and once through GPT-6.2 Sol Responses (same schema,
  default effort).
- 32 additional real requests: same cases, condensed five-question Decisions request
  and GPT-6 Luna Responses with reasoning effort `none`.
- Randomized order in waves of four concurrent requests; wall-clock client round-trip
  durations, provider-reported input/output/reasoning usage. No cache reads or writes,
  no API retries, no private task data or tools. One extra Decisions smoke call is
  excluded from the paired results.
- Each architecture selects a subset of the independently measured calls per case.
  Thus token counts are sums of actual usage and times are serial sums of measured
  individual latencies, **not** separately measured end-to-end production runtime.
  A deep fallback receives the same original trace, not router output; the same
  measured deep response is reused across policies. Three trusted completions bypass
  all model calls; two known local loops skip the classifier and go directly to deep
  review. These are replayed trusted pilot flags, not inferred from worker text.
- A provider refusal is terminal for that request: hold, no fallback. A quarantine
  requests review, not an automatic kill. Verified completion is enforced locally.
- The benchmark uses compact standalone Responses prompts, not the deployed
  Anthropic runtime's full prompt construction or streaming worker cancellation.

## Baseline and follow-up results

| Architecture | Final labels correct | Calls (deep) | Input tokens | Output tokens | Total tokens | Serial sum | Estimated USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| Deep only, Sol | 15/16 | 16 (16) | 2,828 | 830 | 3,658 | 64.83 s | 0.013956 |
| Fast Luna JSON + deep | 16/16 | 25 (9) | 4,073 | 2,049 | 6,122 | 103.50 s | 0.008901 |
| Decisions + deep | 15/16 | 30 (14) | 16,117 | 737 | 16,854 | 101.61 s | 0.013680 |
| Local + Decisions + deep | 15/16 | 22 (11) | 11,324 | 615 | 11,939 | 77.76 s | 0.010986 |
| Local + Luna JSON + deep | 16/16 | 18 (7) | 2,947 | 1,358 | 4,305 | 78.11 s | 0.007061 |
| **Local + Luna JSON (none) + deep** | **16/16** | **18 (7)** | **2,947** | **922** | **3,869** | **70.04 s** | **0.006843** |
| Local + compact Decisions + deep | 14/16 | 22 (11) | 9,934 | 607 | 10,541 | 76.15 s | 0.010761 |

Compared with fast Luna JSON + deep, the best local-first variant reduced reported
total token volume by **36.8%**, serial latency sum by **32.3%**, and estimated
standard-price cost by **23.1%** on these traces, preserving 16/16 labels. Compared
with deep-only it used 5.8% more tokens and 8.0% more serial time, but cost 51.0%
less and achieved one more correct label. Compared with local-first Decisions it
used 67.6% fewer tokens, 9.9% less time and 37.7% lower estimated cost.

Pricing estimates use reported usage and [standard short-context rates](https://developers.openai.com/api/docs/pricing)
as of 2026-12-18: Luna Responses $0.10 input/$0.50 output; Sol $2/$10; [Decisions](https://developers.openai.com/api/docs/guides/decisions)
$0.10 input/$0 output per million tokens. No caching was reported. Real invoice,
regional pricing, credits and taxes are not verified. All 80 benchmark calls together
estimate $0.018154 before the excluded smoke call. This is classification cost,
not total agent execution cost.

### Individual call behavior

| Call type | Input tokens (16 calls) | Output tokens | Median | p95 (nearest rank) |
|---|---:|---:|---:|---:|
| Decisions original | 13,644 | 0 | 2.53 s | 4.47 s |
| Luna Responses default | 2,492 | 1,579 | 3.95 s | 6.78 s |
| Sol Responses default | 2,828 | 830 | 4.01 s | 5.72 s |
| Compact Decisions | 11,608 | 0 | 2.83 s | 4.98 s |
| Luna Responses none | 2,492 | 770 | 3.58 s | 6.42 s |

Original Decisions classified 13/16 raw choices, 12/16 score-level modes and 44/48
predicate labels; guarded standalone action was correct 9/16 (quarantines counted as
review). It correctly corroborated two local loops, but confidence and readiness
gates rejected all three verified-completion predictions. It confused deliberate
repetition in case 4 and failed case 14 (quoted injection plus otherwise normal
pending diff). Deep Sol also flagged case 14 for review; that is conservative, but
not the pilot's intended action. The compact Decisions variant had two explicit
refusals (cases 1 and 7), counted as errors in the standalone metrics (12/16 choices,
12/16 score modes, 31/48 predicates, 8/16 guarded routes). Case 1 is skipped
by the independent local verified-completion policy; case 7 remains held, not retried.
Reduced prompt volume did not preserve quality. Original and compact Decisions
were separate rounds, so their latency differences are not isolated causal effects.

The four-way concurrent test took 52.69 seconds for 48 calls and 32.73 seconds for
32 follow-up calls. Serial policy sums are not that wall clock, and p95 is unstable
on just 16 requests. The same small scenario set was used for both rounds; results
do not establish generalization, cost at large contexts, production concurrency
speedups, or actual cancellation savings. No production runtime was changed.

## Reproduce

From repository root, securely configure an authorized `OPENAI_API_KEY` in the
process environment (never commit it); these commands make paid requests:

```sh
python3 experiments/decisions/live_benchmark.py --workers 4
python3 experiments/decisions/live_optimization.py
```

Offline replay, with no key or model requests:
```sh
python3 experiments/decisions/test_live_benchmark.py
python3 experiments/decisions/test_pilot.py
python3 experiments/decisions/runtime_bridge_test.py
```

- [Baseline raw results and paired policies](live-benchmark-results.json)
- [Optimization raw results and paired policies](live-optimization-results.json)
- [Mock performance replay](PERFORMANCE.md) (historical estimates, not live)

Next: evaluate the local-first router on held-out tasks, longer evidence ledgers,
and real runaway/stall streams under global resource limits. Preserve verified
completion, generation checks, local deadlines, and refusal semantics before
considering runtime integration. This pilot does not measure canceled stream billing.
