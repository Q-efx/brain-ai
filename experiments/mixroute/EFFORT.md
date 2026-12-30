# Direct Luna at a fixed output allowance

The pilot varied the output cap and effort together. In validation, all 1,147 low-effort Luna calls in participant traces reported zero reasoning tokens. This exploratory follow-up checks whether requesting higher effort actually changes reported usage and success. Do not equate reported reasoning tokens with all internal computation.

## Design

Use the 105 previously observed validation jobs from version 2.0, including the original tool interface. No new distinct jobs are claimed. Evaluate fresh Luna sessions in randomized task blocks at seed 370411. Each block contains one direct session at each of none, low and high. Keep messages, public tool rules, 1,152-token per-call allowance, natural limits, evaluator and hidden checks fixed. All task-level turns are charged. Sessions within one task run in randomized order. No response is reused.

First request high on development case p-stock. If rejected with HTTP 400, try medium. If both are rejected, compare low and none only. Choose solely on endpoint acceptance. Record setup costs and outcomes separately. No development outcome enters the paired counts.

## Analysis

The primary comparison is higher minus low on strict completion. If no higher setting works, report only low minus none. Evaluate requested effort, reported reasoning token counts and missing fields separately. Inspect truncations and malformed replies. All failures count in the main result. Use a two-sided exact discordant-pair test at 0.05 and 3,000 task bootstrap draws. Other contrasts are exploratory. Team results from the earlier validation used separate sessions in another time window. They are descriptive historical comparators. No claim of matched realized compute or of hardware-level differences is warranted.

## Accounting and reproducibility

The run ceiling is USD 0.135 including grade calls, two independent model reviewers and any unmetered request reserves. See VALIDATION.md for rates and evaluation rules. This branch's benchmark.py calls effort.main. It uses Python 3.12 and the secure MIXROUTE_API_KEY environment value. Run offline tests with `python -B -m unittest discover -s experiments/mixroute`. The output directory includes results, usage traces, development probes, schedule, case definitions and two reviews. Run `python -B analysis_tasks.py` in the output directory to regenerate the standard comparison tables and chart without network access.
