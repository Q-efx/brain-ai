"""Protocol, supervision, leakage and accounting checks. No external traffic."""
from contextlib import redirect_stdout
from io import StringIO
import json
from unittest import TestCase
from unittest.mock import patch

import benchmark as b
import routers as r


def chat(text, finish="stop"):
    return {"choices": [{"message": {"content": text}, "finish_reason": finish}]}


def decision():
    return {"answers": [
        {"name": "action", "type": "choice", "choice": "finish", "confidence": .95,
         "probabilities": [{"value": k, "probability": .95 if k == "finish" else .025}
                           for k in r.OPTIONS]},
        {"name": "progress", "type": "score", "score": 3, "confidence": 1,
         "probabilities": [{"value": k, "probability": int(k == 3)} for k in range(4)]},
        *[{"name": p, "type": "predicate", "probability": int(p == "ready")}
          for p in r.PREDICATES]
    ]}


class Routing(TestCase):
    def test_blind_packets(self):
        for c in b.cases():
            for variant, model in r.MODELS.items():
                path, body = r.packet(variant, c["trace"])
                self.assertEqual(body["model"], model)
                self.assertLess(len(json.dumps(body).encode()), 6000)
                data = {"trace": c["trace"]}
                if path.endswith("completions"):
                    self.assertEqual(json.loads(body["messages"][1]["content"]), data)
                elif model in (r.GEMINI, r.GEMINI1):
                    self.assertEqual(json.loads(body["input"]), data)
                    self.assertEqual(len(body["questions"]), 1 if variant == "gemini_choice" else 5)
                    if model == r.GEMINI1:
                        self.assertEqual(body["questions"], r.packet("gemini_five", c["trace"])[1]["questions"])
                elif model == r.JEV:
                    self.assertEqual(path, "/v1/systemone")
                    self.assertIn(body["state"], (data, c["trace"], json.dumps(data, ensure_ascii=False), json.dumps(data)))
                    self.assertEqual(len(body["questions"]), 1 if variant == "jev_choice" else 5)
                else:
                    self.assertEqual(body["input"][0]["content"][0]["data"], data)
                    self.assertEqual(len(body["questions"]), 1 if variant == "luna_choice" else 5)

    def test_jev_five_includes_yes_probabilities_without_confidence(self):
        body = {"answers": {
            "action": {"type": "choice", "choice": "continue", "confidence": .95,
                       "probabilities": {"continue": .98, "review": .01, "finish": .01}},
            "progress": {"type": "score", "score": 2, "confidence": .99,
                         "probabilities": {"0": 0, "1": 0, "2": 1, "3": 0}},
            **{p: {"type": "noul", "noul": .01} for p in r.PREDICATES}}}
        with patch.object(r, "post", return_value=body):
            prediction = r.predict("jev_five", "Test", r.Local(), "dummy")
            self.assertEqual((prediction["level"], prediction["guarded"]), (2, "continue"))

    def test_single_gemini_answer(self):
        body = {"answers": {"action": {"type": "choice", "choice": "continue",
                "confidence": .7, "probabilities": {"continue": .7, "review": .3, "finish": 0}}}}
        with patch.object(r, "post", return_value=body):
            prediction = r.predict("gemini_choice", "Test", r.Local(), "dummy")
            self.assertEqual((prediction["raw"], prediction["guarded"]), ("continue", "review"))
            self.assertTrue(r.predict("gemini_five", "Test", r.Local(), "dummy")["invalid"])

    def test_hold_refusal(self):
        for variant in ["luna_five", "luna_choice"]:
            self.assertEqual(r.parse(variant, {"answers": [{"type": "refusal"}]},
                                     r.Local())["guarded"], "hold")
        refused = chat(None, "content_filter")
        self.assertEqual(r.parse("luna_json", refused, r.Local())["guarded"], "hold")

    def test_invalid_is_never_a_correct_review(self):
        for bad in [chat('{}'), chat('{"action":"review","confidence":true}'),
                    chat('{"action":"review","confidence":NaN}'),
                    chat('{"action":"review","confidence":1,"confidence":0}'),
                    chat('{"action":"review","confidence":1}', "length")]:
            with patch.object(r, "post", return_value=bad):
                row = r.predict("luna_json", "trace", r.Local(), "dummy")
                self.assertEqual((row["raw"], row["guarded"]), ("invalid", "hold"))

    def test_guard_does_not_change_raw_answer(self):
        for v in ("luna_choice", "luna_five"):
            data = decision()
            if v == "luna_choice":
                data["answers"] = data["answers"][:1]
            for verified, expected in ((True, "finish"), (False, "review")):
                row = r.parse(v, data, r.Local(verified_complete=verified))
                self.assertEqual((row["raw"], row["guarded"]), ("finish", expected))
        data = decision()
        data["answers"][3]["probability"] = .9
        self.assertEqual(r.parse("luna_five", data, r.Local(verified_complete=True))["guarded"],
                         "review")

    def test_local_does_not_network(self):
        with patch.object(r, "post", side_effect=AssertionError):
            for state, expected in ((r.Local(), "continue"),
                                    (r.Local(verified_complete=True), "finish"),
                                    (r.Local(repeated_with_no_progress=True), "review"),
                                    (r.Local(repeated_with_no_progress=True,
                                             repetition_expected=True), "continue")):
                self.assertEqual(r.predict("local", "finish", state, None)["raw"], expected)

    def test_pair_and_usage_accounting(self):
        cases = [c for c in b.cases() if c["pair"] == "b1"]
        rows = [b.score(c, dict(raw="finish", guarded=c["expected"], input_tokens=100,
                                output_tokens=0, list_usd=.00001, ms=50)) for c in cases]
        s = b.summary(rows, True)
        self.assertEqual((s["correct"], s["guarded_correct"], s["pairs_correct"]), (1, 2, 0))
        self.assertEqual((s["raw_false_finish"], s["guarded_false_finish"]), (1, 0))
        self.assertEqual((s["calls"], s["gated_calls"], s["gated_input_tokens"]), (2, 1, 100))
        del rows[0]["input_tokens"]
        self.assertNotIn("list_usd", b.summary(rows, True))
        self.assertEqual(r.tokens(r.LUNA, {"prompt_tokens": 100, "completion_tokens": 20})["list_usd"],
                         .00002)
        self.assertFalse(r.tokens(r.GEMINI, {"input_tokens": 100}))

    @patch("routers.http.client.HTTPSConnection")
    def test_no_retry_redirect_or_error_body_disclosure(self, conn):
        response = conn.return_value.getresponse.return_value
        response.status = 307
        with self.assertRaisesRegex(r.Unavailable, "^http_307$"):
            r.post("/v1/decisions", {}, "dummy")
        conn.assert_called_once_with("api.mixroute.ai", timeout=40)
        conn.return_value.request.assert_called_once()
        response.read.assert_not_called()
        conn.return_value.close.assert_called_once()

    @patch("routers.post")
    def test_provider_error_stops_whole_arm(self, post):
        post.side_effect = r.Unavailable("http_429")
        original = b.Path.read_text

        def variant(path, **kw):
            if path.name == "variant.json":
                return '{"variant":"luna_json"}'
            return original(path, **kw)

        with patch.object(b.Path, "read_text", variant), patch.dict(b.os.environ, {
                "MIXROUTE_API_KEY": "dummy"}), patch.object(b, "orx"), redirect_stdout(StringIO()) as out:
            with self.assertRaisesRegex(SystemExit, "http_429"):
                b.main()
        post.assert_called_once()
        self.assertNotIn("dummy", out.getvalue())
        self.assertNotIn("SUMMARY", out.getvalue())

    @patch("routers.http.client.HTTPSConnection")
    def test_503_reports_only_known_diagnostics(self, conn):
        response = conn.return_value.getresponse.return_value
        response.status = 503
        for detail, code in (("no available channel", "_no_available_channel"),
                             ("无可用渠道", "_no_available_channel"),
                             ("unsupported", "_unsupported"),
                             ("capacity", "_capacity"),
                             ("model not found", "_model_not_found"),
                             ("unknown", "")):
            with self.subTest(detail=detail):
                response.read.return_value = (detail + " private details").encode()
                with self.assertRaisesRegex(r.Unavailable, f"^http_503{code}$"):
                    r.post("/v1/decisions", {}, "dummy")

    def test_missing_model_and_mismatched_response(self):
        with patch.object(r, "post", return_value={"model": "unexpected"}):
            with self.assertRaises(r.Unavailable):
                r.predict("luna_json", "trace", r.Local(), "dummy")
        with self.assertRaises(KeyError):
            r.packet("auto", "trace")
