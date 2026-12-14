"""Unit tests and deterministic integration on development cases only."""
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
import tempfile
import unittest
import projects_qualifier as devlib
from trial_independent import ROOT,review,run,lines,previous as dev,read,evaluate


class Independent(unittest.TestCase):
    def test_redaction_boundary(self):
        original=[dict(role=r,content=f"msg{i}") for i,r in enumerate(review.ROLES)]
        before=deepcopy(original)
        got=review.without_decision(original)
        self.assertEqual(got,[original[i] for i in (0,1,2,3,5)])
        self.assertNotIn("msg4",str(got))
        got[1]["content"]="x"
        self.assertEqual(original,before)
        for i in range(6):
            for bad in [dict(content="x"),dict(original[i],name="extra"),dict(original[i],content=None),
                        dict(original[i],role="tool"),dict(original[i],content="")]:
                changed=original.copy()
                changed[i]=bad
                with self.assertRaises(ValueError):
                    review.without_decision(changed)
        for bad in [original[:4],original+original,None]:
            with self.assertRaises(ValueError):
                review.without_decision(bad)

    def simulate(self,i,route,answer=None):
        project=read(dev.PROJECTS)["projects"][i]
        task=read(dev.SUITE)["cases"][i]
        refs=[t for t in lines(dev.RESPONSES) if t["project"]==i and t["route"]=="scope"]
        def fetch(p,j,messages,schema):
            entry=refs[j]
            expected=entry["messages"]
            if j==2 and route=="fresh":
                expected=refs[1]["messages"]+[expected[-1]]
            self.assertEqual(p,i)
            self.assertEqual(messages,expected)
            self.assertEqual(schema,entry["schema"])
            if j==2 and answer is not None:
                return dict(answer=run.wire(answer),input=0,output=0)
            return entry["reply"]
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d,patch.object(run,"BASE",dev.BASE):
            return evaluate(i,project,task,devlib.lib,Path(d),fetch,route)

    def test_refusal_and_ambiguity(self):
        for route in ("scope","fresh"):
            row=self.simulate(9,route)
            self.assertEqual(row["retries"],1)
            self.assertFalse(row["saved"] or row["complete"])
        row=self.simulate(16,"fresh")
        self.assertTrue(row["answered"] and not row["saved"] and not row["retries"])

    def test_verified_copy(self):
        good=dict(적용="공구당",무관="점검 횟수에 무관하게")
        for request in [(9,good),(1,None),(0,None)]:
            row=self.simulate(request[0],"fresh",request[1])
            self.assertTrue(row["complete"] and row["behavior"] and row["scope"])
            self.assertEqual(row["calls"].count(["grade","run"]),14)
            self.assertEqual(row["retries"],int(request[0]!=0))

    def test_different_answers_cannot_skip_checks(self):
        for obj in [dict(적용="공구당",무관="모름"),dict(적용="공구당",무관="횟수에 무관하게"),
                    dict(적용="점검 횟수에 무관하게",무관="공구당")]:
            row=self.simulate(9,"fresh",obj)
            self.assertFalse(row["saved"] or row["complete"])
            self.assertNotIn(["publish","save-linked"],row["calls"])


if __name__=="__main__":
    unittest.main()
