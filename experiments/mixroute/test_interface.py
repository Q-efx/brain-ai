from itertools import product
from unittest import TestCase
from unittest.mock import patch
from analysis_tasks import interface_effect
from interface_test import ARMS, MODES, design
from meter import Account, Session, limits
from players import execute
from validation_tasks import fresh
from workbench import FLOWS, Workspace


class Interface(TestCase):
    def setUp(self):
        self.cases = [c for c in fresh() if c.category=="autonomous"]

    def test_schedule(self):
        jobs = design(self.cases)[0][1]
        self.assertEqual(len(jobs),120)
        self.assertEqual(jobs,design(self.cases)[0][1])
        self.assertEqual(len({(c.id,a,m) for c,a,m,_ in jobs}),120)
        for i in range(0,120,8):
            block = jobs[i:i+8]
            self.assertEqual(len({c.id for c,a,m,r in block}),1)
            self.assertEqual({(a,m) for c,a,m,r in block},set(product(ARMS,MODES)))
            for c,a,m,r in block:
                self.assertEqual(limits(m,c.ticket),limits("natural",c.ticket))

    def test_exact_next_names_only(self):
        for c in self.cases:
            flow = FLOWS[c.ticket.tool]
            before,after = Workspace(c.ticket),Workspace(c.ticket,explicit=True)
            self.assertEqual(before.step({"tool":"bad"}),after.step({"tool":"bad"}))
            for i,(op,reply) in enumerate(flow):
                self.assertEqual(before.step({"tool":op}),reply)
                suffix = '\nNext tool value = "'+flow[i+1][0]+'"' if i+1<len(flow) else ""
                self.assertEqual(after.step({"tool":op}),reply+suffix)
                self.assertEqual(before.pos,after.pos)

    def test_wire_crosses_only_after_step(self):
        c = self.cases[0]
        def responder(session,role,messages,*args):
            if len(messages)==2:
                self.assertEqual(messages[1]["content"],c.ticket.request())
                return {"tool":"directory"}
            self.assertEqual("Next tool value" in messages[-1]["content"],session.mode=="explicit")
            return {}
        with patch.object(Session,"chat",responder):
            for m in MODES:
                execute(c.ticket,"LowA",m,Account())

    def test_effect_sign_and_missing_block(self):
        rows = [dict(id=i,arm=a,mode=m,success=int(a=="E" or m=="explicit"),quality=1,
                     seconds=1,calls=1,usd=.01) for i,a,m in product(["i","j"],ARMS,MODES)]
        result = interface_effect(rows[:-1])
        self.assertEqual(result["change_by_task"],{"i":-1})
        self.assertEqual(result["change"],-1)
        self.assertEqual(result["effects"]["LowA"]["wins"],1)
        self.assertEqual(result["effects"]["E"]["wins"],0)
        with self.assertRaises(ValueError):
            interface_effect(rows+rows[:1])
