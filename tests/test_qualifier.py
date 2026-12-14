"""Development data only. No access to the prospective projects or answer files."""
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import projects_basis
from requests_successor import change
from test_basis import command
from test_quote import invoke
import trial_qualifier as trial
from trial_qualifier import run,read,ROOT,BUILD,guard,retry

dev=trial.previous.previous
project=dev.BASE/"0"
axes=[dict(name="마이크수",words=["마이크","대","mic"]),dict(name="대여일수",words=["일","하루","day"])]
request="녹음은 대여 일수와 관계없이 마이크 한 대당 1010원에서 970원으로 내려 줘."


class Qualifier(unittest.TestCase):
    def separate(self,s):
        return guard.separate(invoke,guard.IMAGE,s,axes)

    def test_scope(self):
        for active,k,ignored in [("마이크 한 대당",2,"대여 일수와 관계없이"),
                                 ("마이크당",2,"대여일수에 상관없이"),
                                 ("하루마다",3,"마이크 수에 무관하게"),
                                 ("per mic",2,"일수에 상관 없이"),
                                 ("하루당",3,"마이크수와 관계 없이")]:
            for first in (True,False):
                text=" ".join((active,ignored) if first else (ignored,active))
                self.assertEqual(self.separate(text),dict(active=active,ignored=ignored,rule=k,activeFirst=first))

    def test_refuse(self):
        for s in ("대여 일수와 관계없이","대여 일수와 관계없이 하루마다",
                  "마이크당 마이크 수와 관계없이","마이크 수와 무관하게 마이크 한 대당",
                  "마이크 한 대당 사용료와 관계없이","마이크당 대여 일수와 관계없이 하루마다",
                  "마이크 수와 무관하게 대여 일수와 무관하게 하루마다",
                  "미등록과 관계없이 하루마다","대여 일수에 무관하게 마이크 한 명당",
                  "대여 일수에 무관하게 마이크 한 대당 말고","마이크당 대여 일수에 관계없이 제외",
                  "마이크당  대여 일수와 무관하게","마이크당 또는 하루마다","마이크당 하루마다",
                  "마이크당 대여 일수와 관계없이가 아니라","마이크와 무관하게 하지 마"):
            self.assertIsNone(self.separate(s),s)
        ambiguous=[dict(axes[0],words=["마이크","일수"]),axes[1]]
        self.assertIsNone(guard.separate(invoke,guard.IMAGE,"일수와 무관하게 마이크당",ambiguous))
        with patch.object(guard,"EXPECTED","f"*64),self.assertRaises(ValueError):
            self.separate("대여 일수에 무관하게 마이크 한 대당")

    def test_normal_unchanged(self):
        q="녹음은 마이크 한 대당 하루마다 1010원에서 970원으로 내려 줘."
        self.assertEqual(command(project,q),command(project,q,kit=BUILD))

    def test_decline(self):
        for expr in ("대여 일수와 관계없이","마이크 수에 관계없이 마이크당",
                     "대여 일수와 상관없이 하루마다 마이크당","상담 횟수와 관계없이 마이크당"):
            r=command(project,"녹음은 "+expr+" 1010원에서 970원으로 내려 줘.",kit=BUILD)
            self.assertIn(r["status"],["ask","held"])
            self.assertNotIn("proof",r)
        for bad in [request.replace("970원","970초"),request.replace("내려","올려")]:
            self.assertIn(command(project,bad,kit=BUILD)["status"],["ask","held"])

    def test_issue_and_publish(self):
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            p=Path(d)/"등록"
            dest=Path(d)/"사본"
            shutil.copytree(project,p)
            r=command(p,request,kit=BUILD)
            self.assertEqual(r["status"],"review")
            a=r["evidence"]["condition"]
            self.assertEqual(a["active"],"마이크 한 대당")
            self.assertEqual(a["ignored"],"대여 일수와 관계없이")
            self.assertNotEqual(a["inputId"],a["excludedId"])
            self.assertEqual([request.encode()[i:j].decode() for i,j in a["byteRanges"]],[a["ignored"],a["active"]])
            opts=("--expect",r["proof"]["key"],"--out",dest)
            for bad in [request.replace("대여 일수와 관계없이 ",""),request.replace("관계없이","상관없이"),
                        request.replace("녹음","방송"),request.replace("970원","950원")]:
                self.assertEqual(command(p,bad,*opts,kit=BUILD)["status"],"error")
                self.assertFalse(dest.exists())
            for filename in ["unit1.words","unit1.ons","omnis.lock"]:
                f=p/filename
                original=f.read_bytes()
                f.write_bytes(original+b" ")
                self.assertEqual(command(p,request,*opts,kit=BUILD)["status"],"error")
                self.assertFalse(dest.exists())
                f.write_bytes(original)
            saved=command(p,request,*opts,kit=BUILD)
            self.assertEqual(saved["status"],"saved")
            self.assertEqual(saved["evidence"],r["evidence"])
            self.assertEqual(run.anchor.editor.snapshot(project),run.anchor.editor.snapshot(p))
            self.assertEqual(command(p,request,*opts,kit=BUILD)["status"],"error")

    def simulated(self,choice,last=None):
        job=change(request,1,1,1010,970)
        c=read(dev.PROJECTS)["projects"][0]
        def turn(i,j,messages,schema):
            if j==0:
                self.assertEqual(messages[1]["content"],request)
                reply=dict(조회="사용처")
            elif j==1:
                reply=dict(사용처="앱::녹음견적",기준=schema["properties"]["기준"]["enum"][choice-1])
            else:
                self.assertEqual(schema,retry.schema(request))
                self.assertEqual(messages[-1]["content"],retry.INSTRUCTION+request)
                self.assertIsNotNone(last)
                reply=last
            return dict(input=0,output=0,answer=run.wire(reply))
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d,patch.object(run,"BASE",dev.BASE):
            return trial.evaluate(0,c,dict(group="single",steps=[job]),projects_basis.lib,Path(d),turn,"scope")

    def test_same_and_retry(self):
        for first in (2,4):
            r=self.simulated(first,dict(적용="마이크 한 대당",무관="대여 일수와 관계없이"))
            self.assertTrue(r["complete"] and r["saved"] and r["scope"] and r["behavior"])
            self.assertEqual(len(r["conditions"]),2)
            self.assertEqual(r["retries"],int(first!=2))
            self.assertEqual(r["calls"].count(["grade","run"]),14)

    def test_invalid_model(self):
        for answer in [dict(적용="마이크 한 대당",무관="모름"),dict(적용="마이크 한 대당",무관="일수와 관계없이"),
                       dict(무관="마이크 한 대당",적용="대여 일수와 관계없이"),dict(적용="마이크 한 대당")]:
            row=self.simulated(4,answer)
            self.assertFalse(row["saved"] or row["complete"])
            self.assertNotIn(["publish","save-linked"],row["calls"])


if __name__=="__main__":
    unittest.main()
