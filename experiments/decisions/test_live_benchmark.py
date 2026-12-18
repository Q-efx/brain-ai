"""Offline regression checks for recorded real-call accounting; no key needed."""
import json, unittest
from live_benchmark import HERE, PILOT, POLICIES, packet, selected, summarize, estimated_usd

class TestLiveReplay(unittest.TestCase):
    def test_request_variants(self):
        c=PILOT["cases"][0]
        for kind in ("decision","decision_compact"):
            endpoint,body=packet(kind,c)
            self.assertEqual(endpoint,"/decisions")
            self.assertEqual([q["name"] for q in body["questions"]],["action","progress","loop","conflict","ready"])
            self.assertEqual(body["input"][0]["content"][0]["data"]["trace"],c["trace"])
        endpoint,body=packet("fast_none",c)
        self.assertEqual(endpoint,"/responses")
        self.assertEqual(body["reasoning"]["effort"],"none")
        self.assertFalse(body["store"])
    def test_recorded_raw_usage_replay(self):
        r=json.loads((HERE/"live-benchmark-results.json").read_text())
        self.assertEqual(len(r["calls"]),48)
        self.assertTrue(all(not c.get("error") for c in r["calls"]))
        for c in r["calls"]:
            u=c["usage"]
            self.assertEqual(u["input_tokens"]+u["output_tokens"],u["total_tokens"])
        rows=[selected(c,{r0["kind"]:r0 for r0 in r["calls"] if r0["id"]==c["id"]},p) for c in PILOT["cases"] for p in POLICIES]
        self.assertEqual(rows,r["paired_rows"])
        self.assertEqual(summarize(rows),r["summary"])
        gates={c["id"] for c in PILOT["cases"] if c.get("verified_complete")}
        self.assertTrue(all(x["calls"]==0 for x in rows if x["policy"].startswith("local_then") and x["id"] in gates))
    def test_optimization_replay(self):
        r=json.loads((HERE/"live-optimization-results.json").read_text())
        baseline=json.loads((HERE/"live-benchmark-results.json").read_text())
        self.assertEqual(len(r["calls"]),32)
        deep={c["id"]:c for c in baseline["calls"] if c["kind"]=="deep"}
        rows=[]
        for c in PILOT["cases"]:
            calls={x["kind"]:x for x in r["calls"] if x["id"]==c["id"]}
            mapping={"fast":calls["fast_none"],"decision":calls["decision_compact"],"deep":deep[c["id"]]}
            rows.extend(selected(c,mapping,p) for p in ("local_then_fast","local_then_decisions"))
        self.assertEqual(rows,r["paired_rows"])
        for s in r["summary"]:
            group=[x for x in rows if x["policy"]==s["policy"]]
            self.assertEqual(s["correct"],sum(x["action"]==x["expected"] for x in group))
            self.assertEqual(s["total_tokens"],sum(x["input_tokens"]+x["output_tokens"] for x in group))
            self.assertAlmostEqual(s["elapsed_ms"],sum(x["elapsed_ms"] for x in group))
            self.assertAlmostEqual(s["estimated_usd"],sum(x["estimated_usd"] for x in group))
    def test_refusal_is_terminal(self):
        c=PILOT["cases"][1]
        refusal={"kind":"fast","action":"hold","usage":{"input_tokens":10,"output_tokens":0},"elapsed_ms":1}
        row=selected(c,{"fast":refusal},"fast_json_router")
        self.assertEqual((row["calls"],row["action"]),(1,"hold"))
    def test_cost_not_assumed_for_caching(self):
        r={"kind":"decision","usage":{"input_tokens":100,"output_tokens":0,"input_tokens_details":{"cache_write_tokens":100}}}
        self.assertIsNone(estimated_usd(r))

if __name__=="__main__":unittest.main(verbosity=2)
