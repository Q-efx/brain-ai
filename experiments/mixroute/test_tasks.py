"""No API requests. Transport is mocked only in unit tests."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import analysis_tasks as analysis
import audit_tasks
import meter
import methods
import players
import study
from score_tasks import score
from tasks_v1 import suite
from workbench import FLOWS, Workspace, compile_expr, public_check

CASES = {c.id:c for c in suite()}


def response(model, obj, n=94):
    return dict(model=model,usage=dict(prompt_tokens=n,completion_tokens=16,total_tokens=n+16),
                choices=[dict(message=dict(content=json.dumps(obj)),finish_reason="stop")])


def wire(path,body,key,**kwargs):
    if path.endswith("completions"):
        return response(body["model"],dict(ready=False,last_tested=3))
    opts = body["questions"]["action"]["criteria"]
    choice = "team" if "team" in opts else "review"
    usage = (dict(input_tokens=197,output_tokens=38) if body["model"]==meter.JEV else
             dict(total_input_tokens=193,total_output_tokens=0,total_tokens=193))
    return dict(usage=usage,model=body["model"],answers=dict(action=dict(
        type="choice",confidence=1,choice=choice,probabilities={k:int(k==choice) for k in opts})))


class Tasks(unittest.TestCase):
    def test_splits(self):
        main = [c for c in suite() if c.split=="heldout"]
        self.assertEqual(len(main),21)
        self.assertEqual(len({(c.category,c.difficulty) for c in main}),21)
        self.assertEqual(len(set(c.ticket.prompt for c in suite())),28)
        self.assertEqual(len(set(c.id for c in suite())),28)
        plan = study.design(suite())
        self.assertEqual([len(jobs) for p,jobs in plan],[35,539,98,63])
        self.assertEqual(study.schedule_rows(plan)[study.PREFIX:],study.schedule_rows(study.remaining()))
        for c in main:
            cells = {(arm,mode) for item,arm,mode,rep in plan[1][1] if c==item and arm in players.CORE}
            self.assertEqual(len(cells),18)
        for c in suite():
            self.assertEqual(set(vars(c.ticket)),{"prompt","keys","tool","subjective"})

    def test_reference_solutions_and_empty(self):
        for c in suite():
            answer = dict(c.expected)
            if c.ticket.subjective:
                answer["text"] = "Example"
            self.assertFalse(public_check(c.ticket,answer))
            self.assertEqual(score(c,answer,10,dict(faithful=True,complete=True,style=True))["quality"],1,c.id)
            self.assertFalse(score(c,{},0)["success"])
        self.assertFalse(score(CASES["p-noise"],dict(ready=0,last_tested=3),0)["success"])
        self.assertEqual(score(CASES["p-atlas"],dict(sources=["ZZ98"]),0)["hallucinations"],1)

    def test_public_pass_can_fail_hidden(self):
        for name,expr in (("credits",dict(cost="10")),("shards",dict(start="7",owner="0")),
                          ("p-box",dict(boxes="n//k")),("overlap",dict(overlaps="False"))):
            c = CASES[name]
            self.assertEqual(public_check(c.ticket,expr),"")
            self.assertFalse(score(c,expr,0)["success"])

    def test_constrained_interpreter(self):
        for expr in ("a.b","open('x')","f()","n**10000","n[0]","lambda: n","'s'","0.1","__import__('os')"):
            with self.assertRaises((SyntaxError,ValueError)):
                compile_expr("boxes",expr)
        repo = Workspace(CASES["shards"].ticket)
        self.assertIn("def owner",repo.step(dict(tool="read",file="lookup.py")))
        self.assertIn("unavailable",repo.step(dict(tool="read",file="../meter.py")))

    def test_faults_and_stalls(self):
        c = CASES["rebuild"]
        ws = Workspace(c.ticket)
        for name,reply in FLOWS["rebuild"]:
            self.assertFalse(score(c,c.expected,ws.pos)["success"])
            self.assertEqual(ws.step(dict(tool=name)),reply)
        self.assertEqual(ws.stalls,0)
        self.assertTrue(score(c,c.expected,ws.pos)["success"])
        for _ in range(3):
            ws.step(dict(tool="verify"))
        self.assertEqual(ws.stalls,3)

    def test_votes(self):
        for seq,pick in [([1,2,2],2),([1,2,3],1),([3,3,7],3)]:
            attempts = [SimpleNamespace(answer=x) for x in seq]
            self.assertEqual(methods.vote(attempts).answer,pick)

    @patch.dict("os.environ",{"MIXROUTE_API_KEY":"unpublished-test-marker"})
    def test_blind_grade_and_routing(self):
        c = CASES["p-dispatch"]
        row = dict(answer=dict(day="Monday",minutes_late=10,text="Friendly notice"),position=0,
                   candidates=[],intervened=False,usd=.0002,seconds=1,calls=1,arm="secret-arm")
        flags = dict(faithful=True,complete=True,style=True,invented=False)
        with patch("routers.post",return_value=response(meter.TERRA,flags)) as transport:
            result = audit_tasks.assess(meter.Account(),c,row)
            self.assertTrue(result["success"])
            self.assertGreater(result["all_usd"],result["usd"])
            sent = json.dumps(transport.call_args.args[1])
            self.assertNotIn("secret-arm",sent)
            self.assertNotIn("p-dispatch",sent)
            self.assertNotIn("minutes_late",sent)
            self.assertNotIn("Final JSON keys",sent)
        with patch.object(meter.Session,"decide",return_value=("direct",.95)), patch("routers.post",side_effect=wire):
            route = players.execute(c.ticket,"E","natural",meter.Account())
            self.assertEqual(route["route"],"direct")
            self.assertEqual(route["calls"],1)
        with patch.object(meter.Session,"decide",return_value=("accept",.99)), patch("routers.post",side_effect=wire):
            for name,expected in [("p-noise","accepted"),("p-dispatch","synthesis")]:
                route = players.execute(CASES[name].ticket,"D-Jev","natural",meter.Account())
                self.assertEqual(route["route"],expected)

    def test_protocol_is_consistent(self):
        import interface_test
        plan = json.loads((Path(__file__).parent/"plan.json").read_text(encoding="utf-8"))
        cases = [c for c in interface_test.fresh() if c.category=="autonomous"]
        phases = [dict(phase=k,of=len(j),unit="tasks") for k,j in interface_test.design(cases)]
        self.assertEqual([dict(phase="setup",of=1),*phases,dict(phase="review",of=2,unit="reviews"),
                          dict(phase="export",of=1)],plan["plan"])

    @patch.dict("os.environ",{"MIXROUTE_API_KEY":"unpublished-test-marker"})
    @patch("routers.post",side_effect=wire)
    def test_matched_effort(self,post):
        for arm,calls in zip(players.LOW,(1,2,4)):
            result = players.execute(CASES["p-noise"].ticket,arm,"natural",meter.Account())
            self.assertEqual(result["calls"],calls)
            self.assertTrue(all(c["effort"]=="low" and c["output_limit"]==1152 for c in result["trace"]))

    @patch.dict("os.environ",{"MIXROUTE_API_KEY":"unpublished-test-marker"})
    def test_isolated_failures_are_counted(self):
        acc = meter.Account()
        with patch("routers.post",side_effect=meter.Unavailable("http_400")):
            row = study.trial(acc,CASES["p-noise"],"A","natural",0,1,"comparison")
            self.assertTrue(analysis.service_failure(row))
            self.assertIsNone(analysis.summarise([row])["usd"])
            self.assertEqual(row["success"],0)
            self.assertFalse(acc.fatal)
            for _ in range(3):
                players.execute(CASES["p-noise"].ticket,"A","natural",acc)
            self.assertEqual(acc.fatal,"http_400")

    @patch.dict("os.environ",{"MIXROUTE_API_KEY":"unpublished-test-marker"})
    def test_strict_tool_turns_and_receipt(self):
        c = CASES["p-queue"]
        replies = [response(meter.LUNA,dict(tool=tool,bay="",seal=""))
                   for tool,_ in FLOWS["queue"]]+[response(meter.LUNA,dict(tool="final",**c.expected))]
        with patch("routers.post",side_effect=replies) as post:
            row = players.execute(c.ticket,"A","natural",meter.Account())
            self.assertEqual(row["position"],4)
            self.assertEqual(row["answer"],c.expected)
            spec = post.call_args_list[0].args[1]["response_format"]["json_schema"]
            self.assertTrue(spec["strict"])
            self.assertEqual(spec["schema"]["required"],["tool","bay","seal"])
            self.assertNotIn("C17",json.dumps(spec))

    @patch.dict("os.environ",{"MIXROUTE_API_KEY":"unpublished-test-marker"})
    def test_throttle_and_cost_accounting(self):
        c = CASES["p-stock"]
        acc = meter.Account()
        with patch("routers.post",side_effect=[meter.routers.Throttled(30),response(meter.LUNA,c.expected)]), \
                patch("meter.time.monotonic",side_effect=[0,0,0,1,1,31]),patch("meter.time.sleep") as sleep:
            row = players.execute(c.ticket,"A","natural",acc)
            sleep.assert_called_once_with(29)
            self.assertEqual(row["calls"],2)
            self.assertEqual(row["retries"],1)
            self.assertEqual(row["answer"],c.expected)
            self.assertIsNone(row["usd"])
            self.assertGreater(row["reserved_unknown_usd"],0)
            self.assertAlmostEqual(acc.charged,row["known_usd"]+row["reserved_unknown_usd"])
        acc = meter.Account()
        with patch("routers.post",side_effect=meter.Unavailable("account_limit")) as post:
            players.execute(c.ticket,"A","natural",acc)
            self.assertEqual(post.call_count,1)
            self.assertEqual(acc.fatal,"account_limit")

    def test_rate_limit_outside_trial(self):
        acc = meter.Account()
        acc.starts.extend([0]*(meter.RPM-15))
        with patch("meter.time.monotonic",side_effect=[1,1,61]),patch("meter.time.sleep") as sleep:
            self.assertEqual(acc.pace(admit=True),60)
            sleep.assert_called_once()
            self.assertFalse(acc.starts)

    @patch.dict("os.environ",{"MIXROUTE_API_KEY":"unpublished-test-marker"})
    @patch("routers.post",side_effect=wire)
    def test_treatments_and_no_leakage(self,post):
        c = CASES["p-noise"]
        counts = dict(A=1,B=2,C=4,Vote=3,Critic=3,E=6,Reason=1,NoSupervisor=3)
        for arm in players.CORE+players.CONTROLS+players.ABLATE:
            post.reset_mock()
            acc = meter.Account()
            r = players.execute(c.ticket,arm,"natural",acc)
            self.assertEqual(r["answer"],c.expected,arm)
            self.assertEqual(post.call_count,r["calls"])
            self.assertEqual(post.call_count,counts.get(arm,post.call_count))
            self.assertAlmostEqual(r["usd"],acc.charged)
            self.assertAlmostEqual(acc.held,0)
            self.assertNotIn("unpublished-test-marker",json.dumps(r))
            sent = json.dumps(post.call_args_list[0].args[1])
            for marker in ("p-noise","expected","last_tested\": 3","adversarial","difficulty"):
                self.assertNotIn(marker,sent)
            if arm=="Reason":
                self.assertEqual(r["trace"][0]["effort"],"low")
            if arm=="E":
                self.assertTrue(r["recruited"])
            if arm=="Critic":
                self.assertEqual([x["role"] for x in r["trace"]],["worker","critic","revision"])

    @patch.dict("os.environ",{"MIXROUTE_API_KEY":"unpublished-test-marker"})
    def test_cap_missing_usage_and_refusal(self):
        c = CASES["p-stock"]
        with patch("routers.post") as post:
            account = meter.Account(1e-8)
            row = players.execute(c.ticket,"C","natural",account)
            self.assertEqual(row["error"],"limit")
            post.assert_not_called()
            for mode in ("money","tokens"):
                s = meter.Session(meter.Account(),mode,c.ticket)
                with self.assertRaises(meter.Limit):
                    s.reserve(meter.LUNA,99999,384,"blocked")
            post.return_value = {"choices":[]}
            acc = meter.Account()
            r = players.execute(c.ticket,"A","natural",acc)
            self.assertEqual(acc.fatal,"usage_missing")
            self.assertIsNone(r["usd"])
            self.assertGreater(acc.charged,0)
            refused = response(meter.LUNA,{})
            refused["choices"][0]["message"]["refusal"] = True
            post.return_value = refused
            r = players.execute(c.ticket,"B","natural",meter.Account())
            self.assertEqual(r["error"],"refused")
            self.assertEqual(r["calls"],1)

    @patch.dict("os.environ",{"MIXROUTE_API_KEY":"unpublished-test-marker"})
    @patch("routers.post",side_effect=wire)
    def test_paired_statistics_and_exports(self,post):
        rows = [study.trial(meter.Account(),CASES[j],a,"natural",0,i,"pilot")
                for i,j in enumerate(("p-noise","p-box")) for a in ("A","B")]
        summary,comp,_,_ = analysis.tables(rows)
        self.assertEqual(comp[0]["discordant"],0)
        self.assertEqual(comp[0]["n"],2)
        self.assertEqual(comp[0]["exact_p"],1.)
        self.assertEqual(summary[0]["cost_per_success"],sum(r["usd"] for r in rows if r["arm"]=="A"))
        self.assertTrue(all(x["quality"]==0 for x in rows if x["id"]=="p-box"))
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            analysis.export(folder,rows,[])
            self.assertTrue((folder/"dev.html").exists())
            self.assertNotIn("__ORX_CHART_DATA__",(folder/"dev.html").read_text(encoding="utf-8"))
            self.assertEqual(len(json.loads((folder/"results.json").read_text())),4)
