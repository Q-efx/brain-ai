"""Offline analysis of the randomized blocks, without pooling development, modes or retries."""
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
import random
from statistics import mean, median

from orx_chart import render_chart

CORE = ("A","B","C","D-Jev","D-Gemini","E")
REFERENCE = dict(Generic="C", Serial="C", NoLedger="C", Shared="Serial", NoCheck="C",
                 NoSupervisor="C", FixedModel="E", FixedEffort="E",OldC="LowC")
LABELS = dict(A="Direct",B="Self-review",C="Brain",E="Adaptive",Reason="More reasoning",
              Vote="Vote × 3",Critic="Fresh critic",Terra="Terra",Sol="Sol",
              LowA="Direct low",LowB="Review low",LowC="Brain low",Route="Route once",
              NoneA="Direct none",MediumA="Direct medium",HighA="Direct high")
DRAWS = 3000


def write_json(path, obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf-8")


def csv_file(path, rows):
    if not rows:
        return
    with path.open("w",encoding="utf-8",newline="") as fp:
        out = csv.DictWriter(fp,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        out.writeheader()
        for row in rows:
            # Generated strings and structures cannot become spreadsheet formulas.
            out.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else
                          "'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v
                          for k,v in row.items()})


def service_failure(row):
    return bool(row.get("grade_missing") or row["error"] not in ("","limit","refused") or
                any(c.get("error","").startswith("http_") for c in row["trace"]+row["evaluation_trace"]))


def summarise(rows):
    n = len(rows)
    def total(k):
        vals = [r.get(k) for r in rows]
        return sum(vals) if all(v is not None for v in vals) else None
    def observed(k):
        return [r[k] for r in rows if r.get(k) is not None]
    usd,hits,seconds,q = map(total,("usd","success","seconds","quality"))
    known,reserved = total("known_usd"),total("reserved_unknown_usd")
    budget = known+reserved
    p = hits/n
    z = 1.959964
    center = (p+z*z/(2*n))/(1+z*z/n)
    width = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return dict(n=n,hits=hits,success=p,lower=max(0.,min(p,center-width)),upper=min(1.,max(p,center+width)),
                known_usd=known,reserved_unknown_usd=reserved,guard_mean=budget/n,
                guard_cost_per_pass=budget/hits if hits else None,guard_quality_per_dollar=q/budget if budget else None,
                service_failures=sum(map(service_failure,rows)),
                malformed=sum(bool(c.get("malformed")) for r in rows for c in r["trace"]),
                quality=q/n,usd=usd,reported_cost=total("reported_cost"),all_usd=total("all_usd"),
                mean_usd=usd/n if usd is not None else None, seconds=seconds/n,median_s=median(observed("seconds")),
                p95_s=sorted(observed("seconds"))[math.ceil(.95*n)-1],
                calls=total("calls"),input_tokens=total("input_tokens"),output_tokens=total("output_tokens"),
                cost_per_success=usd/hits if usd is not None and hits else None,
                quality_per_dollar=q/usd if usd else None,quality_per_second=q/seconds if seconds else None,
                factual=total("factual_errors"),logical=total("logical_errors"),hallucinations=total("hallucinations"),
                premature=total("premature"),recovered=sum(observed("recovered")),faults=len(observed("recovered")),
                unnecessary=sum(observed("unnecessary_intervention")),repair=sum(observed("repaired")),
                regress=sum(observed("regressed")),comparable=len(observed("initial_success")),
                intervened=sum(observed("intervened")),recruited=sum(observed("recruited")),
                refusals=sum(r["error"]=="refused" for r in rows),
                errors=sum(bool(r["error"]) for r in rows),limits=sum(bool(r["denied"]) for r in rows),
                missing_grades=sum(bool(r.get("grade_missing")) for r in rows))


def paired(left, right):
    """One row per distinct ticket in each arm. Differences are left minus right."""
    a,b = ({r["id"]:r for r in group} for group in (left,right))
    ids = sorted(a.keys()&b.keys())
    if not ids:
        return {}
    result = dict(n=len(ids),items=ids)
    rng = random.Random(70504)
    for k in ("success","quality","usd","seconds","calls"):
        if any(a[i][k] is None or b[i][k] is None for i in ids):
            continue
        d = [a[i][k]-b[i][k] for i in ids]
        result[k] = mean(d)
        samples = sorted(sum(rng.choices(d,k=len(d)))/len(d) for _ in range(DRAWS))
        result[k+"_lo"],result[k+"_hi"] = samples[int(.025*DRAWS)],samples[int(.975*DRAWS)]
        if k=="success":
            w,l = sum(x>0 for x in d), sum(x<0 for x in d)
            prob = min(1.,2*sum(math.comb(w+l,i) for i in range(min(w,l)+1))/2**(w+l))
            result.update(wins=w,losses=l,discordant=w+l,exact_p=prob)
    return result


def group_by(rows,*keys):
    groups = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(r)
    return groups


def tables(rows):
    groups = group_by(rows,"split","mode","repeat","arm")
    summary, contrasts, breakdown, repeats = [],[],[],[]
    for (split,mode,rep,arm),subset in sorted(groups.items()):
        meta = dict(split=split,mode=mode,repeat=rep,arm=arm)
        summary.append(dict(**meta,**summarise(subset)))
        for key in ("category","difficulty"):
            for (name,),part in group_by(subset,key).items():
                breakdown.append(dict(**meta,by=key,level=name,**summarise(part)))
        if rep:
            old = {r["id"]:r for r in groups.get((split,mode,0,arm),[])}
            for r in subset:
                if r["id"] in old:
                    first = old[r["id"]]
                    repeats.append(dict(**meta,id=r["id"],success_change=r["success"]-first["success"],
                                        quality_change=r["quality"]-first["quality"],
                                        changed_answer=int(r["answer"]!=first["answer"])))
            continue
        baselines = [REFERENCE[arm]] if arm in REFERENCE else ["A"]
        if arm in ("HighA","MediumA"):
            baselines = ["LowA","NoneA"]
        elif arm=="LowC":
            baselines += ["LowA","LowB","C","Reason"]
        elif arm=="LowB":
            baselines += ["LowA","B"]
        elif arm=="LowA":
            baselines += ["Reason","NoneA"]
        if arm in ("C","D-Jev","D-Gemini","E"):
            baselines += ["B","Reason","Vote","Critic","Sol","Terra"]
        if arm in ("D-Jev","D-Gemini","E"):
            baselines += ["C"]
        if arm=="E":
            baselines += ["LowA","LowB","LowC","Route"]
        if arm in ("Route","Sol"):
            baselines += ["LowA","LowC"]
        if arm=="Route":
            baselines += ["Sol"]
        for ref in baselines:
            if ref==arm:
                continue
            right = groups.get((split,mode,rep,ref),[])
            diff = paired(subset,right)
            if diff:
                clean = paired([x for x in subset if not service_failure(x)],
                               [x for x in right if not service_failure(x)]) if any(
                                   service_failure(x) for x in subset+right) else diff.copy()
                for key in ("n","wins","losses","success","success_lo","success_hi","usd","seconds","quality"):
                    diff["clean_"+key] = clean.get(key)
                contrasts.append(dict(**meta,reference=ref,**diff))
    return summary,contrasts,breakdown,repeats


def plot(folder, summary, comparisons, split):
    views = []
    for mode in ("natural","money","tokens","original","explicit"):
        data = [x for x in summary if x["split"]==split and x["mode"]==mode and not x["repeat"]
                and x["arm"] not in REFERENCE]
        if not data:
            continue
        full = [x for x in data if x["n"]==max(y["n"] for y in data)]
        if not full:
            continue
        for key,axis in [("guard_mean","Mean list USD + unpriced reserves per task · lower is better"),
                         ("seconds","Mean elapsed seconds per task · lower is better")]:
            code = mode+key
            series = [dict(name=LABELS.get(x["arm"],x["arm"]),
                           points=[{"step":x[key],code:100*x["quality"]}])
                      for x in full if x[key] and x[key]>0]
            if series:
                views.append(dict(type="scatter",key=code,label=mode.capitalize()+" · "+axis.split(" ·")[0],
                                  xLabel=axis,yLabel="Mean quality (%) · higher is better",unit="%",
                                  series=series,xScale="log"))
        code = mode+"pass"
        dots = [dict(step=i,label=LABELS.get(x["arm"],x["arm"])+" · n="+str(x["n"]),
                     lower=100*x["lower"],upper=100*x["upper"],**{code:100*x["success"]})
                for i,x in enumerate(full)]
        views.append(dict(type="dot",key=code,label=mode.capitalize()+" · success with 95% Wilson intervals",
                          unit="%",xLabel="Task success (%)",series=[dict(name="Pass",points=dots)]))
    for group in (True,False):
        code = "components" if group else "paired"
        dots = []
        for r in comparisons:
            if r["mode"]!="natural" or r["split"]!=split:
                continue
            if (r["arm"] in REFERENCE)!=group or (not group and r["reference"]!="LowA"):
                continue
            dots.append(dict(step=len(dots),label=r["arm"]+" − "+r["reference"]+" · "+str(r["n"]),
                             lower=min(r["success_lo"],r["success"])*100,
                             upper=max(r["success_hi"],r["success"])*100,**{code:r["success"]*100}))
        if dots:
            views.append(dict(type="dot",key=code,label="Ablations" if group else "Natural · change vs direct",
                              unit=" pp",xLabel="Paired success change (percentage points)",
                              series=[dict(name="Paired",points=dots)]))
    if views:
        render_chart(folder/(split+".html"),title="Brain AI and single models · "+split,
                     subtitle="One order seed · first attempts · task bootstrap 95% for changes. "
                     "Few tasks and ties can give zero-width intervals. Scatter uses full samples.",metrics=views)


def interface_effect(rows):
    """Within-task changes use only complete sets of the eight randomized cells."""
    arms = ("LowA","LowC","E","Route")
    modes = ("original","explicit")
    lookup = {(r["id"],r["arm"],r["mode"]):r for r in rows}
    if len(lookup)!=len(rows):
        raise ValueError("Repeated cell")
    ids = sorted(i for i in {r["id"] for r in rows} if all(
        (i,arm,mode) in lookup for arm in arms for mode in modes))
    if not ids:
        return {}
    shift = {}
    for arm in arms:
        impact = paired([lookup[i,arm,"explicit"] for i in ids],[lookup[i,arm,"original"] for i in ids])
        shift[arm] = {k:impact[k] for k in ("success","success_lo","success_hi","wins","losses","exact_p")}
    changes = {}
    for i in ids:
        def gap(mode):
            return lookup[i,"E",mode]["success"] - lookup[i,"LowA",mode]["success"]
        changes[i] = gap("explicit")-gap("original")
    vals = list(changes.values())
    rng = random.Random(90811)
    sample = sorted(mean(rng.choices(vals,k=len(vals))) for _ in range(DRAWS))
    return dict(n=len(ids),effects=shift,change_by_task=changes,change=mean(vals),
                change_lo=sample[int(.025*DRAWS)],change_hi=sample[int(.975*DRAWS)])


def export(folder, rows, reviews):
    write_json(folder/"results.json",rows)
    csv_file(folder/"results.csv",rows)
    summary,comp,breakdown,repeats = tables(rows)
    if rows and rows[0]["mode"] in ("original","explicit"):
        write_json(folder/"interface_effect.json",interface_effect(rows))
    for name,records in [("aggregate",summary),("paired",comp),("breakdown",breakdown),("variability",repeats)]:
        csv_file(folder/(name+".csv"),records)
    write_json(folder/"review.json",reviews)
    errors = [{k:r[k] for k in ("id","split","mode","arm","repeat","answer","checks","error",
                                "operations","denied","regressed")} for r in rows if not r["success"]]
    write_json(folder/"failures.json",errors)
    for split in ("dev","heldout"):
        plot(folder,summary,comp,split)
    return summary,comp


if __name__=="__main__":
    root = Path(__file__).parent
    export(root,json.loads((root/"results.json").read_text(encoding="utf-8")),
           json.loads((root/"review.json").read_text(encoding="utf-8")))
