# brain-ai

## TL;DR

- **Idea:** a brain-inspired multi-agent runtime where an overseer coordinates concurrent specialist agents, recruits deeper reasoning only when needed, and stops stalled or runaway work.
- **Implemented:** uncertainty-aware routing, a shared bounded evidence ledger, task mailboxes, a global resource budget, and event-driven supervision.
- **Best live result:** across 80 real OpenAI API calls on 16 synthetic scenarios, local gates + GPT-6 Luna JSON (reasoning disabled) + GPT-6.2 Sol fallback achieved **16/16 correct routing outcomes**, using **36.8% fewer tokens**, **32.3% less summed API latency**, and **23.1% lower estimated cost** than the ungated Luna + Sol router. [Live benchmark](experiments/decisions/LIVE_BENCHMARK.md)
- **Loop protection:** a local progress monitor cut synthetic runaway output by **93.75%** and elapsed time by **92.1%** in fault-injection tests. [Overseer benchmark](experiments/overseer/README.md)
- **Recommendation:** enforce local limits first, use a fast JSON router for routine decisions, and escalate uncertainty to a stronger model. The five-question Decisions API was faster per request but consumed more input tokens and escalated more often in this pilot.

These results are promising, not proof of production-wide savings: the live benchmark used synthetic traces, not full agent workloads; the OpenAI routing variants and local progress monitor remain experimental rather than integrated into the Anthropic runtime.

A small runtime that emulates a **mind as a society of agents**. One meta-reasoning
model plays **Consciousness**; a handful of specialized models play **brain regions**.
Consciousness never perceives, speaks, or acts itself — it reads a continuous stream
of perception plus the live output of every region, and decides where attention goes:
which regions to **spawn**, **kill**, **re-task**, or **focus**.

The regions run concurrently and asynchronously, each streaming from the Anthropic
Messages API. Their tokens land in per-region buffers *as they arrive*, so
Consciousness can judge and steer a region mid-thought instead of waiting for a
finished answer.

## Adaptive runtime

The experimental architecture is now implemented. A cheap uncertainty-aware
router delegates clear tasks to configured specialists, and escalates uncertain,
risky or invalid decisions to the deep supervisor. Regions share a **bounded
evidence ledger**, have FIFO **task mailboxes**, and operate inside a **global
resource budget**. Input, first output and completion wake the controller through
coalesced events; the six-second polling interval remains only a watchdog.

Verified offline: **7 previous lifecycle checks, 17 new runtime tests, and 1
actual Anthropic SDK integration test against a local mock transport all pass**.
No live provider calls from this runtime have been tested. See the separate OpenAI model pilot below.

See [implementation, defaults, tests and limitations](experiments/ADAPTIVE_RUNTIME.md).
The fast/slow simulation below is a hypothesis, not a measured improvement.

## Decisions middleware pilot (2026-12-18)

A typed choice/score/predicate decision layer is a candidate between the local watchdog and deep overseer. On 16 synthetic traces, a real Luna agent acting as a proxy classified 16/16 choices and 48/48 binary predicates correctly; score level matched 11/16. Twelve offline engineering tests passed, including the actual runtime kill bridge. In a separate 192-event replay, local gates plus Decisions reduced estimated billable-token volume by 15.8% and simulated local time by 29.4% versus the existing fast-JSON router under explicit latency and completion assumptions. Compared with always-deep supervision the reductions were 38.8% and 47.5%.

See [middleware prototype and test details](experiments/decisions/README.md) and [performance replay, CSV and sensitivity analysis](experiments/decisions/PERFORMANCE.md). The historical replay is simulated. A subsequent [80-call live OpenAI benchmark](experiments/decisions/LIVE_BENCHMARK.md) found that local gates + Luna JSON (reasoning none) + Sol fallback preserved 16/16 pilot labels while using 36.8% fewer provider-reported tokens, 32.3% less summed client latency and 23.1% lower estimated standard-rate cost than Luna JSON + Sol without those gates. Five-question Decisions had zero output tokens but more input tokens and escalations. The middleware is not yet a production runtime component.

## Overseer fault-injection benchmark (2026-12-18)

96 scripted tests exercised eight scenarios and four supervision strategies using the real runtime. On an artificial runaway stream, the guarded mock overseer reduced generated output by 55.5% and local elapsed time by 60.2%. The experimental local progress monitor reduced generated output by 93.75% and local time by 92.1%, without additional model output. In productive tasks, the naive overseer made false stops; explicit task contracts prevented those errors in the guarded cases. Cancelled requests still conservatively charge the full reservation when usage is unknown.

See [the full fault-injection findings, test scripts and CSV results](experiments/overseer/README.md). These are measured local timings with synthetic token units, not provider-side costs or latency. The local progress monitor is an experiment, not yet integrated into the runtime.

## OpenAI model pilot (2026-12-18)

Three OpenAI model agents answered the same 12 synthetic scenarios. Luna scored 7/12, while Sol and Astra each scored 12/12. The fast model expressed 99–100% confidence even on wrong answers. Replaying two independent router outputs through the real routing parser showed that the default confidence threshold did not catch any of those five errors. A mid-tier specialist with a deep supervisor is a candidate architecture, not a proven improvement over the single mid-tier model.

See [the benchmark, results and replay instructions](experiments/openai_benchmark/README.md). These are actual model-agent responses and offline replay, not live API calls from the runtime; cost and latency remain unmeasured.

## Experimental findings (2026-12-18)

This branch includes an initial test of the architecture and a candidate repair to the
agent lifecycle. The useful engineering question is whether dynamic attention and
specialist recruitment can improve the quality / cost / latency trade-off. This is
not evidence of consciousness or a measured improvement in Claude's reasoning.

### Lifecycle tests

Seven deterministic checks exercise the actual orchestrator with fake streaming
responses, without using an API key or making network requests.

| Lifecycle invariant | Original | This branch |
|---|---|---|
| A scheduled region is immediately visible as active | FAIL | PASS |
| Duplicate spawn cannot orphan the original stream | FAIL | PASS |
| Interrupted output is carried into the next request | FAIL | PASS |
| Focus affects the next request's token budget | PASS | PASS |
| Status board distinguishes new output from the previous turn | FAIL | PASS |
| Re-tasking closes the old fake stream | PASS | PASS |
| Kill / respawn retains recent context | PASS | PASS |

A duplicate spawn could previously leave an agent consuming resources without a
visible reference. Re-tasking could also lose the interrupted agent's partial
output from its model history. This branch fixes those cases, guards against stale
generation commits, and bounds the carryover buffer. Conversation history remains
unbounded.

### Fast / slow recruitment

A reproducible, seeded simulation of 100,000 hypothetical tasks compares always-on
specialists against adaptive escalation. **Quality, token and timing figures are
assumptions of the simulation, not live LLM measurements.**

| Strategy | Overall accuracy | Hard-task accuracy | Mean token units | Mean latency |
|---|---:|---:|---:|---:|
| Fast only | 79.93% | 34.67% | 500 | 0.40 s |
| Deep only | 96.38% | 90.06% | 3,200 | 2.40 s |
| Always recruit specialists | 97.63% | 95.05% | 5,600 | 2.80 s |
| Adaptive (90% sensitivity, 10% false alarms) | 93.81% | 89.24% | 2,188 | 1.24 s |
| Adaptive (96% sensitivity, 20% false alarms) | 94.94% | 92.69% | 2,696 | 1.50 s |

Under these assumptions, the first adaptive policy spends about **61% fewer token
units** and reduces average latency by **56%** compared with always recruiting
specialists, at the cost of 3.82 percentage points of overall accuracy. The higher
sensitivity policy misses fewer hard tasks but needs more compute. A real paired
LLM evaluation under the same token/time budgets is necessary before claiming
actual savings.

Another candidate improvement is event-driven supervision: under the original
six-second polling interval, a uniformly arriving change waits an average of
three seconds just for polling. A debounced event bus could eliminate much of
that wait, but would not shorten model inference itself.

The adaptive router, evidence ledger, mailboxes, resource budget and event-driven controller are now implemented on this branch. See the adaptive-runtime section above; the measured quality experiment remains open.

Run the offline experiments:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 experiments/lifecycle_probe.py --strict
python3 experiments/routing_benchmark.py
PYTHONDONTWRITEBYTECODE=1 python3 experiments/adaptive_runtime_test.py
PYTHONDONTWRITEBYTECODE=1 python3 experiments/sdk_transport_test.py
```

See [full findings and reproduction steps](experiments/FINDINGS.md),
[simulation results](experiments/routing_results.csv), and the [changelog](CHANGELOG.md).

## How it works

```
        stdin (perception: text + images)
                     |
                     v
            coalesced event bus <-------- first output / completion
                     |                                |
                     v                                |
           fast uncertainty-aware router              |
            | clear          | uncertain / risky     |
            |                v                        |
            |        deep supervisor                  |
            |                |                        |
            +--------> bounded mailboxes              |
                               |                      |
                               v                      |
                    concurrent brain regions ---------+
                               |
                 shared evidence ledger + budget
                               ^
                               |
                       both controllers read it
```

- **Each region is an `asyncio` task** streaming from the Messages API. Its output
  accumulates in a buffer that Consciousness can read at any moment.
- **"Killing" a region** cancels its task, which closes the local HTTP stream. Provider-side cancellation and billing are not yet measured. Before the object is dropped, a *carryover* is kept: the
  tail of its output and the last few images it was fed.
- **Respawning with `carry_context: true`** seeds the new instance with that carryover
  plus the kill reason, so it continues rather than cold-starting.
- **Consciousness is a tool-calling loop.** Each *tick* it receives (1) new perception
  drained from stdin and (2) a status board — the live tail and state of every region —
  along with the evidence ledger and shared budget. The fast router can delegate directly; the deep tool-calling supervisor uses the tools below.
- The controller wakes on perception, first output, completion or a region event; the `TICK_SECONDS` interval remains a watchdog.

### Supervisor tools

| Tool | Effect |
|------|--------|
| `spawn_part`   | Bring a region online with a task (optionally inheriting a killed predecessor's state). |
| `kill_part`    | Cancel a region's in-flight generation; retain its tail + recent images for respawn. |
| `send_to_part` | Queue new input FIFO; explicitly set `interrupt: true` to replace an active turn. |
| `focus`        | Declare where attention goes; the next focused turn has a larger token budget. |
| `record_evidence` | Record an unverified hypothesis, supporting claim or contradiction with evidence references. |

## Files

| File | Purpose |
|------|---------|
| `orchestrator.py`         | The runtime: region tasks, streaming, kill/carryover, the Consciousness tick loop. |
| `consciousness.yaml`      | Controller models, routing, budget settings and tool definitions. |
| `runtime_support.py` | Budget reservations, bounded evidence ledger, verified route parsing and wake signals. |
| `scenario_bicameral.yaml` | **2 regions** — left (sequential/verbal/analytic) vs. right (holistic/spatial/affective). |
| `scenario_lobes.yaml`     | **4 regions** — frontal, parietal, temporal, occipital cortical lobes. |
| `scenario_faculties.yaml` | **6 regions** — vision, motor, speech, emotion, creativity, memory. The richest scenario for watching recruit/prune. |

A scenario defines the available regions (`parts`), per-region `defaults` (model,
effort, carryover budget, modalities), and points at a Consciousness config via
`consciousness_ref`.

## Install

Python 3.11 or newer.

```bash
pip install anthropic pyyaml
export ANTHROPIC_API_KEY=sk-ant-...
```

## Run

```bash
python orchestrator.py scenario_faculties.yaml
# or scenario_bicameral.yaml / scenario_lobes.yaml
# (defaults to scenario_faculties.yaml if omitted)
```

Then type stimuli at the prompt:

```
> a loud crash comes from the next room
> img:/path/to/photo.png a person waving at the door   # send an image (+ optional caption)
> quit                                                  # exit
```

Perception is fed to Consciousness, which routes it to regions and prints their
streamed output tagged by source:

- `[consciousness]` — Consciousness's own text (rare; it mostly emits tool calls)
- `[orchestrator]` — spawn/kill bookkeeping
- `[<region>]` — a region's live output (e.g. `[vision]`, `[left]`, `[frontal]`)

## Models

- **Fast router** defaults to `claude-haiku-4-5`; the **deep supervisor** defaults to `claude-fable-5`. A refusal is terminal for that request, rather than automatically retried on another model. Set router.enabled to false for slow-only mode. Model availability has not been tested with live calls.
- **Regions** run on `claude-opus-4-8` at low effort — fast and cheap, since
  Consciousness is where the deliberation lives. Focused regions get more tokens.

Image-capable regions (marked `modalities: [text, image]`) can receive forwarded
perception images; text-only regions cannot.

## Tuning

Runtime knobs live at the top of `orchestrator.py`:

| Constant | Meaning |
|----------|---------|
| `PART_MAX_TOKENS` / `FOCUS_MAX_TOKENS` | Token budget for unfocused vs. focused regions. |
| `CONSCIOUSNESS_MAX_TOKENS` | Token limit per deep controller request, subject to the shared budget. |
| `STATUS_TAIL_CHARS` | How much of each region's output the status board shows. |
| `MAX_TOOL_ROUNDS_PER_TICK` | Max tool-call rounds Consciousness may take in one tick. |
| `TICK_SECONDS` | Watchdog cadence while regions are still generating. |

Session limits and router thresholds are configured in `consciousness.yaml`; see [defaults and semantics](experiments/ADAPTIVE_RUNTIME.md).

Carryover budget (how much of a killed region survives) is per-scenario, under
`defaults.carryover` (`text_tail_chars`, `last_images`).

## Author's Thoughts

The current design uses a single "overseer" Consciousness backed by a large, capable
model. That works — but I don't think it's the right way.

The right way, I suspect, is a *fast and dumb* overseer. Our own perception and
reaction aren't driven by real-time deep analysis; most of the loop is cheap,
approximate, and immediate. An overseer model should be the same: super fast, and
allowed to be pretty stupid. Its only job is to read the general gist of a situation.
Something scary moves into the camera — it doesn't need to be *understood*, it just
needs to be *noticed*. The fast overseer kills the current task and escalates directly
to a bigger, slower model.

That points at a two-tier architecture — fast thinking and slow thinking:

- **Fast tier:** fast perception (e.g. vision), fast overseer, fast reaction. This
  handles the common case in near real time.
- **Slow tier:** when something odd happens — a region stuck in a loop, an ambiguous
  or high-stakes situation the fast tier can't resolve — the fast overseer kills the
  current task and spins up a bigger model *with the carried-over context*, itself
  supervised by a bigger, slower overseer.

In practice this roughly doubles the number of models and agents: instead of 2, you
run 4 — two fast, two slow. The fast pair keeps the organism reactive; the slow pair
is recruited only when reactivity isn't enough. That escalation-on-surprise structure
feels closer to how minds actually allocate effort than a single always-deep overseer
does.

