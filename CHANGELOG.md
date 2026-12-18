# Changelog

Changes to this project are documented here.

## [Unreleased] - Live OpenAI routing benchmark

- Added 80 real API calls across original and optimized routes, sanitized provider usage/timing records, paired policy replay, price estimates and offline regression tests.
- Local gates + Luna JSON with reasoning none + Sol achieved 16/16 pilot labels, 36.8% fewer reported tokens, 32.3% less summed client latency and 23.1% lower estimated cost than the ungated fast-JSON baseline.
- Decisions used more input tokens and escalated more often; compact prompts also produced two refusals. No production runtime changes. [Live findings](experiments/decisions/LIVE_BENCHMARK.md).

## [Unreleased] - Decisions middleware experiments

- Added choice, score and predicate prototype, 16-case model-agent pilot, mock HTTP transport, runtime kill bridge and live API runner.
- Added 192-event paired token/latency replay, recorded CSV results, and parameter sensitivity analysis.
- Twelve engineering tests passed; token counts and service latency are estimates/assumptions, not live provider measurements. No production runtime changed. See [findings](experiments/decisions/README.md).

## [Unreleased] - Overseer fault-injection benchmark

- Added 96 scripted runs across eight scenarios and four supervision policies, plus a concurrent cancellation isolation test.
- Compared mock model-overseer and deterministic local monitor overhead, false stops, synthetic output units and measured local time.
- Documented conservative cancellation accounting; no production runtime changes. See [findings and reproduction steps](experiments/overseer/README.md).

## [Unreleased] - OpenAI model pilot

- Added 12 benchmark scenarios, observed model responses and routing decisions, reproducible routing replay, and findings.
- Verified six deterministic quantitative checks, including the runtime's resource budget.
- No provider integration or runtime behavior changed. See [pilot limitations](experiments/openai_benchmark/README.md).

## [Unreleased] - Adaptive runtime

### Added

- Fast uncertainty-aware router with structured decisions and deep-controller escalation.
- Bounded shared evidence ledger with provenance, claims and explicit references.
- Per-region FIFO mailboxes with backpressure, explicit urgent interruption and kill cleanup.
- Shared output reservations, request/concurrency/region/time limits and serialized input-byte limits.
- Event-driven first-output/completion wakeups with a watchdog and debouncing.
- Runtime tests, offline SDK transport integration and configuration documentation.

### Changed

- Normal stimuli now queue rather than interrupt. Focus affects future calls.
- Provider SDK retries and alternate-model fallback are disabled; a refusal is terminal for that request.
- Graceful local shutdown closes active streams on session deadline.
- Python 3.11+ required for asynchronous deadlines.

### Verification

All 7 lifecycle invariants, 17 new runtime checks and 1 SDK transport integration passed offline. No live model APIs were called; actual billed cost, quality and latency remain unmeasured.

## Initial experiments (2026-12-18)

### Added

- Offline lifecycle regression probe with deterministic mock streams, requiring no model API calls.
- Seeded fast/slow recruitment simulation (100,000 synthetic tasks), CSV results and timing experiment.
- [Experimental findings](experiments/FINDINGS.md), baseline results, candidate results and reproduction commands.
- README summary of the findings and this changelog.

### Fixed

- Reject duplicate spawn requests for an existing region ID to avoid orphaning its active task.
- Mark newly scheduled regions as active before the event loop starts their tasks.
- Include interrupted partial text when re-tasking a region.
- Tag generations so obsolete streams cannot commit state after replacement or death.
- Keep the status board's current-turn output separate from the bounded carryover tail.
- Correct README descriptions of re-tasking and focus; remove an exactly duplicated README section.

### Verification

- Original orchestrator at `d521cf8`: 3 of 7 mocked lifecycle checks passed.
- Experimental candidate: all 7 checks passed, including after publishing the branch.
- Adaptive routing results are simulated assumptions only. Live model cost, accuracy, inference latency and provider-side cancellation have not yet been benchmarked.
- Fast/slow recruitment, event-driven supervision and global resource budgeting remain proposed experiments, not runtime features.
