from unittest import TestCase
from unittest.mock import patch
from collections import Counter
import meter, players, validation
from score_tasks import score,hidden
from tasks_v1 import suite
from validation_tasks import fresh
from workbench import FLOWS,Workspace,SMOKE,public_check
from test_tasks import response,wire


class Validation(TestCase):
    def setUp(self):
        self.items=fresh()
        self.by_id={c.id:c for c in self.items}

    def test_cells(self):
        self.assertEqual(len(self.items),105)
        self.assertEqual(len(self.by_id),105)
        self.assertEqual(len(set(c.ticket.prompt for c in self.items+suite())),133)
        self.assertFalse(set(self.by_id)&{c.id for c in suite()})
        self.assertEqual(Counter(Counter((c.category,c.difficulty) for c in self.items).values()),{5:21})
        jobs,checks=validation.design(self.items)
        self.assertEqual(len(jobs[1]),525)
        self.assertEqual(len(checks[1]),50)
        for start in range(0,525,5):
            block=jobs[1][start:start+5]
            self.assertEqual(len({j[0].id for j in block}),1)
            self.assertEqual({j[1] for j in block},set(validation.PRIMARY))
        self.assertEqual(len({(c.category,c.difficulty) for c,a,*_ in checks[1] if a=="Sol"}),21)

    def test_answers(self):
        for c in self.items:
            result=dict(c.expected)
            if c.ticket.subjective:
                result["text"]="Example."
            self.assertFalse(public_check(c.ticket,result),c.id)
            self.assertEqual(score(c,result,25,dict(faithful=True,complete=True,style=True))["quality"],1,c.id)
            self.assertFalse(score(c,{},0)["success"],c.id)
            if c.ticket.tool=="test":
                for k in c.ticket.keys:
                    self.assertGreater(len(hidden(k)),100 if k!="fee" else 60)
                    self.assertNotIn(SMOKE[k][0],{args for args,y in hidden(k)})
                    self.assertFalse(score(c,{**result,k:str(SMOKE[k][1])},0)["success"],c.id)

    def test_each_workflow_is_reachable(self):
        for c in self.items:
            if c.category!="autonomous":
                continue
            ws = Workspace(c.ticket)
            for op,reply in FLOWS[c.ticket.tool]:
                self.assertNotIn(op,("final",""))
                self.assertFalse(score(c,c.expected,ws.pos)["success"])
                self.assertEqual(ws.step({"tool":op}),reply)
            self.assertTrue(score(c,c.expected,ws.pos)["success"])
            self.assertLess(ws.pos,8)
            with patch.dict("os.environ",{"MIXROUTE_API_KEY":"test-marker"}),patch("routers.post",return_value=
                        response(meter.LUNA,{"tool":"final",**c.expected})) as req:
                s=meter.Session(meter.Account(),"natural",c.ticket)
                self.assertEqual(s.chat("worker",[]),c.expected)
                props=req.call_args.args[1]["response_format"]["json_schema"]["schema"]["properties"]
                for key,val in c.expected.items():
                    self.assertEqual(props[key]["type"],"string" if isinstance(val,str) else "integer",c.id)

    @patch.dict("os.environ",{"MIXROUTE_API_KEY":"test-marker"})
    @patch("routers.post",side_effect=wire)
    def test_routing(self,post):
        row=players.execute(self.by_id["train"].ticket,"Route","natural",meter.Account())
        self.assertEqual([x["model"] for x in row["trace"]],[meter.JEV,meter.SOL])
        self.assertTrue(row["recruited"])

    def test_workspace_notice(self):
        c=self.by_id["cafe"]
        def complete(session,role,messages,*args,**kwargs):
            if role=="coordinate":
                return {"primary":"check","audit":"verify"}
            if role=="supervisor":
                self.assertEqual("Workspace state:" in messages[-1]["content"],session.test_notice)
                return c.expected.copy()
            pos=len(messages)//2-1
            if pos<2:
                return dict(tool=FLOWS[c.ticket.tool][pos][0])
            return c.expected.copy()
        for arm,notice in [("LowC",True),("OldC",False)]:
            with patch.object(meter.Session,"chat",complete),patch.object(meter.Session,"test_notice",notice,create=True):
                row=players.execute(c.ticket,arm,"natural",meter.Account())
                self.assertEqual(row.get("closure_shown",False),notice)
                self.assertEqual(row["position"],2)
