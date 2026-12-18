# Changelog

Changes to this project are documented here.

## [Unreleased]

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
