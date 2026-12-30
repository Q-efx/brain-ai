# brain-ai

## Management summary

Brain AI explores a practical question. When should an AI assistant handle a task
alone, call a stronger model, or ask several specialists to work together?

**Start with one worker and make its tools easy to use.** In our tests, a single
low-cost model was the cheapest option. Choosing one worker for each job was the
fastest. The full team solved just one more task than that approach.

- **For everyday work**, try GPT-6 Luna at low reasoning effort. In a separate
  test, raising effort to high cost 37% more for one extra success in 105 tasks.
- **For interactive assistants**, try a router that picks Luna or the stronger
  GPT-6.2 Sol. It solved 91 of 105 tasks in 3.42 seconds on average. The adaptive
  team solved 92 in 5.83 seconds and cost about 20% more than routing one worker.
- **For automation**, tell the model exactly which command it can use next.
  On 15 previously tested workflows, that change took Luna from 1 to 12 successes.

**What this means for deployment.** Test these choices on your own jobs before
paying for a team on every request. We used live model calls on constructed
tasks with scripted tools. These results come from a separate benchmark.
The [interactive runtime](#how-it-works) uses Anthropic models and has been
tested with simulated responses.

[Compare approaches](#one-worker-or-a-team) · [See the tool example](#why-tool-instructions-matter) · [Run locally](#install) · [Review the methods](experiments/mixroute/README.md)

## One worker or a team?

We gave each approach the same 105 new tasks, covering everyday requests,
coding, planning, documents, memory, tool use and misleading instructions.
A task counted as solved only if the answer passed all required checks.

| Approach | Solved out of 105 | Average time per task | Estimated cost vs. one Luna |
| --- | ---: | ---: | ---: |
| One Luna worker at low effort | 84 | 4.45 s | **1×** |
| Luna checks its own answer once | 88 | 8.82 s | 2× |
| Team of Luna workers | 87 | 12.12 s | 4× |
| Router picks one worker | 91 | **3.42 s** | 10× |
| Adaptive Brain AI | **92** | 5.83 s | 12× |

The router uses Jev 1.16 to choose Luna or Sol. Adaptive Brain AI can also
assign specialists and ask Sol to supervise. Compared with routing one worker,
the adaptive approach won five tasks, lost four and tied on 96. This sample
leaves the benefit of teamwork uncertain. The main comparison with Luna alone
also fell short of the study's statistical threshold (p = 0.096).

Costs use reported token usage at the study's list prices, including routing,
retries and supervision. They exclude independent grading. The approaches
could spend different amounts. Times include the wait for the delivered answer.
[Study design and scoring](experiments/mixroute/VALIDATION.md)

## Why tool instructions matter

A shipping tool said “Open parcel” but accepted only the command `parcel`.
Luna tried `open parcel` and `Open Parcel` and got stuck. When the tool
added `Next tool value = "parcel"`, Luna followed a shipment revision,
calculated the updated weight of 1,040 g and obtained the approval receipt.

We repeated all 15 workflows with fresh sessions, changing only whether each
successful step named the exact next command.

| Approach | Original instructions | Exact next command |
| --- | ---: | ---: |
| One Luna worker | 1/15 | 12/15 |
| Team of Luna workers | 5/15 | 11/15 |
| Router picks one worker | 7/15 | 15/15 |
| Adaptive Brain AI | 9/15 | 15/15 |

The router chose Sol on all 15 workflows with explicit commands. We designed
this follow-up after seeing the original failures, so the size of the gain
on new workflows is still an open question. [Tool experiment](experiments/mixroute/INTERFACE.md)

**Practical example.** An order assistant could return the next allowed
command alongside a human-readable message. Before reporting success, check
that the receipt matches the current order and revision. Keep a record of
completed steps so a second worker can pick up where the first stopped.

## How much reasoning effort helps?

In a separate run on the same 105 tasks, Luna solved **59 with effort off,
86 at low and 87 at high**. High took 1.24 seconds longer per task on average
than low. The model had the same output limit at each setting. The API reported
zero reasoning tokens for every call, so we can compare the requested settings
but cannot tell how much internal computation changed.

Fresh sessions can give different answers. That is why low effort scored 86
here and 84 in the earlier comparison. [Effort experiment](experiments/mixroute/EFFORT.md)

## How to check the results

Run the benchmark's offline tests from the repository root with Python 3.12.
They check the task definitions, scoring and routing logic without an API key.
Reproducing the model responses requires paid requests.

```bash
python -B -m unittest discover -s experiments/mixroute
```

<details>
<summary>Earlier experiments and runtime checks</summary>

- [Runtime implementation](experiments/ADAPTIVE_RUNTIME.md) covers the router,
  shared evidence, mailboxes, resource limits and a mocked SDK integration test.
- [Lifecycle checks and routing simulation](experiments/FINDINGS.md) cover
  interrupted workers and duplicate launches. The [simulation data](experiments/routing_results.csv)
  use assumed costs and timings.
- [Model pilot](experiments/openai_benchmark/README.md) shows cases where Luna
  gave a wrong answer with 99–100% confidence.
- [Loop protection](experiments/overseer/README.md) reduced synthetic runaway
  output by 93.75% in a scripted test. Provider billing was outside that test.
- [Decision middleware](experiments/decisions/README.md) and its
  [simulation](experiments/decisions/PERFORMANCE.md) explore when to ask a
  supervisor for help. In a separate [80-call routing study](experiments/decisions/LIVE_BENCHMARK.md),
  local checks preserved 16/16 correct routing decisions and reduced estimated
  cost by 23.1% compared with the same Luna and Sol policy without local checks.
- [Paired pilot](experiments/mixroute/PROTOCOL.md) describes the earlier
  comparisons under different spending and token limits.

```bash
python -B experiments/lifecycle_probe.py --strict
python -B experiments/adaptive_runtime_test.py
python -B experiments/sdk_transport_test.py
python experiments/routing_benchmark.py
```

See the [changelog](CHANGELOG.md) for the runtime's history.

</details>

## How it works

The interactive runtime calls its controller **Consciousness** and its
specialist workers **regions**. The controller reads incoming text or images
and watches each worker's output as it arrives. It can start, redirect or stop
workers mid-task. The CLI streams their responses and takes no external actions.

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
- **Stopping a region** closes the local HTTP stream and saves the end of its
  output and recent images. Provider-side cancellation and billing remain unmeasured.
- **Respawning with `carry_context: true`** seeds the new instance with that carryover
  plus the kill reason, so it continues rather than cold-starting.
- **The controller** reads new input, each region's status, shared evidence and
  the remaining budget. The fast router can delegate directly. The deep
  supervisor uses the tools below.
- Input, first output, completion and region events wake the controller.
  The `TICK_SECONDS` timer provides a backup.

### Supervisor tools

| Tool | Effect |
|------|--------|
| `spawn_part`   | Bring a region online with a task (optionally inheriting a killed predecessor's state). |
| `kill_part`    | Stop a region and save recent output and images for a restart. |
| `send_to_part` | Queue input in arrival order. Set `interrupt: true` to replace an active turn. |
| `focus`        | Give the selected region a larger token budget on its next turn. |
| `record_evidence` | Record an unverified hypothesis, supporting claim or contradiction with evidence references. |

## Files

| File | Purpose |
|------|---------|
| `orchestrator.py`         | Runs the controller, manages regions and streams their responses. |
| `consciousness.yaml`      | Controller models, routing, budget settings and tool definitions. |
| `runtime_support.py` | Budget reservations, bounded evidence ledger, verified route parsing and wake signals. |
| `scenario_bicameral.yaml` | **2 regions** — left (sequential/verbal/analytic) vs. right (holistic/spatial/affective). |
| `scenario_lobes.yaml`     | **4 regions** — frontal, parietal, temporal, occipital cortical lobes. |
| `scenario_faculties.yaml` | **6 regions** — vision, motor, speech, emotion, creativity, memory. The richest scenario for watching recruit/prune. |

A scenario defines the available regions (`parts`), per-region `defaults` (model,
effort, carryover budget, modalities), and points at a Consciousness config via
`consciousness_ref`.

## Install

Use Python 3.11 or newer for the interactive runtime. The benchmark tests use Python 3.12.

```bash
python -m pip install anthropic pyyaml
```

## Run

Set `ANTHROPIC_API_KEY` in your environment and check that your account has access
to the configured models. The interactive runtime makes billable API calls.

```bash
python orchestrator.py scenario_faculties.yaml
# or scenario_bicameral.yaml / scenario_lobes.yaml
# (defaults to scenario_faculties.yaml if omitted)
```

Try a text prompt or a local image, then enter `quit` to exit.

```
> a loud crash comes from the next room
> img:/path/to/photo.png a person waving at the door
> quit
```

Perception is fed to Consciousness, which routes it to regions and prints their
streamed output tagged by source:

- `[consciousness]` — Consciousness's own text (rare; it mostly emits tool calls)
- `[orchestrator]` — spawn/kill bookkeeping
- `[<region>]` — a region's live output (e.g. `[vision]`, `[left]`, `[frontal]`)

## Models

- The **fast router** defaults to `claude-haiku-4-5` and the **deep supervisor**
  to `claude-fable-5`. Set `router.enabled` to `false` for slow-only mode.
  A refusal ends that request. Live model availability is unverified.
- **Regions** use `claude-opus-4-8` at low effort by default. Focused regions get more tokens.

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

See [defaults and semantics](experiments/ADAPTIVE_RUNTIME.md) for session limits and router thresholds in `consciousness.yaml`.

Carryover budget (how much of a killed region survives) is per-scenario, under
`defaults.carryover` (`text_tail_chars`, `last_images`).

## Author's Thoughts

*The original motivation, written before the two-tier controller was implemented.*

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

