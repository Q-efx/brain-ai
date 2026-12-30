import unittest

from jev import MODEL, normalize, packet


def middleware_body():
    return {
        "model": "gpt-6-luna",
        "input": [{"role": "user", "content": [
            {"type": "input_json", "data": {"trace": "hello"}}]}],
        "questions": [
            {"type": "choice", "name": "action", "instructions": "Pick.",
             "choices": [{"value": "continue", "description": "Go."},
                         {"value": "review", "description": "Check."},
                         {"value": "finish", "description": "Done."}]},
            {"type": "score", "name": "progress", "instructions": "Rate.",
             "levels": [{"label": "none", "description": "Nothing."},
                        {"label": "partial", "description": "Some."},
                        {"label": "progress", "description": "More."},
                        {"label": "verified", "description": "Done."}]},
            *[{"type": "predicate", "name": n, "instructions": "Is it " + n + "?"}
              for n in ("loop", "conflict", "ready")],
        ],
    }


class PacketTests(unittest.TestCase):
    def test_default_sends_only_action_with_state_and_options(self):
        got = packet(middleware_body())
        self.assertEqual(MODEL, got["model"])
        self.assertEqual('{"trace": "hello"}', got["state"])
        self.assertEqual(["action"], list(got["questions"]))
        self.assertEqual({"type": "choice", "instructions": "Pick.",
                          "criteria": {"continue": "Go.", "review": "Check.",
                                       "finish": "Done."}}, got["questions"]["action"])

    def test_optional_full_five_question_mapping(self):
        got = packet(middleware_body(), choice_only=False)
        self.assertEqual(["action", "progress", "loop", "conflict", "ready"],
                         list(got["questions"]))
        self.assertEqual(["Nothing.", "Some.", "More.", "Done."],
                         got["questions"]["progress"]["criteria"])
        for name in ("loop", "conflict", "ready"):
            self.assertEqual("noul", got["questions"][name]["type"])

    def test_rejects_bad_contract(self):
        body = middleware_body()
        body["questions"].pop()
        with self.assertRaises(ValueError):
            packet(body)


class NormalizeTests(unittest.TestCase):
    def test_choice_answer_and_documented_usage_shape(self):
        got = normalize({"model": MODEL, "answers": {"action": {
            "type": "choice", "choice": "continue", "confidence": .9,
            "probabilities": {"continue": .9, "review": .05, "finish": .05}}},
            "usage": {"input_tokens": 9, "output_tokens": 0}})
        self.assertEqual({"input_tokens": 9, "output_tokens": 0, "total_tokens": 9},
                         got["usage"])
        self.assertEqual("continue", got["answers"][0]["choice"])
        self.assertEqual({"value": "continue", "probability": .9},
                         got["answers"][0]["probabilities"][0])

    def test_missing_usage_and_refusal(self):
        self.assertIsNone(normalize({"answers": {"action": {
            "type": "choice", "choice": "continue", "confidence": 1,
            "probabilities": {"continue": 1}}}})["usage"])
        got = normalize({"answers": {"action": {"type": "refusal",
                                                  "refusal": "blocked"}}})
        self.assertEqual([{"type": "refusal"}], got["answers"])

    def test_strict_probability_validation(self):
        base = {"type": "choice", "choice": "continue", "confidence": .9,
                "probabilities": {"continue": .9, "review": .01}}
        with self.assertRaises(ValueError):
            normalize({"answers": {"action": base}})
        base["probabilities"] = {"continue": 1.01, "review": 0}
        with self.assertRaises(ValueError):
            normalize({"answers": {"action": base}})


if __name__ == "__main__":
    unittest.main()
