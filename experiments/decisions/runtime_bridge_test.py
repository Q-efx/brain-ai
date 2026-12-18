"""Test-only bridge: a middleware decision cannot itself stop a BrainPart."""
import asyncio, contextlib, io, sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from lifecycle_probe import Fake, settle
from orchestrator import Consciousness
from test_pilot import fixture,PILOT
from middleware import Local,evaluate

class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_quarantine_then_host_approved_kill_isolates_region(self):
        c=Fake();m=Consciousness(c,{"system":"test","tools":[]},
             {"parts":[{"id":"suspect","system":"test"},{"id":"healthy","system":"test"}]})
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                m.execute("spawn_part",{"part":"suspect","instructions":"test faulty stream"})
                m.execute("spawn_part",{"part":"healthy","instructions":"test healthy stream"})
                await settle()
                suspect=m.parts["suspect"]
                snapshot=suspect.generation
                # Synthetic local event counter independently establishes a loop.
                decision=evaluate(fixture(PILOT["observed"][2]),Local(generation=snapshot,repeated_with_no_progress=True),requested_generation=snapshot)
                self.assertEqual(decision.action,"quarantine")
                self.assertEqual(c.live,2) # typed model recommendation did nothing
                # The host (or authorized overseer) checks current generation and
                # confirms quarantine before calling the real kill tool.
                self.assertEqual(m.parts["suspect"].generation,snapshot)
                self.assertIn("stopped",m.execute("kill_part",{"part":"suspect","reason":decision.reason}))
                await settle()
                self.assertEqual(c.live,1)
                self.assertIn("healthy",m.parts)
                self.assertTrue(any(e.source=="suspect" and e.kind=="partial_output" for e in m.ledger.entries))
                c.calls[1].release.set()
                await settle()
                self.assertEqual(c.live,0)
                self.assertTrue(any(e.source=="healthy" and e.kind=="region_output" for e in m.ledger.entries))
                self.assertEqual(m.budget.active,0)
        finally:
            await m.shutdown()
if __name__=="__main__":unittest.main(verbosity=2)
