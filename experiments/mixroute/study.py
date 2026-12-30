"""Fixed live protocol. Use the project's tracked entry point. No credentials in configuration."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict
from pathlib import Path
import hashlib
import json
import os
import random
import shutil
import time

from analysis_tasks import export,write_json
from audit_tasks import assess, review
from meter import Account, RATES, MAX_USD, RPM, SOL, TERRA
from players import ABLATE, CORE, CONTROLS, LOW, execute
from tasks_v1 import suite

ROOT = Path(__file__).parent
SEED = 781671
WORKERS = 1
PREVIOUS = "0ba68b0b-d34d-4a7e-ab34-34737c662a3c"
PREFIX = 143
CHECKSUM = "e97664e785d3ef2efdfac5175d325b0712117150981a834d4e85ebe2a541f7a3"
SUBSET = ("locker","shards","reroute","cohorts","handoff","rebuild","gate")


def design(cases):
    rng = random.Random(SEED)
    by_split = lambda split:[c for c in cases if c.split==split]
    dev,main = by_split("dev"),by_split("heldout")
    common = [c for c in main if c.id in SUBSET]
    def cross(tasks,arms,mode="natural",repeat=0):
        return [(c,a,mode,repeat) for c in tasks for a in arms]
    phases = [
        ("pilot",[job for job in cross(dev,CORE+CONTROLS)
                  if job[0].id in ("p-dispatch","p-queue") or job[1] in ("A","C")
                  or (job[0].id,job[1]) in (("p-noise","D-Jev"),("p-noise","Critic"),("p-atlas","Sol"))]),
        ("comparison",cross(main,CORE+CONTROLS[:3])+cross(common,CONTROLS[3:])
         +cross(main,CORE+CONTROLS[:2],"money")+cross(main,CORE+CONTROLS[:2],"tokens")),
        ("sensitivity",cross(common,ABLATE)+cross(common,CORE,repeat=1)),
        ("effort",cross(main,LOW))]
    for _,jobs in phases:
        rng.shuffle(jobs)
    return phases


def remaining():
    phases = design(suite())
    return [("comparison",phases[1][1][PREFIX-len(phases[0][1]):]),*phases[2:]]


def schedule_rows(phases):
    return [[p,c.id,a,m,r] for p,jobs in phases for c,a,m,r in jobs]


def restore(directory):
    data = (directory/"results.json").read_bytes()
    if hashlib.sha256(data).hexdigest()!=CHECKSUM:
        raise ValueError("Unexpected results file. No requests sent.")
    rows = json.loads(data)
    tasks = suite()
    if json.loads((directory/"scenarios.json").read_text(encoding="utf-8"))!=json.loads(
            json.dumps([asdict(c) for c in tasks])):
        raise ValueError("Ticket definitions have changed")
    schedule = schedule_rows(design(tasks))
    old = json.loads((directory/"order.json").read_text(encoding="utf-8"))
    if len(rows)!=PREFIX or old!=schedule[:len(old)] or old+schedule_rows(remaining()[-1:])!=schedule:
        raise ValueError("Schedule mismatch")
    for i,r in enumerate(rows):
        if r["order"]!=i+1 or [r[k] for k in ("phase","id","arm","mode","repeat")]!=schedule[i]:
            raise ValueError("Incomplete or reordered prefix")
        r["source_run"] = PREVIOUS
    return rows


def plan():
    return [dict(phase="setup",of=1)]+[
        dict(phase=name,of=len(jobs),unit="tasks") for name,jobs in remaining()]+[
            dict(phase="review",of=2,unit="reviews"),dict(phase="export",of=1)]


def output_folder():
    run_id = os.environ.get("ORX_RUN_ID","")
    if not run_id or not all(ch in "0123456789abcdef-" for ch in run_id):
        raise SystemExit("A tracked run identifier is required.")
    return Path.home()/".local"/"share"/"openresearch"/"files"/"brain-ai"/"paired-tasks"/run_id


def log(kind,obj):
    print(kind,json.dumps(obj,ensure_ascii=True,allow_nan=False),flush=True)


def trial(account,case,arm,mode,repeat,order,phase):
    queue = account.pace(admit=True)
    r = dict(id=case.id,category=case.category,difficulty=case.difficulty,split=case.split,
             arm=arm,mode=mode,repeat=repeat,order=order,phase=phase,admission_delay=queue,
             source_run=os.environ.get("ORX_RUN_ID"))
    r.update(execute(case.ticket,arm,mode,account))
    return assess(account,case,r)


def collect(pool,account,jobs,phase,rows,out,report,prefix=PREFIX):
    todo = iter(enumerate(jobs,len(rows)+1))
    pending = set()
    done_count = 0
    while True:
        while len(pending)<WORKERS and not account.fatal:
            item = next(todo,None)
            if item is None:
                break
            order,args = item
            pending.add(pool.submit(trial,account,*args,order,phase))
        if not pending:
            return
        done,pending = wait(pending,return_when=FIRST_COMPLETED)
        for f in done:
            r = f.result()
            rows.append(r)
            done_count += 1
            out.write(json.dumps(r,allow_nan=False)+"\n")
            out.flush()
            log("RESULT",{k:r[k] for k in ("id","arm","mode","repeat","order","success","quality",
                "route","error","denied","calls","input_tokens","output_tokens","usd","evaluation_usd",
                "seconds","checks","regressed","repaired","recovered")})
            report.row("tasks",case=r["id"],arm=r["arm"],mode=r["mode"],quality=r["quality"],
                       outcome="correct" if r["success"] else "wrong",latency=r["seconds"])
            report.step(done_count,completed=len(rows)-prefix,spend_estimate=account.charged)
            report.spend(account.charged)


def audit_packet(summary,comp,rows):
    # Independent reviewers see unrounded numerators, arm sizes and paired exceptions.
    subset = [r for r in rows if r["split"]=="heldout" and r["mode"]=="natural" and not r["repeat"]]
    if not subset:
        subset = rows
    split = subset[0]["split"]
    totals = [{k:x[k] for k in ("arm","mode","n","hits","quality","usd","seconds","limits","errors",
                                "recruited","regress")} for x in summary if x["split"]==split and not x["repeat"]]
    diffs = [{k:x[k] for k in ("arm","reference","n","wins","losses","exact_p")}
             for x in comp if x["mode"]=="natural" and x["split"]==split and x["reference"] in ("A","C","LowA")]
    cases = {i:{"passed":sorted(r["arm"] for r in subset if r["id"]==i and r["success"]),
                "failed":sorted(r["arm"] for r in subset if r["id"]==i and not r["success"])}
             for i in sorted(set(r["id"] for r in subset))}
    return dict(split=split,summary=totals,paired_natural=diffs,items_natural=cases)


def main(orx):
    stages = remaining()
    report = orx.progress(total=1,phase="setup",interval=.2)
    if not os.environ.get("MIXROUTE_API_KEY","").strip():
        raise SystemExit("Missing MIXROUTE_API_KEY. No requests sent.")
    folder = output_folder()
    folder.mkdir(parents=True,exist_ok=False)
    for name in ("analysis_tasks.py","orx-chart.html","orx_chart.py","PROTOCOL.md"):
        shutil.copyfile(ROOT/name,folder/name)
    start = time.perf_counter()
    config = dict(seed=SEED,version="1.2",run=folder.name,commit=os.environ.get("ORX_COMMIT"),
                  source=PREVIOUS,preserved_rows=PREFIX,
                  concurrency=WORKERS,rates_per_million=RATES,primary="strict completion",
                  run_ceiling_usd=MAX_USD,network_retries=2,initial_rpm=RPM,
                  arms=CORE+CONTROLS+ABLATE+LOW,stages=plan(),sensitivity_subset=SUBSET)
    log("CONFIG",config)
    write_json(folder/"protocol.json",config)
    write_json(folder/"scenarios.json",[asdict(c) for c in suite()])
    write_json(folder/"order.json",schedule_rows(design(suite())))
    account = Account()
    reviews,rows = [],restore(folder.parent/PREVIOUS)
    log("PREFIX",dict(source=PREVIOUS,verified=len(rows),remaining=sum(len(j) for _,j in stages)))
    report.step(1)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool, (folder/"stream.jsonl").open("x",encoding="utf-8") as out:
        for phase,jobs in stages:
            report.phase(phase,total=len(jobs),unit="tasks")
            collect(pool,account,jobs,phase,rows,out,report)
            summary,comp = export(folder,rows,reviews)
            for record in summary:
                if record["split"]=="heldout" and record["mode"]=="natural":
                    log("STAGE_ARM",record)
            log("CHECKPOINT",dict(phase=phase,n=len(rows),usd_reserved_or_spent=account.charged,
                                  elapsed=time.perf_counter()-start,stop=account.fatal))
            if account.fatal:
                break
    if not account.fatal:
        report.phase("review",total=2,unit="reviews")
        packet = audit_packet(summary,comp,rows)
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
    primary = {r["arm"]:r["success"] for r in summary if
               r["split"]=="heldout" and r["mode"]=="natural" and not r["repeat"]}
    totals = dict(n=len(rows),new_rows=len(rows)-PREFIX,run_usd=account.charged,
                  new_calls=sum(r["api_calls_with_evaluation"] for r in rows[PREFIX:])+sum(r["calls"] for r in reviews),
                  combined_estimate_including_reserves=account.charged+0.098001842,
                  calls=sum(r["api_calls_with_evaluation"] for r in rows)+sum(r["calls"] for r in reviews),
                  missing_cost=sum(r["all_usd"] is None for r in rows)+sum(r["usd"] is None for r in reviews),
                  elapsed=time.perf_counter()-start,stop=account.fatal,
                  pass_natural=primary,reviews=len(reviews))
    write_json(folder/"totals.json",totals)
    log("SUMMARY",totals)
    report.step(1,completed=len(rows)-PREFIX,spend_estimate=account.charged,
                direct_pass=primary.get("A"),brain_pass=primary.get("C"),review_pass=primary.get("B"),
                adaptive_pass=primary.get("E"))
    if account.fatal:
        raise SystemExit("Guard stopped study: "+account.fatal+". Partial rows retained separately.")
