"""Development cases only. Never open the new evaluation corpus in these tests."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import trial_reconsider as run
import score_reconsider as score

prior = run.prior


class Reconsider(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.projects = run.read(prior.PROJECTS)["projects"]
        cls.cases = run.read(prior.SUITE)["cases"]
        cls.replies = prior.lines(prior.RESPONSES)

    def simulate(self, i, arm, retry=None):
        import projects_contrast as dev
        turns = [r for r in self.replies if r["project"] == i and r["route"] == "names"]
        received = []

        def fetch(index, j, messages, schema):
            received.append(list(messages))
            self.assertEqual(index, i)
            if j < 2:
                self.assertEqual(messages, turns[j]["messages"])
                self.assertEqual(schema, turns[j]["schema"])
                return turns[j]["reply"]
            self.assertEqual(j, 2)
            self.assertEqual(schema, turns[1]["schema"])
            self.assertIsNotNone(retry)
            return dict(answer=retry, input=110, output=20)

        with tempfile.TemporaryDirectory(dir=run.ROOT / "tmp") as tmp, patch.object(run, "BASE", prior.BASE):
            row = run.evaluate(i, self.projects[i], self.cases[i], dev.lib, Path(tmp), fetch, arm)
        self.assertEqual(len(received), row["modelCalls"])
        self.assertEqual(row["retries"], int(len(received) == 3))
        return row

    def test_conflict_only(self):
        results = [self.simulate(0, arm, '{"사용처":"앱::도매예상","기준":"봉지수에 비례"}') for arm in run.ARMS]
        for r in results:
            self.assertTrue(r["saved"] and r["complete"] and r["scope"])
            self.assertEqual(r["retries"], 1)
            self.assertEqual(r["calls"].count(["grade", "run"]), 14)
        a, b = results
        self.assertEqual(a["trace"]["retry"]["다르게 해석한 기준"], b["trace"]["retry"]["다르게 해석한 기준"])
        self.assertNotIn("계산 예시", a["trace"]["retry"])
        self.assertEqual(len(b["trace"]["retry"]["계산 예시"]["단가를 1 올릴 때 증가량"]), 2)
        self.assertEqual(len(a["calls"]) + 2, len(b["calls"]))
        self.assertEqual(a["observed"], b["observed"])

    def test_refuse_second_disagreement_and_malformed_reply(self):
        for answer in ['{"사용처":"앱::소매예상","기준":"봉지수에 비례"}',
                       '{"사용처":"앱::도매예상","기준":"한 번만"}',
                       '{"사용처":"모름","기준":"모름"}',
                       '{"사용처":"모름","사용처":"앱::도매예상","기준":"봉지수에 비례"}', '[]']:
            r = self.simulate(0, "names", answer)
            self.assertFalse(r["saved"] or r["complete"])
            self.assertEqual(r["modelCalls"], 3)

    def test_no_retry_on_agreement_or_missing_user_detail(self):
        for i in [1, 14, 15]:
            r = self.simulate(i, "difference")
            self.assertFalse(r["retries"] or r["trace"].get("evidence"))
            self.assertEqual(r["complete"], i == 1)
            if i != 1:
                self.assertTrue(r["answered"] and not r["saved"])

    def test_wrong_twin_and_multiple_allowed_implementations(self):
        c = dict(names=["left", "right"], func="sum", equal=2, order=[1, 2, 3, 0])
        job = dict(index=2, side=0, old=11, new=12)
        change = dict(packageId="one", alias="left", function="sum", old="11", new="12")
        for p in (2, 3):
            self.assertTrue(score.in_scope(c, job, dict(change, position=p), "one"))
        for bad in (dict(position=4), dict(position=1), dict(position=2, alias="right"),
                    dict(position=2, packageId="two"), dict(position=3, function="x")):
            self.assertFalse(score.in_scope(c, job, dict(change, **bad), "one"))

    def test_all_costs_and_zero(self):
        a = dict(group="single", project=0, step=1, complete=False, saved=False, status="held",
                 reason="disagreement", ms=100, inputTokens=50, outputTokens=7, modelCalls=3,
                 retries=1, calls=[1, 2, 3])
        b = dict(a, project=1, complete=True, saved=True, status="saved", ms=20,
                 inputTokens=10, retries=0, modelCalls=2, calls=[1])
        projects = [dict(setup=dict(ms=5, calls=7)), dict(setup=dict(ms=6, calls=7))]
        self.assertIsNone(score.costs([a], projects)["perSuccess"])
        result = score.costs([a, b], projects)
        self.assertEqual(result["rate"], 0.5)
        for k, v in dict(includingSetupMs=131, includingSetupCalls=18, retries=1, modelCalls=5,
                         inputTokens=60, outputTokens=14, failedMs=100, lookups=2).items():
            self.assertEqual(result["perSuccess"][k], v)


if __name__ == "__main__":
    unittest.main()
