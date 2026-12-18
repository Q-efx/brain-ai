"""Experimental local progress monitor, not integrated into production runtime.
Compare no-overseer / model-driven mock controller results to no-model monitor.
"""
from benchmark import *
from orchestrator import BrainPart
from runtime_support import ResourceBudget, EvidenceLedger, ChangeSignal

async def local(case):
    c=Client(case,"local")
    m=Consciousness(c,{"system":"test","tools":[],"budget":{"max_seconds":1.4,"max_output_tokens":40000}},
      {"parts":[{"id":"alpha","system":"test"}]})
    contract=SCENARIOS[case][2]
    start=time.perf_counter()
    part=m._new_part("alpha",contract)
    part.stimulate([{"type":"text","text":contract}])
    old="";last_change=start
    while part.task and not part.task.done():
        await asyncio.wait({part.task}, timeout=.035)
        if part.task.done(): break
        tail=part.turn_buffer[-400:];now=time.perf_counter()
        if tail!=old: old=tail;last_change=now
        repeat=tail.count("Repeated identical block.")>=3 and "repeat identical output by request" not in contract
        stalled=(now-last_change>=DT and "provider pause expected" not in contract
                 and not ("long initial reasoning expected" in contract and not tail))
        if repeat or stalled:
            c.kill_reason="repeated output" if repeat else "no progress"
            c.killed=True
            m.execute("kill_part",{"part":"alpha","reason":c.kill_reason})
            break
    await m.shutdown()
    end=time.perf_counter()
    assert c.closed and m.budget.active==0 and m.budget.reserved==0
    if c.killed:
        assert c.cancelled and "alpha" not in m.parts
        before=c.region_tokens
        await asyncio.sleep(.01)
        assert before==c.region_tokens
        assert any(e.kind=="partial_output" for e in m.ledger.entries)
    useful=case not in {"runaway_repeat","stalled"}
    assert c.killed != useful
    assert c.completed == useful
    return dict(case=case,policy="local_guard",completed=c.completed,killed=c.killed,correct_stop=not useful and c.killed,
                false_stop=useful and c.killed,region_units=c.region_tokens,control_units=c.control_tokens,
                total_units=c.region_tokens+c.control_tokens,charged_units=m.budget.spent,
                requests=m.budget.requests,prompt_bytes=m.budget.prompt_bytes,
                local_ms=round((end-start)*1000,3),reason=c.kill_reason or "")

async def sibling():
    # Real shared budget/ledger/signal; one runaway and one productive region.
    b=ResourceBudget({"max_seconds":2,"max_output_tokens":40000})
    ledger=EvidenceLedger(); signal=ChangeSignal()
    bad=Client("runaway_repeat","local"); good=Client("productive_long","local")
    a=BrainPart(bad,"alpha",{"system":"test"},{},b,ledger,signal)
    z=BrainPart(good,"beta",{"system":"test"},{},b,ledger,signal)
    a.stimulate([{"type":"text","text":"find new evidence"}])
    z.stimulate([{"type":"text","text":"verify a long list"}])
    # Queue two further tasks, then kill alpha only.
    a.stimulate([{"type":"text","text":"follow up 1"}])
    a.stimulate([{"type":"text","text":"follow up 2"}])
    await asyncio.sleep(.035)
    assert a.turn_buffer.count("Repeated identical block.")>=3
    grave=a.kill("repetition detected")
    assert grave["discarded"]==2
    await asyncio.gather(a.task,z.task,return_exceptions=True)
    assert bad.cancelled and good.completed and not good.cancelled
    assert b.active==0 and b.reserved==0
    assert any(e.source=="alpha" and e.kind=="partial_output" for e in ledger.entries)
    assert any(e.source=="beta" and e.kind=="region_output" for e in ledger.entries)
    return bad.region_tokens,good.region_tokens,grave["discarded"]

async def main():
    rows=[]
    with contextlib.redirect_stdout(io.StringIO()):
        for _ in range(N):
            for case in SCENARIOS: rows.append(await local(case))
        isolated=await sibling()
    with (HERE/"local_runs.csv").open("w") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys());writer.writeheader();writer.writerows(rows)
    print("case, median synthetic total output units, median runtime charged units, median local ms, kills, completed")
    for case in SCENARIOS:
        rs=[r for r in rows if r["case"]==case]
        med=lambda k:statistics.median(r[k] for r in rs)
        print(f"{case:24} {med('total_units'):5.0f} {med('charged_units'):5.0f} {med('local_ms'):7.1f} {sum(r['killed'] for r in rs)}/{N} {sum(r['completed'] for r in rs)}/{N}")
    print(f"Concurrent isolation: runaway emitted {isolated[0]} units, good sibling completed {isolated[1]} units, {isolated[2]} queued tasks discarded; partial evidence retained; no leases leaked.")
    print("All local guard invariants passed.")
if __name__=="__main__":asyncio.run(main())
