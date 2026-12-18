"""Integration and component tests using fake APIs; never contact a provider."""
import asyncio
import contextlib
import io
import json
from pathlib import Path
import sys
import types
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lifecycle_probe import Fake  # imports real orchestrator with optional SDK stub
from orchestrator import Consciousness, run_loop
from runtime_support import ResourceBudget, BudgetExhausted, EvidenceLedger, parse_route


def response(payload="", refusal=False, tokens=10):
    return types.SimpleNamespace(stop_reason="refusal" if refusal else "end_turn",
        content=[types.SimpleNamespace(type="text", text=payload)],
        usage=types.SimpleNamespace(output_tokens=tokens))

def decision(action="delegate", part="alpha", confidence=.95, risk="low"):
    return json.dumps(dict(action=action, part=part, instructions="handle this",
                           confidence=confidence, risk=risk))

class Client(Fake):
    def __init__(self, routes=()):
        super().__init__()
        self.routes = list(routes)
        self.fast_calls = []
        self.slow_calls = []
        self.beta = types.SimpleNamespace(messages=types.SimpleNamespace(create=self.slow))
    async def create(self, **kw):
        self.fast_calls.append(kw)
        item = self.routes.pop(0) if self.routes else decision("observe")
        return item if not isinstance(item, str) else response(item)
    async def slow(self, **kw):
        self.slow_calls.append(kw)
        return response("")

def mind(routes=(), **budget):
    c = Client(routes)
    m = Consciousness(c, {"system":"test","tools":[], "router":{"enabled":True},
                       "budget":budget}, {"parts":[{"id":"alpha","system":"test"},
                                                  {"id":"beta","system":"test"}],
                                         "defaults":{"mailbox_limit":2}})
    return c,m

def stim(text):
    return [{"type":"text","text":text}]

async def until(predicate):
    for _ in range(100):
        if predicate(): return
        await asyncio.sleep(.005)
    raise AssertionError("timed out")

class Components(unittest.TestCase):
    def test_budget_reserves_and_reconciles(self):
        b=ResourceBudget({"max_output_tokens":30,"max_requests":3})
        a=b.claim(20, "x"); z=b.claim(20, "x")
        self.assertEqual((a.tokens,z.tokens,b.remaining_output),(20,10,0))
        with self.assertRaises(BudgetExhausted): b.claim(1,"x")
        a.close(response(tokens=5)); a.close()
        self.assertEqual((b.spent,b.reserved,b.active,b.remaining_output),(5,10,1,15))
        z.close() # Unknown/canceled usage charged in full
        self.assertEqual((b.spent,b.reserved,b.active),(15,0,0))
        t=b.claim(15,"x"); t.close()
        with self.assertRaises(BudgetExhausted): b.claim(1,"x")

    def test_byte_and_time_limits(self):
        now=[0.]
        b=ResourceBudget({"max_prompt_bytes":10,"max_total_prompt_bytes":10,
                          "max_seconds":2}, clock=lambda:now[0])
        with self.assertRaises(BudgetExhausted): b.claim(1,"x"*20)
        a=b.claim(1,"123456");a.close()
        with self.assertRaises(BudgetExhausted): b.claim(1,"x")
        self.assertEqual(b.requests,1)
        now[0]=3
        self.assertTrue(b.exhausted)

    def test_concurrency_reserves_control_headroom(self):
        b=ResourceBudget({"max_regions":1,"max_inflight":2})
        one=b.claim(10,"x",role="region")
        with self.assertRaises(BudgetExhausted): b.claim(10,"x",role="region")
        two=b.claim(10,"x")
        with self.assertRaises(BudgetExhausted): b.claim(10,"x")
        self.assertEqual(b.active,2)
        one.close(); two.close()
        self.assertEqual(b.active,0)

    def test_invalid_budget_concurrency(self):
        with self.assertRaises(ValueError):
            ResourceBudget({"max_regions":3,"max_inflight":3})

    def test_ledger_bounds_and_refs(self):
        l=EvidenceLedger(2,5)
        a=l.add("stdin","perception","abcdef")
        b=l.add("alpha","region_output","abc")
        self.assertEqual(a.text,"abcde")
        with self.assertRaises(ValueError): l.add("c","contradicts","x")
        c=l.add("c","contradicts","no",.5,[a.id])
        self.assertEqual([x.id for x in l.entries],[b.id,c.id])
        with self.assertRaises(ValueError): l.add("c","supports","x",.5,[a.id])
        with self.assertRaises(ValueError): l.add("c","hypothesis","x",float("nan"))
        self.assertIn("untrusted claims",l.render())

    def test_router_validates(self):
        self.assertEqual(parse_route(decision(),["alpha"],.85,True).action,"delegate")
        for bad in ["not json", "[]", decision(confidence=.5), decision(risk="high"),
                    decision(part="invented"), decision("observe"), decision(confidence=True)]:
            self.assertEqual(parse_route(bad,["alpha"],.85,True).action,"escalate")
        self.assertEqual(parse_route(decision("observe"),["alpha"],.85,False).action,"observe")

class Integration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.minds=[]
    async def asyncTearDown(self):
        for m in self.minds: await m.shutdown()
    def new(self,*args,**kw):
        c,m=mind(*args,**kw);self.minds.append(m);return c,m

    async def test_confident_fast_path(self):
        c,m=self.new([decision()])
        await m.tick(stim("ordinary input"))
        await until(lambda:len(c.calls)==1)
        self.assertEqual(len(c.slow_calls),0)
        self.assertEqual(m.route_counts["delegate"],1)
        self.assertIn("ordinary input",str(c.calls[0].kwargs["messages"]))
        self.assertEqual(m.budget.requests,2) # router and region

    async def test_uncertainty_escalates_and_observe_is_internal_only(self):
        c,m=self.new([decision(confidence=.5),decision("observe"),decision("observe")])
        await m.tick(stim("ambiguous"))
        await m.tick(stim("cannot ignore"))
        await m.tick([],["completion"])
        self.assertEqual(len(c.slow_calls),2)
        self.assertEqual(m.route_counts["escalate"],2)
        self.assertEqual(m.route_counts["observe"],1)
        self.assertEqual(len(c.calls),0)

    async def test_refusal_not_retried(self):
        c,m=self.new([response("refusal",refusal=True)])
        await m.tick(stim("input"))
        self.assertEqual((len(c.slow_calls),len(c.calls),m.route_counts["refusal"]),(0,0,1))

    async def test_mailbox_fifo_backpressure_and_ledger(self):
        c,m=self.new()
        self.assertIn("running",m._do_spawn_part({"part":"alpha","instructions":"job 1"}))
        await until(lambda:len(c.calls)==1)
        self.assertIn("queued",m._do_send_to_part({"part":"alpha","message":"job 2"}))
        self.assertIn("queued",m._do_send_to_part({"part":"alpha","message":"job 3"}))
        self.assertIn("full",m._do_send_to_part({"part":"alpha","message":"job 4"}))
        self.assertEqual(len(c.calls),1)
        self.assertFalse(c.calls[0].closed.is_set())
        c.calls[0].release.set()
        await until(lambda:len(c.calls)==2)
        self.assertIn("job 2",str(c.calls[1].kwargs["messages"][-1]))
        self.assertIn("partial-1-complete",str(c.calls[1].kwargs["messages"][-1]))
        c.calls[1].release.set()
        await until(lambda:len(c.calls)==3)
        self.assertIn("job 3",str(c.calls[2].kwargs["messages"][-1]))
        self.assertNotIn("job 4",str(c.calls[2].kwargs["messages"]))
        self.assertTrue(any(e.kind=="region_output" for e in m.ledger.entries))

    async def test_region_limit_and_unknown_region(self):
        c,m=self.new([],max_regions=1,max_inflight=2)
        m._do_spawn_part({"part":"alpha","instructions":"first"})
        self.assertIn("error",m._do_spawn_part({"part":"beta","instructions":"second"}))
        self.assertIn("error",m._do_spawn_part({"part":"fake","instructions":"third"}))
        await until(lambda:len(c.calls)==1)

    async def test_shared_budget_blocks_slow_fallback(self):
        c,m=self.new([decision("escalate")],max_requests=1)
        await m.tick(stim("hard"))
        self.assertEqual((len(c.fast_calls),len(c.slow_calls)),(1,0))
        self.assertEqual(m.budget.active,0)

    async def test_urgent_preemption_charges_cancel(self):
        c,m=self.new()
        m._do_spawn_part({"part":"alpha","instructions":"job"})
        await until(lambda:len(c.calls)==1)
        m._do_send_to_part({"part":"alpha","message":"urgent","interrupt":True})
        await until(lambda:len(c.calls)==2)
        self.assertTrue(c.calls[0].closed.is_set())
        self.assertEqual(m.budget.spent,c.calls[0].kwargs["max_tokens"])
        self.assertEqual(c.peak,1)
        self.assertIn("Generation interrupted",str(c.calls[1].kwargs["messages"]))
        self.assertTrue(any(e.kind=="partial_output" for e in m.ledger.entries))

    async def test_supervisor_evidence_visible_across_regions(self):
        c,m=self.new()
        original=m.ledger.add("stdin","perception","observation")
        result=m.execute("record_evidence",{"kind":"supports","text":"tentative interpretation",
                                              "confidence":.4,"references":[original.id]})
        self.assertIn("Recorded",result)
        self.assertIn("error",m.execute("record_evidence",{"kind":"perception","text":"invented"}))
        m._do_spawn_part({"part":"beta","instructions":"consider evidence"})
        await until(lambda:len(c.calls)==1)
        self.assertIn("tentative interpretation",str(c.calls[0].kwargs["messages"]))
        self.assertEqual(m.ledger.entries[-1].references,(original.id,))

    async def test_kill_clears_queued_work(self):
        c,m=self.new()
        m._do_spawn_part({"part":"alpha","instructions":"job"})
        await until(lambda:len(c.calls)==1)
        m._do_send_to_part({"part":"alpha","message":"queued job"})
        stop=m._do_kill_part({"part":"alpha","reason":"obsolete plan"})
        self.assertIn("Discarded 1",stop)
        await until(lambda:c.live==0)
        self.assertEqual(len(c.calls),1)
        self.assertEqual(m.budget.active,0)

    async def test_event_loop_wakes_for_completed_region(self):
        c,m=self.new([decision(),decision("observe"),decision("observe")])
        q=asyncio.Queue(8)
        task=asyncio.create_task(run_loop(m,q,debounce=.005,watchdog=10))
        await q.put("first")
        await until(lambda:len(c.calls)==1)
        await until(lambda:len(c.fast_calls)>=2) # first output, not watchdog
        c.calls[0].release.set()
        await until(lambda:len(c.fast_calls)>=3) # completion, even when idle
        self.assertTrue(any("alpha:complete" in str(x["messages"]) for x in c.fast_calls))
        await q.put(None)
        await asyncio.wait_for(task,1)
        self.assertEqual(m.budget.active,0)

    async def test_session_deadline_closes_active_stream(self):
        c,m=self.new([decision()],max_seconds=.10)
        m._do_spawn_part({"part":"alpha","instructions":"job"})
        await until(lambda:len(c.calls)==1)
        q=asyncio.Queue()
        await asyncio.wait_for(run_loop(m,q,debounce=0,watchdog=10),1)
        self.assertTrue(c.calls[0].closed.is_set())
        self.assertEqual(m.budget.active,0)

if __name__=="__main__":
    with contextlib.redirect_stdout(io.StringIO()):
        unittest.main(verbosity=2)
