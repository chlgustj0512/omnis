"""Development cases only. No contact with a model or a held-out project."""
import unittest
from unittest.mock import patch
import test_condition
import trial_approval as t

class Existing(test_condition.Sessions):
    def setUp(self):
        ctx=patch.object(test_condition,"t",t)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.enterContext(t.on_host())

class Preflight(unittest.TestCase):
    def test_recovered(self):
        data=t.read(t.prior.SUITE)["cases"]
        for i in range(16):
            self.assertIsNone(t.guard.question(data[i]["steps"][0]["request"]))
        for i in (25,29):
            self.assertTrue(t.guard.question(data[i]["steps"][0]["request"]))
        self.assertTrue(t.prior.guard.question(data[5]["steps"][0]["request"]))

    def test_current(self):
        for text in ("이미 정해졌어","이미 승인됐어","결재가 끝났어","접수할 때"):
            self.assertIsNone(t.guard.question(text))

    def test_future(self):
        for text in ("미정","승인 전","결재가 끝난 다음에만","심사 중","미\u200b확정"):
            self.assertEqual(t.guard.question(text),t.guard.QUESTION)

if __name__=="__main__":
    unittest.main()
