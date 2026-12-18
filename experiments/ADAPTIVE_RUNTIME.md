# Adaptive runtime implementation

This follow-up implements the proposed fast/slow scheduler and shared state on top of the original lifecycle repair.

## What runs now

- **Fast router:** a stateless, configurable Haiku call reads the current perception, status board, event reasons and evidence. It returns a small JSON decision. It may delegate to a configured region or observe an internal event. High-risk, low-confidence, invalid, unknown-region or mailbox-full decisions go to the deep supervisor. New input cannot be silently ignored. Disabling the router selects the original slow-supervisor style for comparison. Confidence is the router's self-report, not a calibrated probability. Provider errors/refusals are not automatically retried with another model.
- **Evidence ledger:** a bounded process-local record of perceptions, completed region outputs, interrupted output and supervisor claims. Each entry has a monotonic ID, source, kind, bounded text, optional confidence and explicit references. The supervisor can add hypotheses, support or contradictions, but can't fabricate a perception entry. Regions and controllers receive a recent ledger snapshot. IDs are local to the session; old entries may be evicted. A retained reference to an evicted item is not proof. Model-generated text is not verified evidence.
- **Mailboxes:** normal stimuli queue FIFO (four waiting messages per region by default). Full queues reject new messages audibly to the controller; no implicit overwriting. Explicit urgent interrupts cancel the current stream, retain partial output, then start a replacement after cancellation cleanup. Existing queued work remains FIFO; kill discards pending items and reports the count. One region ID is never duplicated.
- **Budget:** one manager limits requests, concurrently reserved output tokens, live region slots, simultaneous provider requests, prompt bytes and elapsed session time. A control slot remains reserved. Before API calls, the manager reserves output capacity and then charges reported output usage or conservatively the full reservation on unknown/canceled usage. Input token usage returned by the provider is reported where available; the enforceable input bound is serialized prompt bytes, **not an input-token or dollar cap**. Automatic SDK retries and server-side alternate-model fallback are disabled. The session stops/cancels local work on deadline.
- **Event-driven controller:** new input, the first visible output, completion, stream errors and resource events wake the controller; bursts are coalesced with a 75ms default debounce. A six-second watchdog still covers long-running regions. The loop serializes controller calls, so events arriving during inference are handled afterwards. No parallel controller race and no extra calls per streamed token. A new task is not necessarily cheaper; routing adds a model call, and on escalations it adds overhead.

## Configuration defaults

In `consciousness.yaml`:

| Setting | Default |
|---|---:|
| router.enabled / model | true / claude-haiku-4-5 |
| confidence threshold / router max output | 0.85 / 256 tokens |
| max live regions / concurrent requests | 4 / 6 |
| max requests per session | 100 |
| max reserved+charged output tokens | 128,000 |
| max serialized bytes per prompt / session | 2,000,000 / 12,000,000 bytes |
| wall-clock session deadline (including idle) | 600 seconds |
| evidence entries / characters per entry | 64 / 800 |
| per-region pending mailbox (scenario defaults.mailbox_limit) | 4 |

The scenario can override budget fields. Configure a higher region cap for the six-faculty scene while leaving room for control requests. Tune budget and routing for your workload.

## Verified

Tested on Python 3.12. All API responses were mocked, so no credentials, provider usage, or billed requests were necessary.

- 7 existing lifecycle invariants still pass (urgent interrupt is now explicit).
- 17 new component/integration tests pass, covering the fast and slow paths, bad/conflicting route decisions, refusal handling, ledger bounds and cross-region visibility, FIFO/full/kill behavior, urgent interruption/cancellation, global budget reservations, input byte and time limits, and event-driven wakeups on region output and completion well before the 10-second test watchdog.
- 1 real Anthropic SDK transport integration passes with SDK 2.22.0: the actual SDK serializes fast and slow Messages requests and parses the region SSE stream. All HTTP is intercepted by a local mock transport; this verifies the wire-shape integration, not provider availability, latency, quality or billing.

Run from repository root (Python 3.11+):

```sh
pip install anthropic pyyaml
PYTHONDONTWRITEBYTECODE=1 python3 experiments/lifecycle_probe.py --strict
PYTHONDONTWRITEBYTECODE=1 python3 experiments/adaptive_runtime_test.py
PYTHONDONTWRITEBYTECODE=1 python3 experiments/sdk_transport_test.py
```

The last test skips if the Anthropic SDK is unavailable. The others stub the SDK if absent. For a live session, set your own API key and run the original CLI. Model names are configurable; no live calls were made to validate the configured models.

## Remaining questions

This is a working orchestration implementation, not evidence that agent reasoning is better or more human-like. The original simulation remains hypothetical. A real matched-budget experiment measuring answer quality, total billed input/output tokens, cancellations and latency is still needed. Conversation histories are not compacted or persisted across sessions; the prompt-byte limits are a guardrail, not an automatic summarizer. Immediate upstream cancellation and total dollar spend are not guaranteed. The CLI outputs region text, not a formally adjudicated consensus, and it has no external action tools.
