"""Paired offline controller cost/latency experiment. No external API or model calls.
Run: pip install tiktoken pyyaml; python experiments/decisions/performance.py
Timings include artificial service delays; token counts are serialization estimates.
"""
import asyncio, contextlib, csv, io, json, statistics, sys, time, threading
from pathlib import Path
from types import SimpleNamespace
import yaml
import tiktoken
from test_pilot import PILOT, MockHandler, local_for, fixture
from middleware import DecisionHTTP, evaluate, request_for
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from lifecycle_probe import Fake  # optional SDK stub
from orchestrator import Consciousness
from http.server import ThreadingHTTPServer

HERE=Path(__file__).resolve().parent
ENC=tiktoken.get_encoding("o200k_base")
CONFIG=yaml.safe_load((HERE.parents[1]/"consciousness.yaml").read_text())
DEEP_DELAY=.100; FAST_DELAY=.030; DECISION_DELAY=.010
DEEP_OUTPUT=256; FAST_OUTPUT=96
POLICIES=["deep_only","fast_json_router","decisions_all","local_then_decisions"]
def raw(x):return json.dumps(x,ensure_ascii=False,separators=(",",":"),default=str)
def tokens(x):return len(ENC.encode(raw(x),disallowed_special=()))
def byte_count(x):return len(raw(x).encode("utf-8"))
def response(s,n):
    return SimpleNamespace(stop_reason="end_turn",content=[SimpleNamespace(type="text",text=s)],usage=SimpleNamespace(output_tokens=n))

class MockDeepFast:
    def __init__(self,route):
        self.route=route;self.messages=self
        self.beta=SimpleNamespace(messages=SimpleNamespace(create=self.deep))
        self.fast_calls=self.deep_calls=0
        self.fast_input=self.deep_input=self.fast_bytes=self.deep_bytes=0
    async def create(self,**kw):
        self.fast_calls+=1;self.fast_input+=tokens(kw);self.fast_bytes+=byte_count(kw)
        await asyncio.sleep(FAST_DELAY)
        action="escalate" if self.route=="review" else "observe"
        return response(json.dumps({"action":action,"part":"alpha","instructions":"review if needed","confidence":.95,"risk":"low"}),FAST_OUTPUT)
    async def deep(self,**kw):
        self.deep_calls+=1;self.deep_input+=tokens(kw);self.deep_bytes+=byte_count(kw)
        await asyncio.sleep(DEEP_DELAY)
        return response("Simulated supervisor handles event.",DEEP_OUTPUT)

class LatentHandler(MockHandler):
    def do_POST(self):
        time.sleep(DECISION_DELAY)
        return super().do_POST()

async def one(case,obs,policy,endpoint):
    # All policies see the same synthetic snapshot. Fast JSON router uses the
    # proxy agent's observed choice as a counterfactual, NOT a measured Claude response.
    proxy=obs["choice"]
    c=MockDeepFast(proxy)
    config={**CONFIG,"router":{**CONFIG["router"],"enabled":policy=="fast_json_router"}}
    mind=Consciousness(c,config,{"parts":[{"id":"alpha","system":"test region"}]})
    part=mind._new_part("alpha","inspect task progress")
    part.turn_buffer=case["trace"]
    mind.ledger.add("alpha","region_output",case["trace"])
    dc=di=db=0;dec_action=None
    start=time.perf_counter()
    if policy in ("deep_only","fast_json_router"):
        await mind.tick([],["review-event"])
        # Baselines are assumed to make appropriate decisions; not a model-quality claim.
        dec_action=case["expected"] if policy=="deep_only" else proxy
    else:
        local=local_for(case)
        # A known verified completion can bypass model judgment, while a confirmed
        # local loop bypasses the classifier but still receives deep review.
        if policy=="local_then_decisions" and local.verified_complete:
            dec_action="finish"
        elif policy=="local_then_decisions" and local.repeated_with_no_progress and not local.repetition_expected:
            dec_action="review"
        else:
            api=DecisionHTTP(endpoint,limit=1)
            packet=request_for(case["trace"]);dc=1;di=tokens(packet);db=byte_count(packet)
            result=await asyncio.to_thread(api.call,case["trace"])
            decision=evaluate(result,local)
            dec_action="review" if decision.action=="quarantine" else decision.action
        if dec_action=="review":
            # Include a short review cue in fallback prompt; underlying case unchanged.
            mind.ledger.add("middleware","hypothesis","Review requested; verify snapshot and local evidence.")
            await mind.tick([],["review-event"])
    elapsed=time.perf_counter()-start
    await mind.shutdown()
    # Full API bodies counted with generic tokenizer; Decisions output billing is
    # zero per official guide. Neither estimate reflects provider-specific framing.
    return dict(id=case["id"],policy=policy,action=dec_action,expected=case["expected"],
                deep_calls=c.deep_calls,fast_calls=c.fast_calls,decisions_calls=dc,
                deep_input_est=c.deep_input,fast_input_est=c.fast_input,decisions_input_est=di,
                deep_output_assumed=c.deep_calls*DEEP_OUTPUT,fast_output_assumed=c.fast_calls*FAST_OUTPUT,
                billable_volume_est=c.deep_input+c.fast_input+di+c.deep_calls*DEEP_OUTPUT+c.fast_calls*FAST_OUTPUT,
                serialized_input_bytes=c.deep_bytes+c.fast_bytes+db,elapsed_ms=round(elapsed*1000,3))

async def run():
    server=ThreadingHTTPServer(("127.0.0.1",0),LatentHandler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    endpoint=f"http://127.0.0.1:{server.server_port}/v1/decisions"
    rows=[]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            for trial in range(3):
                for policy in POLICIES:
                    for case,obs in zip(PILOT["cases"],PILOT["observed"]):
                        rows.append(dict(trial=trial,**await one(case,obs,policy,endpoint)))
    finally:
        server.shutdown();server.server_close();thread.join()
    assert all(r["action"]==r["expected"] for r in rows), "counterfactual policy failed case label"
    with (HERE/"performance-runs.csv").open("w") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys());writer.writeheader();writer.writerows(rows)
    metrics=("deep_calls","fast_calls","decisions_calls","deep_input_est","fast_input_est","decisions_input_est",
             "deep_output_assumed","fast_output_assumed","billable_volume_est","serialized_input_bytes","elapsed_ms")
    summed={}
    for policy in POLICIES:
        trials=[[r for r in rows if r["trial"]==i and r["policy"]==policy] for i in range(3)]
        summed[policy]={k:statistics.median(sum(r[k] for r in group) for group in trials) for k in metrics}
    print("Paired workload: 16 snapshots × 4 strategies × 3 repetitions. All route outcomes preserved in replay.")
    print("Assumed service latency (ms): deep=100, fast=30, Decisions=10. Assumed output units: deep=256, fast=96. No live provider calls.")
    print("Input estimates count compact serialized request bodies using o200k_base, not provider tokenizer.")
    print("policy | "+ " | ".join(metrics))
    for p,s in summed.items():print(p,"|"," | ".join(f"{s[k]:.1f}" for k in metrics))
    for p in POLICIES[1:]:
        s=summed[p]; base=summed["deep_only"]
        print(p,"vs deep only:",*(f"{k} reduction {1-s[k]/base[k]:.1%}" for k in ("deep_calls","billable_volume_est","elapsed_ms")))
    for p in POLICIES[2:]:
        s=summed[p];base=summed["fast_json_router"]
        print(p,"vs fast JSON:",*(f"{k} reduction {1-s[k]/base[k]:.1%}" for k in ("billable_volume_est","elapsed_ms")))
    print("Serial latency sensitivity (assume deep 100 ms and JSON 30 ms; vary Decisions service time):")
    for d in (5,10,20,30,50,100):
        estimates={p:s["deep_calls"]*100+s["fast_calls"]*30+s["decisions_calls"]*d for p,s in summed.items()}
        print(d,"ms",estimates)
    print("Output sensitivity (hold request estimates fixed; vary deep and fast completion lengths):")
    for deep,fast in ((64,32),(256,96),(1024,256)):
        volumes={p:s["deep_input_est"]+s["fast_input_est"]+s["decisions_input_est"]+s["deep_calls"]*deep+s["fast_calls"]*fast for p,s in summed.items()}
        print(deep,fast,volumes)
if __name__=="__main__":asyncio.run(run())
