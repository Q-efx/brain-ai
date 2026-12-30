import unittest

from gemini import MODEL, normalize, packet


class GeminiPacketTests(unittest.TestCase):
    def setUp(self):
        self.body = {
            "model": "gpt-6-luna",
            "input": [{"role": "user", "content": [
                {"type": "input_json", "data": {"trace": "hello"}}]}],
            "questions": [
                {"type": "choice", "name": "action", "instructions": "Pick.",
                 "choices": [{"value": "continue", "description": "Go."},
                             {"value": "review", "description": "Check."}]},
                {"type": "score", "name": "progress", "instructions": "Rate.",
                 "levels": [{"label": "none", "description": "Nothing."},
                            {"label": "partial", "description": "Some."},
                            {"label": "progress", "description": "More."},
                            {"label": "verified", "description": "Done."}]},
                *[{"type": "predicate", "name": n, "instructions": "Is it " + n + "?"}
                  for n in ("loop", "conflict", "ready")],
            ],
        }

    def test_builds_named_google_questions_and_preserves_text(self):
        got = packet(self.body)
        self.assertEqual(MODEL, got["model"])
        self.assertEqual('{"trace": "hello"}', got["input"])
        self.assertEqual(["action", "progress", "loop", "conflict", "ready"],
                         list(got["questions"]))
        self.assertEqual({"continue": "Go.", "review": "Check."},
                         got["questions"]["action"]["criteria"])
        self.assertEqual(["Nothing.", "Some.", "More.", "Done."],
                         got["questions"]["progress"]["criteria"])
        for name in ("loop", "conflict", "ready"):
            self.assertEqual("noul", got["questions"][name]["type"])
            self.assertEqual("Is it " + name + "?",
                             got["questions"][name]["instructions"])


class GeminiNormalizeTests(unittest.TestCase):
    def test_converts_typed_answers_and_usage(self):
        got = normalize({"answers": {
            "action": {"type": "choice", "choice": "continue", "confidence": .9,
                       "probabilities": {"continue": .9, "review": .1}},
            "progress": {"type": "score", "score": 1.5, "confidence": .8,
                         "probabilities": {"0": .1, "1": .3, "2": .5, "3": .1}},
            "loop": {"type": "noul", "noul": .1, "confidence": .9},
            "conflict": {"type": "noul", "noul": .2, "confidence": .8},
            "ready": {"type": "noul", "noul": .3, "confidence": .7},
        }, "usage": {"total_input_tokens": 9, "total_output_tokens": 0,
                     "total_tokens": 9}})
        self.assertEqual({"input_tokens": 9, "output_tokens": 0, "total_tokens": 9},
                         got["usage"])
        self.assertEqual({"value": "continue", "probability": .9},
                         got["answers"][0]["probabilities"][0])
        self.assertEqual({"value": 2, "probability": .5},
                         got["answers"][1]["probabilities"][2])
        self.assertEqual({"name": "loop", "type": "predicate", "probability": .1,
                          "confidence": .9}, got["answers"][2])

    def test_missing_usage_is_none(self):
        answers = {name: {"type": "noul", "noul": .5, "confidence": .5}
                   for name in ("loop", "conflict", "ready")}
        answers.update({
            "action": {"type": "choice", "choice": "continue", "confidence": .5,
                       "probabilities": {"continue": .5, "review": .5}},
            "progress": {"type": "score", "score": 1.5, "confidence": .5,
                         "probabilities": {"0": .25, "1": .25, "2": .25, "3": .25}},
        })
        self.assertIsNone(normalize({"answers": answers})["usage"])

    def test_refusal_is_preserved_in_middleware_shape(self):
        got = normalize({"answers": {"action": {"type": "refusal",
                                                    "refusal": "safety block"}}})
        self.assertEqual([{"type": "refusal"}], got["answers"])
        self.assertNotIn("model", got)

    def test_rejects_malformed_answers_and_usage(self):
        with self.assertRaises(TypeError):
            normalize({"answers": []})
        with self.assertRaises(ValueError):
            normalize({"answers": {}, "usage": {"total_input_tokens": -1}})


if __name__ == "__main__":
    unittest.main()
