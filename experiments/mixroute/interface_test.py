"""Randomized comparison on all 15 known interactive workflows, with fresh calls throughout."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from itertools import product
import os
import random
import shutil
import time

from analysis_tasks import export, interface_effect, write_json
from audit_tasks import review
from meter import Account, RATES, RPM, SOL, TERRA
from study import ROOT, collect, log, output_folder, schedule_rows
from validation_tasks import fresh
from workbench import FLOWS

SEED = 453799
ARMS = ("LowA","LowC","E","Route")
MODES = ("original","explicit")
CEILING = .42
NOTE = ("All 15 prior autonomous tasks selected for diagnosis after observing a large adaptive advantage "
        "in this category. Each has 8 randomly ordered fresh sessions. Original tool replies use natural "
        "language. Explicit adds the exact next tool value after nonterminal successful operations. "
        "Same tasks, scripts, checks and natural execution ceilings. LowA is direct Luna low. LowC runs "
        "a team of Luna low. E routes with Jev then uses Luna without reasoning or a team with optional "
        "Sol supervision. Route uses Jev and one low-effort Luna or Sol. Primary change is the explicit "
        "minus original difference in E minus LowA pass rates. Intervals bootstrap tasks. Costs are list USD.")


def design(cases):
    rng = random.Random(SEED)
    cases = list(cases)
    rng.shuffle(cases)
    jobs = []
    for case in cases:
        block = list(product(ARMS,MODES))
        rng.shuffle(block)
        jobs.extend((case,arm,mode,0) for arm,mode in block)
    return [("interface",jobs)]


def evidence(rows, summary, comparisons):
    return dict(effect=interface_effect(rows),
                cells=[{k:s[k] for k in ("arm","mode","n","hits","quality","known_usd","seconds",
                                          "malformed","service_failures","recruited")} for s in summary],
                contrasts=[{k:c[k] for k in ("mode","arm","reference","wins","losses","exact_p")}
                           for c in comparisons if c["arm"]=="E"])


def main(orx):
    report = orx.progress(total=1,phase="setup",interval=.2)
    if not os.environ.get("MIXROUTE_API_KEY","").strip():
        raise SystemExit("Missing MIXROUTE_API_KEY. No requests sent.")
    folder = output_folder()
    folder.mkdir(parents=True,exist_ok=False)
    for name in ("analysis_tasks.py","orx-chart.html","orx_chart.py","INTERFACE.md"):
        shutil.copyfile(ROOT/name,folder/name)
    start = time.perf_counter()
    cases = [c for c in fresh() if c.category=="autonomous"]
    stages = design(cases)
    phase,jobs = stages[0]
    assert len(cases)==15 and len(jobs)==120
    config = dict(seed=SEED,version="2.1",run=folder.name,commit=os.environ.get("ORX_COMMIT"),
                  concurrency=1,rates_per_million=RATES,design=NOTE,run_ceiling_usd=CEILING,
                  network_retries=2,initial_rpm=RPM,arms=ARMS,modes=MODES)
    log("CONFIG",config)
    write_json(folder/"protocol.json",config)
    write_json(folder/"scenarios.json",[dict(**asdict(c),steps=FLOWS[c.ticket.tool]) for c in cases])
    write_json(folder/"order.json",schedule_rows(stages))
    account = Account(CEILING)
    reviews,rows = [],[]
    report.step(1)
    report.phase(phase,total=len(jobs),unit="tasks")
    with ThreadPoolExecutor(max_workers=1) as pool, (folder/"stream.jsonl").open("x",encoding="utf-8") as out:
        collect(pool,account,jobs,phase,rows,out,report,prefix=0)
    summary,comp = export(folder,rows,reviews)
    packet = evidence(rows,summary,comp)
    write_json(folder/"review_input.json",packet)
    log("INTERACTION",packet["effect"])
    if not account.fatal:
        report.phase("review",total=2,unit="reviews")
        for i,model in enumerate((SOL,TERRA),1):
            reviews.append(review(account,model,packet,design_note=NOTE))
            log("REVIEW",reviews[-1])
            report.step(i)
            report.spend(account.charged)
    report.phase("export",total=1)
    write_json(folder/"review.json",reviews)
    for r in summary:
        log("ARM",r)
    for r in comp:
        log("PAIR",r)
    calls = [t for r in rows for t in r["trace"]+r["evaluation_trace"]]+[t for r in reviews for t in r["trace"]]
    totals = dict(n=len(rows),distinct=len({r["id"] for r in rows}),run_usd=account.charged,
                  calls=len(calls),metered_usd=sum(t.get("usd",0) for t in calls),
                  missing_cost=sum("usd" not in t for t in calls),elapsed=time.perf_counter()-start,
                  stop=account.fatal,reviews=len(reviews),change=packet["effect"].get("change"))
    write_json(folder/"totals.json",totals)
    log("SUMMARY",totals)
    signals = {r["mode"]+"_"+r["arm"]:r["success"] for r in summary if r["n"]==15}
    if packet["effect"].get("n")==15:
        signals["gap_change"] = totals["change"]
    report.step(1,completed=len(rows),spend_estimate=account.charged,**signals)
    if account.fatal:
        raise SystemExit("Guard stopped study: "+account.fatal+". Partial rows retained separately.")
