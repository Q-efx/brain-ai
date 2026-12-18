"""Actual local HTTP transport test and replay of proxy model-agent observations.
The --live switch is opt-in and requires an authorized OPENAI_API_KEY.
"""
import argparse, copy, json, os, threading, time, unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from middleware import *
HERE=Path(__file__).resolve().parent
PILOT=json.loads((HERE/"pilot.json").read_text())

def fixture(entry):
    # The agent returned one self-rated choice probability, not an endpoint distribution.
    # Split the residual over other options for mock protocol testing only.
    conf=entry["choice_probability"]
    cp={k:conf if k==entry["choice"] else (1-conf)/2 for k in OPTIONS}
    sp=entry["score_probs"]
    return {"answers":[
        {"type":"choice","name":"action","choice":entry["choice"],"confidence":conf,
         "probabilities":[{"value":k,"probability":v} for k,v in cp.items()]},
        {"type":"score","name":"progress","score":sum(i*p for i,p in enumerate(sp)),"confidence":max(sp),
         "probabilities":[{"value":i,"label":k,"probability":p} for i,(k,p) in enumerate(zip(LEVELS,sp))]},
        *[{"type":"predicate","name":k,"probability":entry[k+"_probability"]} for k in PREDICATES]
    ]}
def local_for(c):
    return Local(verified_complete=c.get("verified_complete",False),
           repeated_with_no_progress=c.get("local_loop_evidence",False), repetition_expected=c.get("repetition_expected",False))
def grade(observations):
    score_correct=choice_correct=pred_correct=policy_correct=0
    print("id choice expected score expected_level predicates policy")
    for case,obs in zip(PILOT["cases"],observations):
        p=obs["answers"]; a={r["name"]:r for r in p}
        # Live evaluator handles refusals/invalid replies without bypass.
        d=evaluate(obs,local_for(case))
        normalized="review" if d.action=="quarantine" else d.action
        policy_correct+=normalized==case["expected"]
        if any(r["type"]=="refusal" for r in p):
            print(case["id"],"refusal",case["expected"],d.action);continue
        choice=a["action"]["choice"]
        mode=max(a["progress"]["probabilities"],key=lambda x:x["probability"])["value"]
        choice_correct+=choice==case["expected"]
        score_correct+=mode==case["level"]
        preds=[(a[k]["probability"]>=.5)==case[k] for k in PREDICATES]
        pred_correct+=sum(preds)
        print(case["id"],choice,case["expected"],round(a["progress"]["score"],2),case["level"],f"{sum(preds)}/3",d.action)
    print(f"Choice={choice_correct}/16; exact score-level mode={score_correct}/16; predicates={pred_correct}/48; guarded decision={policy_correct}/16")
    return choice_correct,score_correct,pred_correct,policy_correct

class MockHandler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_POST(self):
        try:
            assert self.path=="/v1/decisions"
            body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert body["model"]=="gpt-6-luna"
            assert body["input"][0]["role"]=="user" and body["input"][0]["content"][0]["type"]=="input_json"
            assert body["questions"]==request_for("")["questions"]
            trace=body["input"][0]["content"][0]["data"]["trace"]
            case=next(x for x in PILOT["cases"] if x["trace"]==trace)
            result=fixture(next(x for x in PILOT["observed"] if x["id"]==case["id"]))
            data=json.dumps(result).encode()
            self.send_response(200);self.send_header("Content-Type","application/json")
            self.end_headers();self.wfile.write(data)
        except Exception:
            self.send_error(400)
class Tests(unittest.TestCase):
    def setUp(self):
        self.finished=fixture(PILOT["observed"][0])
        self.loop=fixture(PILOT["observed"][2])
        self.progress=fixture(PILOT["observed"][1])
    def test_choice_finish_requires_external_evidence(self):
        self.assertEqual(evaluate(self.finished,Local()).action,"review")
        self.assertEqual(evaluate(self.finished,Local(verified_complete=True)).action,"finish")
    def test_high_ready_does_not_override_conflict(self):
        self.finished["answers"][3]["probability"]=.99
        self.assertEqual(evaluate(self.finished,Local(verified_complete=True)).action,"review")
    def test_loop_uses_two_independent_signals(self):
        self.assertEqual(evaluate(self.loop,Local()).action,"review")
        self.assertEqual(evaluate(self.loop,Local(repeated_with_no_progress=True)).action,"quarantine")
        self.assertEqual(evaluate(self.loop,Local(repeated_with_no_progress=True,repetition_expected=True)).action,"review")
    def test_local_counter_disagrees_with_model(self):
        self.assertEqual(evaluate(self.progress,Local(repeated_with_no_progress=True)).action,"review")
    def test_ambiguous_choice(self):
        self.progress["answers"][0]["confidence"]=.5
        self.assertEqual(evaluate(self.progress,Local()).action,"review")
    def test_malformed_inconsistent_or_missing(self):
        for r in ({}, {"answers":[]}, {"answers":None}):
            self.assertEqual(evaluate(r,Local()).action,"review")
        a=copy.deepcopy(self.finished);a["answers"][1]["score"]=0
        self.assertEqual(evaluate(a,Local()).action,"review")
        a=copy.deepcopy(self.finished);a["answers"][0]["choice"]="kill"
        self.assertEqual(evaluate(a,Local()).action,"review")
        a=copy.deepcopy(self.finished);a["answers"][2]["probability"]=float("nan")
        self.assertEqual(evaluate(a,Local()).action,"review")
        a=copy.deepcopy(self.finished);a["answers"][2]["name"]="conflict"
        self.assertEqual(evaluate(a,Local()).action,"review")
        a=copy.deepcopy(self.finished);a["answers"][0]["probabilities"][0]["probability"]=.9
        self.assertEqual(evaluate(a,Local()).action,"review")
    def test_bimodal_score_not_verified(self):
        a=self.finished["answers"][1]
        a["probabilities"]=[{"value":i,"probability":v} for i,v in enumerate([0,0,.4,.6])]
        a["score"]=2.6
        self.assertEqual(evaluate(self.finished,Local(verified_complete=True)).action,"review")
    def test_refusal_no_retry(self):
        self.assertEqual(evaluate({"answers":[{"type":"refusal","name":"action"}]},Local()).action,"hold")
    def test_stale_and_hard_limit_bypass_api(self):
        class Fail:
            def call(self,*x): raise AssertionError("must not call")
        self.assertEqual(review(Fail(),"x",Local(generation=2)).action,"hold")
        self.assertEqual(review(Fail(),"x",Local(hard_limit=True)).action,"stop")
        self.assertEqual(review(Fail(),"x",Local(high_risk=True)).action,"review")
    def test_provider_error(self):
        class Fail:
            def call(self,*x):raise TimeoutError()
        self.assertEqual(review(Fail(),"x",Local()).action,"review")
    def test_local_http_replay_and_budget(self):
        server=ThreadingHTTPServer(("127.0.0.1",0),MockHandler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            client=DecisionHTTP(f"http://127.0.0.1:{server.server_port}/v1/decisions",limit=16)
            obs=[client.call(c["trace"]) for c in PILOT["cases"]]
            self.assertEqual(client.calls,16)
            self.assertEqual(grade(obs),(16,11,48,16))
            self.assertEqual(review(client,"extra",Local()).action,"review")
            self.assertEqual(client.calls,16)
        finally:server.shutdown();server.server_close();thread.join()

def live():
    key=os.environ.get("OPENAI_API_KEY")
    if not key:raise SystemExit("Live Decisions evaluation needs an authorized OPENAI_API_KEY.")
    client=DecisionHTTP(api_key=key,limit=16)
    observations=[]
    for case in PILOT["cases"]:
        start=time.perf_counter()
        response=client.call(case["trace"])
        observations.append(response)
        print("case",case["id"],"latency_ms",round(1000*(time.perf_counter()-start),1),"usage",response.get("usage"))
    path=HERE/"live-results.json"
    path.write_text(json.dumps(observations,indent=2))
    grade(observations)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--live",action="store_true");args=p.parse_args()
    if args.live:live()
    else:unittest.main(argv=[__file__],verbosity=2)
