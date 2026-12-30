"""Frozen fresh validation. No training, ranking or evaluation signals can change assignment."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from collections import defaultdict
import os
import random
import shutil
import time

from analysis_tasks import export,write_json
from audit_tasks import review
from meter import Account,RATES,RPM,SOL,TERRA
from study import ROOT,collect,output_folder,log,schedule_rows
from validation_tasks import fresh

SEED = 891604
CEILING = .97
PRIMARY = ("LowA","LowB","LowC","E","Route")


def design(cases):
    rng = random.Random(SEED)
    by_cell = defaultdict(list)
    for case in cases:
        by_cell[case.category,case.difficulty].append(case)
    # Choose the subset before seeing any responses.
    subsets = [rng.choice(items) for _,items in sorted(by_cell.items())]
    repeats = [c for c in subsets if c.difficulty=="hard"]
    ordered = list(cases)
    rng.shuffle(ordered)
    jobs = []
    for case in ordered:
        arms = list(PRIMARY)
        rng.shuffle(arms)
        jobs.extend((case,arm,"natural",0) for arm in arms)
    extras = [(c,"Sol","natural",0) for c in subsets]
    extras += [(c,"OldC","natural",0) for c in cases if c.category=="autonomous"]
    extras += [(c,a,"natural",1) for c in repeats for a in ("E","LowA")]
    rng.shuffle(extras)
    return [("validation",jobs),("controls",extras)]


def plan():
    return [dict(phase="setup",of=1)]+[
        dict(phase=p,of=len(j),unit="tasks") for p,j in design(fresh())]+[
        dict(phase="review",of=2,unit="reviews"),dict(phase="export",of=1)]


def evidence(summary,pairs,breakdown,rows):
    include = ("arm","n","hits","quality","known_usd","reserved_unknown_usd","seconds",
               "service_failures","recruited","malformed","regress","repair")
    take = ("arm","reference","n","wins","losses","exact_p","clean_n","clean_success")
    first = [x for x in rows if not x["repeat"]]
    return dict(summary=[{k:x[k] for k in include} for x in summary if not x["repeat"]],
                paired=[{k:x[k] for k in take} for x in pairs],
                category_hits={a:{x["level"]:x["hits"] for x in breakdown if x["arm"]==a
                    and not x["repeat"] and x["by"]=="category"} for a in PRIMARY},
                defects=[(x["id"],x["arm"],x["error"]) for x in first if x["error"]],
                setup="105 authored cases in randomized blocks. Sol and OldC run later, on subsets. "
                      "Shared ledger and direct workers see the same tools. Only teams need a supervisor handoff. "
                      "Luna low on LowA/B/C. E uses Luna none and selective Sol low. Route uses low on either."
                      "Do not infer a matched dollar comparison or population generalization.")


def main(orx):
    report = orx.progress(total=1,phase="setup",interval=.2)
    if not os.environ.get("MIXROUTE_API_KEY","").strip():
        raise SystemExit("Missing MIXROUTE_API_KEY. No requests sent.")
    folder = output_folder()
    folder.mkdir(parents=True,exist_ok=False)
    for name in ("analysis_tasks.py","orx-chart.html","orx_chart.py","VALIDATION.md"):
        shutil.copyfile(ROOT/name,folder/name)
    start = time.perf_counter()
    cases = fresh()
    stages = design(cases)
    config = dict(seed=SEED,version="2.0",run=folder.name,commit=os.environ.get("ORX_COMMIT"),
                  concurrency=1,rates_per_million=RATES,primary="E minus LowA strict completion",
                  run_ceiling_usd=CEILING,network_retries=2,initial_rpm=RPM,
                  arms=PRIMARY+("Sol","OldC"),stages=plan())
    log("CONFIG",config)
    write_json(folder/"protocol.json",config)
    write_json(folder/"scenarios.json",[asdict(c) for c in cases])
    write_json(folder/"order.json",schedule_rows(stages))
    account = Account(CEILING)
    reviews,rows = [],[]
    report.step(1)
    with ThreadPoolExecutor(max_workers=1) as pool, (folder/"stream.jsonl").open("x",encoding="utf-8") as out:
        for phase,jobs in stages:
            report.phase(phase,total=len(jobs),unit="tasks")
            collect(pool,account,jobs,phase,rows,out,report,prefix=0)
            summary,comp = export(folder,rows,reviews)
            for record in summary:
                log("STAGE_ARM",record)
            log("CHECKPOINT",dict(phase=phase,n=len(rows),usd_reserved_or_spent=account.charged,
                                  elapsed=time.perf_counter()-start,stop=account.fatal))
            if account.fatal:
                break
    if not account.fatal:
        import analysis_tasks
        report.phase("review",total=2,unit="reviews")
        packet = evidence(summary,comp,analysis_tasks.tables(rows)[2],rows)
        write_json(folder/"review_input.json",packet)
        for i,model in enumerate((SOL,TERRA),1):
            reviews.append(review(account,model,packet))
            log("REVIEW",reviews[-1])
            report.step(i)
            report.spend(account.charged)
    report.phase("export",total=1)
    summary,comp = export(folder,rows,reviews)
    for row in summary:
        log("ARM",row)
    for row in comp:
        log("PAIR",row)
    primary = {r["arm"]:r["success"] for r in summary if not r["repeat"] and r["n"]==105}
    calls = [t for r in rows for t in r["trace"]+r["evaluation_trace"]]+[t for r in reviews for t in r["trace"]]
    totals = dict(n=len(rows),distinct=len({r["id"] for r in rows}),run_usd=account.charged,
                  calls=len(calls),metered_usd=sum(t.get("usd",0) for t in calls),
                  missing_cost=sum("usd" not in t for t in calls),
                  elapsed=time.perf_counter()-start,stop=account.fatal,
                  pass_natural=primary,reviews=len(reviews))
    write_json(folder/"totals.json",totals)
    log("SUMMARY",totals)
    report.step(1,completed=len(rows),spend_estimate=account.charged,
                new_direct=primary.get("LowA"),new_team=primary.get("LowC"),new_review=primary.get("LowB"),
                new_adaptive=primary.get("E"),new_route=primary.get("Route"))
    if account.fatal:
        raise SystemExit("Guard stopped study: "+account.fatal+". Partial rows retained separately.")
