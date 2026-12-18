"""Reproducible *simulation*, not a benchmark of any commercial LLM.
Models a triage controller deciding when to recruit slow specialists.
All correctness rates, latency and budgets below are explicit assumptions.
"""
import csv
import random
from statistics import mean
from pathlib import Path

N = 100_000
SEED = 82
HARD_FRACTION = .25
# cost units are hypothetical generated tokens per task, not billed tokens.
FAST, DEEP, TEAM = (500, .4), (3200, 2.4), (5600, 2.8)
# Probability of solving a task conditional on difficulty, under each strategy.
ACCURACY = {"fast": (.95, .35), "deep": (.985, .90), "team": (.985, .95)}
rng = random.Random(SEED)
tasks = [(rng.random() < HARD_FRACTION, rng.random(), rng.random()) for _ in range(N)]

def measure(name, policy, sensitivity=0., false_alarm=0.):
    records=[]
    for hard, route_draw, correctness_draw in tasks:
        escalates = policy == "adaptive" and route_draw < (sensitivity if hard else false_alarm)
        method = ("team" if escalates else "fast") if policy=="adaptive" else policy
        tokens, latency = {"fast":FAST,"deep":DEEP,"team":TEAM}[method]
        if escalates:
            tokens += FAST[0]; latency += FAST[1]
        ok = correctness_draw < ACCURACY[method][int(hard)]
        records.append((ok,hard,escalates,tokens,latency))
    hard_rows=[x for x in records if x[1]]
    return {"strategy":name,"escalation_pct":100*mean(x[2] for x in records),
            "correct_pct":100*mean(x[0] for x in records),"hard_correct_pct":100*mean(x[0] for x in hard_rows),
            "hard_missed_pct":100*mean(not x[2] for x in hard_rows) if policy=="adaptive" else "",
            "mean_token_units":mean(x[3] for x in records),"mean_latency_seconds":mean(x[4] for x in records),
            "p95_latency_seconds":sorted(x[4] for x in records)[int(.95*(N-1))]}

rows=[measure("Fast only","fast"),measure("Deep only","deep"),measure("Always specialist team","team")]
for s,f in ((.60,.02),(.80,.05),(.90,.10),(.96,.20),(.99,.40)):
    rows.append(measure(f"Adaptive sensitivity={s:.2f} false_alarm={f:.2f}","adaptive",s,f))
out=Path(__file__).with_name("routing_results.csv")
with out.open("w",newline="") as f:
    w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader()
    for r in rows: w.writerow({k:round(v,5) if isinstance(v,float) else v for k,v in r.items()})
print("SIMULATION ONLY. Assumed response quality, service times and token budgets.")
for r in rows:
    print(f"{r['strategy']:47} accuracy={r['correct_pct']:5.2f}% hard={r['hard_correct_pct']:5.2f}% "
          f"tokens={r['mean_token_units']:7.1f} latency={r['mean_latency_seconds']:.2f}s")
# Separate toy timing test: error/change occurs uniformly between 6-second polls.
# An event-driven controller starts in 100 ms; no LLM turn duration included.
rng=random.Random(SEED)
delays=[6-rng.random()*6 for _ in range(N)]
print(f"Supervision wait (not inference time): 6s polling mean={mean(delays):.3f}s "
      f"p95={sorted(delays)[int(.95*(N-1))]:.3f}s vs assumed 0.1s dispatch.")
