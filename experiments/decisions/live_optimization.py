"""Optional follow-up: 32 small paid calls, using same 16 synthetic traces.
Requires OPENAI_API_KEY. Reuses measured deep calls from live-benchmark-results.json.
No retry; stop on authentication, quota or schema errors.
"""
import json, os, random, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from live_benchmark import HERE, PILOT, call, selected

def main():
    key=os.environ.get("OPENAI_API_KEY")
    if not key: raise SystemExit("Set authorized OPENAI_API_KEY")
    previous=json.loads((HERE/"live-benchmark-results.json").read_text())
    deep={r["id"]:r for r in previous["calls"] if r["kind"]=="deep" and not r.get("error")}
    jobs=[(kind,c) for c in PILOT["cases"] for kind in ("fast_none","decision_compact")]
    random.Random(513).shuffle(jobs)
    raw=[]
    start=time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i in range(0,len(jobs),4):
            for f in as_completed([pool.submit(call,k,c,key) for k,c in jobs[i:i+4]]):
                r=f.result();raw.append(r)
                print(r["id"],r["kind"],r.get("action",r.get("error")),r["elapsed_ms"],r.get("usage"),flush=True)
            if any(r.get("error") in ("HTTP 401","HTTP 403","HTTP 429","HTTP 400") for r in raw):break
    raw.sort(key=lambda r:(r["id"],r["kind"]))
    matched=[]
    for c in PILOT["cases"]:
        calls={x["kind"]:x for x in raw if x["id"]==c["id"] and not x.get("error")}
        if set(calls)!={"fast_none","decision_compact"} or c["id"] not in deep:continue
        mapping={"fast":calls["fast_none"],"decision":calls["decision_compact"],"deep":deep[c["id"]]}
        for policy in ("local_then_fast","local_then_decisions"):
            matched.append(selected(c,mapping,policy))
    # summarize expects all baseline names; here only two matched strategies.
    out=[]
    for policy in ("local_then_fast","local_then_decisions"):
        grp=[r for r in matched if r["policy"]==policy]
        if grp:
            s={k:sum(r[k] for r in grp) for k in ("calls","deep_calls","input_tokens","output_tokens","elapsed_ms")}
            s.update(policy=policy,n=len(grp),correct=sum(r["action"]==r["expected"] for r in grp),total_tokens=s["input_tokens"]+s["output_tokens"],estimated_usd=sum(r["estimated_usd"] for r in grp) if all(r["estimated_usd"] is not None for r in grp) else None)
            out.append(s)
    report={"workers":4,"experiment_wall_ms":round((time.perf_counter()-start)*1000,2),"calls":raw,"paired_rows":matched,"summary":out}
    (HERE/"live-optimization-results.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(out,indent=2))
    if len(matched)!=32:raise SystemExit("Incomplete paired optimization test")
if __name__=="__main__":main()
