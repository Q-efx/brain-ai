import unittest
from cascade import select, verified


class Cascade(unittest.TestCase):
    def test_receipt_must_match(self):
        c = dict(job="a", revision=2, receipt=dict(job="a", revision=2, verified=True))
        self.assertTrue(verified(c))
        for bad in (dict(job="b"), dict(revision=1), dict(verified=False)):
            self.assertFalse(verified(dict(c, receipt={**c["receipt"], **bad})))
        self.assertFalse(verified(dict(c, receipt=None)))

    def test_threshold_and_refusal(self):
        a = dict(confidence=.8, choice_probability=.8, guarded="continue")
        b = dict(guarded="review")
        self.assertEqual(select(a, b), ("continue", False))
        self.assertEqual(select(dict(a, confidence=.79), b), ("review", True))
        self.assertEqual(select(dict(a, choice_probability=.79), b), ("review", True))
        self.assertEqual(select(dict(a, refused=True), b), ("hold", False))
