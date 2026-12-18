# Decisions middleware performance replay

Date: 2026-12-18. Baseline: main commit 97ce3cca50c8c4de18794527815dc8f20c6e8ff1.

## Results

**Follow-up:** [80 real OpenAI calls](LIVE_BENCHMARK.md) found much higher Decisions input overhead and more review escalation than assumed here. The following replay remains an offline historical result.

A paired 16-event workload, four policies, three repetitions each (192 event trials). The same pilot observations drive the route selection for both fast-router and Decisions comparisons; the baseline assumes correct deep-only answers. All policies preserved the expected route labels in replay (not an independent live model-quality benchmark).

The real Brain AI controller builds prompts and calls a scripted deep/fast provider; the Decisions middleware sends actual typed HTTP requests to a localhost mock. Token estimates use the generic o200k_base tokenizer on compact JSON request bodies (not actual Anthropic or Decisions billing). Deep/fast output units are assumed 256/96 per call. Decisions output is not charged according to the official guide, so the estimated billable-token-volume metric excludes its output; this metric is **not dollars or actual total generated tokens**. Latency uses deliberately injected service delays of 100 ms deep, 30 ms fast, and 10 ms Decisions plus measured local Python/HTTP overhead. Real service latency is unknown. No OpenAI or Anthropic live provider call was made.

| Policy | Deep calls | Fast/Decisions calls | Estimated billable token volume | Measured local simulated time |
|---|---:|---:|---:|---:|
| Always deep overseer | 16 | 0 | 23,960 | 1,626.2 ms |
| Current style fast JSON + deep | 7 | 16 fast | 17,422 | 1,208.7 ms |
| Decisions everywhere + deep | 7 | 16 decisions | 16,438 | 928.4 ms |
| Local gates + Decisions + deep | 7 | 11 decisions | 14,669 | 853.2 ms |

### Improvements

- Decisions everywhere vs always deep: 56.2% fewer deep calls, 31.4% lower estimated billable token volume, 42.9% lower simulated local time.
- Local gates + Decisions vs always deep: 56.2% fewer deep calls, 38.8% lower estimated billable token volume and 47.5% lower simulated time.
- Local gates + Decisions vs the current fast JSON architecture: 15.8% lower estimated billable token volume and 29.4% lower simulated time. Decisions everywhere alone saves only 5.6% estimated volume vs the JSON router, in part because five questions consume input tokens.
- Local gates skip three externally verified completions, and route two independently detected loops straight to the deep overseer. We do not assume those suspect processes can be killed without review; the deep call count remains seven, preserving the same route outcomes.

The full numbers in performance-runs.csv include input estimates, assumed output and serialized bytes. The local+Decisions variant sent 60,496 serialized input bytes vs 60,910 for fast JSON (0.7% fewer), so its apparent token advantage depends on output not being billed; it is not a reduction in transmitted data of 15.8%. Output assumptions and billing unit estimates are explicitly modeled; cross-provider dollar costs differ.

## Sensitivity: when middleware costs more

Ignoring local overhead, let D be the time of a deep call, F of a fast JSON call, and Q of a Decisions call. For this event mix:

- always deep: 16D
- fast router: 16F + 7D
- Decisions: 16Q + 7D
- local gates + Decisions: 11Q + 7D

At D=100 ms and F=30 ms, local+Decisions beats fast-only if Q < 43.6 ms and always-deep if Q < 81.8 ms. At Q=50 ms, local+Decisions would take 1,250 ms vs current router 1,180 ms, i.e. slower; at Q=100 ms even the deep-only baseline is faster. If JSON completions are very short (64 deep / 32 fast units), Decisions everywhere takes 15,094 estimated units vs 15,054 for fast JSON, a slight increase, while local prefiltering still helps (13,325 in this example).

General model: with fraction e of events escalating, an all-Decisions strategy helps deep-only in serial time only when Q/D < 1-e, plus allowance for local overhead. Gating a verified no-model completion reduces both calls and latency; deliberately avoid calling the Decisions API on every streamed token.

## Reproduce

From repository root (Python 3.11+):

```sh
python3 -m pip install tiktoken pyyaml
PYTHONDONTWRITEBYTECODE=1 python3 experiments/decisions/performance.py
```

The timing naturally varies. Existing Decisions engineering tests, bridge, 7 lifecycle invariants and 17 adaptive runtime tests were rerun successfully. The live endpoint runner in test_pilot.py still requires a separately configured authorized OpenAI API key. A live benchmark should run repeated paired tasks with equal correctness criteria, cost/usage metadata, p50/p95 latencies, real cancellation behavior and a held-out test set. Only then can actual provider savings be reported. No production runtime was changed.
