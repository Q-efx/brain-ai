"""Randomized within-task control for the single-model reasoning setting."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import os
import random
import shutil
import time

from analysis_tasks import export, write_json
from audit_tasks import review
from meter import Account, RATES, RPM, SOL, TERRA
from study import ROOT, collect, log, output_folder, schedule_rows, trial
from tasks_v1 import suite
from validation_tasks import fresh

SEED = 370411
CEILING = .135
NOTE = ("105 previously observed validation jobs in fresh randomly ordered blocks. Same public ticket, "
        "Luna model, original interface, strict scoring, natural limits and 1152-token cap per call. "
        "Direct single sessions vary only reasoning_effort. NoneA requests none. LowA requests low. "
        "HighA requests high or MediumA requests medium if high is rejected during development. "
        "Primary paired contrast is the higher effort minus low. If neither higher setting is available "
        "report low minus none only. Inspect hidden reasoning actually reported and truncations. "
        "Do not infer model-internal compute directly. No concurrent team comparison in this study.")


def design(cases, higher):
    rng = random.Random(SEED)
    cases = list(cases)
    rng.shuffle(cases)
    jobs = []
    for c in cases:
        arms = ["NoneA","LowA"]+([higher] if higher else [])
        rng.shuffle(arms)
        jobs.extend((c,arm,"natural",0) for arm in arms)
    return [("effort",jobs)]


def plan(higher="HighA"):
    return [dict(phase="setup",of=1),
            dict(phase="effort",of=len(design(fresh(),higher)[0][1]),unit="tasks"),
            dict(phase="review",of=2,unit="reviews"),dict(phase="export",of=1)]


def probe(account):
    dev = next(c for c in suite() if c.id=="p-stock")
    tries = []
    for arm in ("HighA","MediumA"):
        r = trial(account,dev,arm,"natural",0,len(tries)+1,"setup")
        tries.append(r)
        # Select on endpoint acceptance alone. Never inspect correctness or token counts.
        if not r["error"]:
            return arm,tries
        if account.fatal or not r["error"].startswith("http_400"):
            account.fatal = account.fatal or r["error"]
            break
    return None,tries


def usage(rows):
    stats = {}
    for arm in sorted({r["arm"] for r in rows}):
        sessions = [r for r in rows if r["arm"]==arm]
        calls = [t for r in sessions for t in r["trace"]]
        stats[arm] = dict(calls=len(calls),
            missing_reasoning=sum(t.get("reasoning") is None for t in calls),
            reasoning_tokens=sum(t.get("reasoning") or 0 for t in calls),
            positive_calls=sum(bool(t.get("reasoning")) for t in calls),
            positive_tasks=sum(any(t.get("reasoning") for t in r["trace"]) for r in sessions),
            truncated=sum(bool(t.get("truncated")) for t in calls),
            malformed=sum(bool(t.get("malformed")) for t in calls))
    return stats


def main(orx):
    report = orx.progress(total=1,phase="setup",interval=.2)
    if not os.environ.get("MIXROUTE_API_KEY","").strip():
        raise SystemExit("Missing MIXROUTE_API_KEY. No requests sent.")
    folder = output_folder()
    folder.mkdir(parents=True,exist_ok=False)
    for name in ("analysis_tasks.py","orx-chart.html","orx_chart.py","EFFORT.md"):
        shutil.copyfile(ROOT/name,folder/name)
    start = time.perf_counter()
    account = Account(CEILING)
    higher,probes = probe(account)
    write_json(folder/"probes.json",probes)
    for r in probes:
        log("PROBE",{k:r[k] for k in ("id","arm","calls","error","known_usd","reserved_unknown_usd")})
    cases = fresh()
    stages = design(cases,higher)
    phase,jobs = stages[0]
    config = dict(seed=SEED,version="2.2",run=folder.name,commit=os.environ.get("ORX_COMMIT"),
                  concurrency=1,rates_per_million=RATES,design=NOTE,run_ceiling_usd=CEILING,
                  network_retries=2,initial_rpm=RPM,higher=higher,stages=plan(higher))
    log("CONFIG",config)
    write_json(folder/"protocol.json",config)
    write_json(folder/"scenarios.json",[asdict(c) for c in cases])
    write_json(folder/"order.json",schedule_rows(stages))
    if account.fatal:
        raise SystemExit("Probe stopped: "+account.fatal)
    reviews,rows = [],[]
    report.step(1)
    report.phase(phase,total=len(jobs),unit="tasks")
    with ThreadPoolExecutor(max_workers=1) as pool, (folder/"stream.jsonl").open("x",encoding="utf-8") as out:
        collect(pool,account,jobs,phase,rows,out,report,prefix=0)
    summary,comp = export(folder,rows,reviews)
    measured = usage(rows)
    log("EFFORT",measured)
    write_json(folder/"effort.json",measured)
    packet = dict(usage=measured,
        arms=[{k:s[k] for k in ("arm","n","hits","quality","known_usd","reserved_unknown_usd","seconds",
                                "input_tokens","output_tokens","service_failures")} for s in summary],
        contrasts=[{k:c[k] for k in ("arm","reference","wins","losses","exact_p","success_lo","success_hi")}
                   for c in comp])
    write_json(folder/"review_input.json",packet)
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
    calls = [t for r in rows+probes for t in r["trace"]+r["evaluation_trace"]]+[t for r in reviews for t in r["trace"]]
    totals = dict(n=len(rows),probes=len(probes),distinct=len({r["id"] for r in rows}),run_usd=account.charged,
                  calls=len(calls),metered_usd=sum(t.get("usd",0) for t in calls),
                  missing_cost=sum("usd" not in t for t in calls),elapsed=time.perf_counter()-start,
                  stop=account.fatal,reviews=len(reviews))
    write_json(folder/"totals.json",totals)
    log("SUMMARY",totals)
    signals = {"effort_"+r["arm"]:r["success"] for r in summary if r["n"]==len(cases)}
    report.step(1,completed=len(rows),spend_estimate=account.charged,**signals)
    if account.fatal:
        raise SystemExit("Guard stopped study: "+account.fatal+". Partial rows retained separately.")
