# Does specifying the next operation remove the adaptive advantage?

## Design and decision

The previous comparison had eight more successes for adaptive Brain AI than direct Luna. Six net successes came from just 15 autonomous workflows. For example, an operation returned “Open parcel” but the valid action was “parcel”. Both architectures could get stuck on this ambiguity. This follow-up tests an interface change on all 15 of those known tasks. It is an exploratory diagnostic chosen after inspecting failures. Keep it separate from validation and from the three pilot resource regimes.

The original interface gives the same responses as the 105-task study. The explicit interface appends the exact allowed next tool name to each successful nonterminal operation. No tool definition, terminal answer, failure reply, scoring requirement, initial ticket or policy changes. Evidence available later in the workflow remains hidden until requested. Resolved command names are available to all participants including supervisors. Additional context and tool turns are charged normally.

Run eight fresh sessions per task in a randomized block, one for each combination of two interfaces and four policies. Shuffle blocks and cells with seed 453799. LowA uses one Luna worker at low reasoning, LowC uses the Luna team at low reasoning, E uses adaptive recruitment and Route chooses a single worker. See the accompanying VALIDATION.md for roles and scoring. Public model requests do not receive case IDs or grades. There is one attempt per policy and interface per task. Never pool these with earlier observations. All 120 trials share natural execution ceilings. A new USD 0.42 guard covers the diagnostic including independent reviews.

The primary statistic is the explicit minus original change in the strict success gap between E and LowA, paired by task. A negative change indicates that specifying tool names narrows the observed adaptive advantage. Report both component gaps to distinguish actual narrowing from a reversal or failed reproduction. Use 3,000 task bootstrap draws at seed 90811 for the change. Use complete eight-cell blocks for this estimate. Report within-policy interface shifts with paired exact two-sided sign tests, bootstrap intervals, elapsed time, token use and list cost. Other comparisons are exploratory. Failure to reproduce the original gap weakens a causal interpretation. Related templates, a single draw and 15 tasks limit precision. Reviewers receive aggregate metrics without a preferred conclusion.

## Reproduce

The entry point benchmark.py calls interface_test.main. Use Python 3.12 and the same securely provided MIXROUTE_API_KEY as the parent. Run offline tests with `python -B -m unittest discover -s experiments/mixroute`. The output directory includes schedule, receipts, scores and cost traces. Run `python -B analysis_tasks.py` in that directory to regenerate aggregates, interaction estimates and the chart offline.
