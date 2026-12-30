# Paired end-to-end benchmark

The tracked entry point on this branch runs the [fixed-output comparison](EFFORT.md).
It follows the [operation name comparison](INTERFACE.md) and [105-task validation](VALIDATION.md).
The [version 1 task study](PROTOCOL.md) documents the preceding pilot.
The original routing functions and tests remain available. The description below covers the earlier trace study only.

## Earlier study on 24 paired worker traces

Each of 12 pairs contains two different correct actions. The suite has eight examples each of **continue**, **review** and **finish**. Cases cover progress, conflicting evidence, stuck workers, quoted instructions, verification and strict numeric or time boundaries. The examples and reference judgments are synthetic. No production action runs.

## Design

The local control uses independent completion and repetition flags. It finishes verified work, sends corroborated unexpected loops to review, and otherwise continues. This is a deliberately optimistic simulation of a reliable verifier. The completion flag coincides with every finish label. Interpret any gain from local verification in that light.

Each live arm receives the same shuffled traces, one independent request per case. Only the trace goes into the evidence field. The model never sees the case ID, pair, expected label, local state or other answers. All live arms use the same action descriptions.

| Committed variant | Model | Question |
| --- | --- | --- |
| local | No network | How far do trusted signals alone get? |
| luna_json | GPT-6 Luna, reasoning off | How well does a compact JSON router work? |
| luna_choice | GPT-6 Luna Decisions | Does a single native choice suffice? |
| luna_five | GPT-6 Luna Decisions | What do a progress score and three predicates add? |
| gemini_five | Gemini Decision 2 | How well does another native decision model apply the same rubric? |
| gemini1_five | [Gemini Decision 1](https://mixroute.ai/models/gemini-decision-1/) | Do the same questions perform differently at the same list rates? |
| gemini_choice | Gemini Decision 2 | Can one choice reduce token usage while preserving accuracy? |
| jev_choice | [Jev 1.16](https://mixroute.ai/models/jev-1-16-0/) | Can one System One choice detect missed reviews at USD 0.042 per million input tokens? |
| jev_five | Jev 1.16 | Do the four additional questions improve the choice or the guarded result? |
| sol_json | GPT-6.2 Sol, low reasoning | Does a more expensive router resolve the close calls? |

Raw accuracy is the primary comparison. A complete pair requires both raw actions to match. For five-question variants, record the most probable progress level and the loop, conflict and readiness probabilities at a 0.5 classification threshold. The raw comparison includes refusals and malformed answers as misses. Neither can authorize completion.

Guarded actions apply the existing five-question middleware or, for a single action, require 0.8 confidence, independent evidence to finish and review of locally confirmed loops. A choice distribution must also put at least 0.8 probability on the selected action. Quarantine counts as review. Confidence values across protocols have different meanings. Guarded scores measure model and policy together.

Local-first results replay what would happen if verified completions and confirmed loops bypassed the model. The replay counts only requests that would be needed. Each live trial actually sends every case to preserve a paired comparison. One observation per case does not measure run-to-run variance.

## Reproduction

Python 3.12 and the standard library suffice. Run offline checks from the repository root.

```sh
python -B -m unittest discover -s experiments/mixroute
```

The fixed entry point is `experiments/mixroute/benchmark.py`. The branch selects its variant in `variant.json`. The default branch of this benchmark uses the local control. Live branches read `MIXROUTE_API_KEY` from the process environment and can incur charges. Never put a credential in the repository or a command line.

Each live run makes at most 24 serial HTTPS requests to api.mixroute.ai. Chat output is capped at 128 tokens for Luna and 384 for Sol. No retries or redirects. Transport errors or two malformed initial replies end the run without an aggregate. Output lines contain the configuration, sanitized results and summary. Request time includes a fresh connection. Missing token counts suppress the aggregate price estimate.

Estimated prices use published short-context input and output rates per million tokens, with no cache adjustments or account discounts. [Luna](https://mixroute.ai/models/gpt-6-luna/) costs USD 0.10 and 0.50, [Gemini Decision 2](https://mixroute.ai/models/gemini-decision-2/) USD 0.10 and 0.40, and [Sol](https://mixroute.ai/models/gpt-6-2-sol/) USD 2 and 10 respectively. The invoice may differ. Protocols follow the [OpenAI Decisions](https://mixroute.ai/docs/api-reference/endpoint/decisions), [Google Decisions](https://mixroute.ai/docs/api-reference/endpoint/google-decisions) and [Chat Completions](https://mixroute.ai/docs/api-reference/endpoint/chat-openai) references.
