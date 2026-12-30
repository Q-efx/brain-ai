from unittest import TestCase
from unittest.mock import patch
from analysis_tasks import tables
from effort import design, probe, usage
from meter import Account, LUNA
from study import trial
from validation_tasks import fresh
from test_tasks import response


class Effort(TestCase):
    def test_schedule(self):
        cases = fresh()
        for higher,count in (("HighA",3),("MediumA",3),(None,2)):
            jobs = design(cases,higher)[0][1]
            self.assertEqual(len(jobs),105*count)
            self.assertEqual(jobs,design(cases,higher)[0][1])
            self.assertEqual(len({(c.id,a) for c,a,m,r in jobs}),len(jobs))
            for i in range(0,len(jobs),count):
                self.assertEqual(len({c.id for c,a,m,r in jobs[i:i+count]}),1)

    @patch.dict("os.environ",{"MIXROUTE_API_KEY":"test-marker"})
    def test_identical_requests_except_effort(self):
        case = fresh()[0]
        rows,bodies = [],[]
        for arm,setting in [("NoneA","none"),("LowA","low"),("HighA","high"),("MediumA","medium")]:
            with patch("routers.post",return_value=response(LUNA,case.expected)) as wire:
                row = trial(Account(),case,arm,"natural",0,len(rows)+1,"effort")
                body = wire.call_args.args[1].copy()
                self.assertEqual(body.pop("reasoning_effort"),setting)
                self.assertEqual(body["max_completion_tokens"],1152)
                bodies.append(body)
                rows.append(row)
        self.assertTrue(all(b==bodies[0] for b in bodies))
        pairs = tables(rows[:3])[1]
        self.assertEqual({(p["arm"],p["reference"])for p in pairs},
                         {("HighA","LowA"),("HighA","NoneA"),("LowA","NoneA")})

    def test_probe_does_not_select_by_score(self):
        with patch("effort.trial",return_value=dict(error="",success=0)):
            self.assertEqual(probe(Account())[0],"HighA")
        with patch("effort.trial",side_effect=[dict(error="http_400_reasoning"),dict(error="")]):
            self.assertEqual(probe(Account())[0],"MediumA")
        with patch("effort.trial",return_value=dict(error="http_400_reasoning")):
            self.assertIsNone(probe(Account())[0])

    def test_reasoning_missing_versus_zero(self):
        result = usage([dict(arm="X",trace=[{},dict(reasoning=0),dict(reasoning=3)])])["X"]
        self.assertEqual((result["positive_tasks"],result["positive_calls"],result["missing_reasoning"],
                          result["reasoning_tokens"]),(1,1,1,3))
