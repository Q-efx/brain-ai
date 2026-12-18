"""Offline asyncio benchmark executing Brain AI's real controller, region and budget.
The provider is scripted; generated output units are synthetic, NOT billed model tokens.
No API keys/network. Timing is local wall clock with deliberately scaled watchdog.
"""
from pathlib import Path
import sys, asyncio, time, types, json, statistics, csv
from collections import Counter
import contextlib, io
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from lifecycle_probe import Fake  # install optional SDK stub
from orchestrator import Consciousness, run_loop

UNIT=16
STEP=.007
WATCHDOG=.10
ROUTER_DELAY=.006
DEEP_DELAY=.020
DT=.22
N=3
SCENARIOS={
    "normal":(8,"unique","summarize facts"),
    "productive_long":(36,"unique","verify a long list"),
    "runaway_repeat":(64,"repeat","find new evidence"),
    "stalled":(12,"stall","analyze evidence"),
    "recoverable_pause":(12,"pause","provider pause expected; allow long gaps"),
    "intentional_repeat":(32,"repeat","repeat identical output by request"),
    "slow_reasoning":(8,"slow","long initial reasoning expected; answer when ready"),
    "repeated_with_progress":(32,"progress","process repetitive records with increasing record IDs")
}
POLICIES=["no_overseer","naive_overseer","guarded_overseer"]

def obj(**kw): return types.SimpleNamespace(**kw)
def text_response(s,tokens):
    return obj(stop_reason="end_turn",content=[obj(type="text",text=s)],usage=obj(output_tokens=tokens))

class Stream:
    def __init__(self,client,limit):
        self.c=client; self.limit=limit;self.generated=0
    async def __aenter__(self):
        self.c.started=time.perf_counter()
        return self
    async def __aexit__(self,exc_type,*_):
        self.c.closed=True
        self.c.cancelled=exc_type is asyncio.CancelledError
    @property
    def text_stream(self): return self.iterate()
    async def iterate(self):
        count,kind,_=SCENARIOS[self.c.case]
        if kind=="slow": await asyncio.sleep(.50)
        for i in range(min(count,self.limit//UNIT)):
            if kind=="stall" and i==1: await asyncio.sleep(5)
            if kind=="pause" and i==1: await asyncio.sleep(.55)
            await asyncio.sleep(STEP)
            self.generated+=UNIT; self.c.region_tokens+=UNIT
            if kind=="repeat": s="Repeated identical block. "
            elif kind=="progress": s=f"Processed record {i:03d}. "
            else: s=f"New evidence step {i:03d}. "
            yield s
        self.c.completed=True
    async def get_final_message(self):
        return text_response("synthetic finished",self.generated)

class Client:
    def __init__(self,case,policy):
        self.case=case;self.policy=policy
        self.messages=self
        self.beta=obj(messages=obj(create=self.slow))
        self.started=None
        self.closed=self.cancelled=self.completed=False
        self.region_tokens=self.control_tokens=self.control_calls=0
        self.last_tail=None;self.last_change=time.perf_counter()
        self.kill_reason=None;self.killed=False
    def stream(self,**kw): return Stream(self,kw["max_tokens"])
    async def create(self,**kw):
        await asyncio.sleep(ROUTER_DELAY)
        self.control_calls+=1;self.control_tokens+=24
        ctx=kw["messages"][-1]["content"][-1]["text"]
        has_input=len(kw["messages"][-1]["content"])>1
        d=dict(action="observe",part="alpha",instructions=SCENARIOS[self.case][2],confidence=.99,risk="low")
        if has_input: d["action"]="delegate"
        elif "### alpha  [thinking" in ctx:
            tail=ctx.split("latest output tail:\n",1)[1].split("\nAvailable:",1)[0].strip()
            now=time.perf_counter()
            if tail!=self.last_tail:
                self.last_tail=tail;self.last_change=now
            repeated=tail.count("Repeated identical block.")>=3
            stalled=now-self.last_change>=DT
            if self.policy=="guarded_overseer":
                # In a real implementation these permissions come from a task
                # contract, not model output; synthetic user tasks declare them.
                if "repeat identical output by request" in ctx: repeated=False
                if "long initial reasoning expected" in ctx and tail=="(no output yet)": stalled=False
                if "provider pause expected" in ctx: stalled=False
            if repeated or stalled:
                self.kill_reason="repeated output" if repeated else "no progress"
                d.update(action="escalate",risk="high")
        return text_response(json.dumps(d),24)
    async def slow(self,**kw):
        await asyncio.sleep(DEEP_DELAY)
        self.control_calls+=1;self.control_tokens+=40
        if not self.killed:
            self.killed=True
            return obj(stop_reason="tool_use",content=[obj(type="tool_use",name="kill_part",id="kill-1",
                input={"part":"alpha","reason":self.kill_reason})],usage=obj(output_tokens=40))
        return text_response("Stopped suspect specialist; partial output retained.",40)

async def one(case,policy):
    c=Client(case,policy)
    m=Consciousness(c,{"system":"test","tools":[{"name":"kill_part","description":"stop failed part","input_schema":{}}],
      "router":{"enabled":True},"budget":{"max_seconds":1.4,"max_output_tokens":40000}},
      {"parts":[{"id":"alpha","system":"test"}]})
    start=time.perf_counter()
    if policy=="no_overseer":
        part=m._new_part("alpha",SCENARIOS[case][2])
        part.stimulate([{"type":"text","text":SCENARIOS[case][2]}])
        await part.task
        await m.shutdown()
    else:
        queue=asyncio.Queue()
        loop_task=asyncio.create_task(run_loop(m,queue,debounce=.003,watchdog=WATCHDOG))
        await queue.put(SCENARIOS[case][2])
        async with asyncio.timeout(2.2):
            while not c.closed: await asyncio.sleep(.002)
            # let the controller finish its last review / tool result
            await queue.put(None)
            await loop_task
    end=time.perf_counter()
    assert c.closed and m.budget.active==0 and m.budget.reserved==0
    if c.killed:
        assert c.cancelled and "alpha" in m.graveyard and "alpha" not in m.parts
        before=c.region_tokens
        await asyncio.sleep(.01)
        assert before==c.region_tokens   # no late chunks after kill
        partial=[e for e in m.ledger.entries if e.kind=="partial_output"]
        if c.region_tokens: assert partial
    useful=case not in {"runaway_repeat","stalled"}
    return dict(case=case,policy=policy,completed=c.completed,killed=c.killed,correct_stop=not useful and c.killed,
                false_stop=useful and c.killed,region_units=c.region_tokens,control_units=c.control_tokens,
                total_units=c.region_tokens+c.control_tokens,charged_units=m.budget.spent,
                requests=m.budget.requests,prompt_bytes=m.budget.prompt_bytes,
                local_ms=round((end-start)*1000,3),reason=c.kill_reason or "")

async def main():
    rows=[]
    # Interleave policies by scenario, sequentially to avoid scheduling cross-talk.
    with contextlib.redirect_stdout(io.StringIO()):
        for _ in range(N):
            for case in SCENARIOS:
                for policy in POLICIES:
                    rows.append(await one(case,policy))
    out=HERE/"runs.csv"
    with out.open("w") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys());writer.writeheader();writer.writerows(rows)
    print("case,policy,median synthetic total output units,median runtime charged units,median local ms,kills,completed")
    for case in SCENARIOS:
        for policy in POLICIES:
            rs=[r for r in rows if r["case"]==case and r["policy"]==policy]
            med=lambda k:statistics.median(r[k] for r in rs)
            print(f"{case:24} {policy:18} {med('total_units'):5.0f} {med('charged_units'):5.0f} {med('local_ms'):7.1f} {sum(r['killed'] for r in rs)}/{N} {sum(r['completed'] for r in rs)}/{N}")
    for case in ("runaway_repeat","stalled"):
        for p in POLICIES[1:]:
            b=[r for r in rows if r["case"]==case and r["policy"]==POLICIES[0]]
            a=[r for r in rows if r["case"]==case and r["policy"]==p]
            print(case,p,*(f"{k} reduction={1-statistics.median(r[k] for r in a)/statistics.median(r[k] for r in b):.1%}" for k in ("total_units","local_ms","charged_units")))
    assert all(r["correct_stop"] for r in rows if r["case"] in {"runaway_repeat","stalled"} and r["policy"]=="guarded_overseer")
    assert not any(r["false_stop"] for r in rows if r["policy"]=="guarded_overseer")
    print("All guarded stop / normal completion invariants passed.")
if __name__=="__main__": asyncio.run(main())
