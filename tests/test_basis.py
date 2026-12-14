"""Development projects only, all older than comparison 111."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import trial_basis as trial
from trial_basis import ROOT,BUILD,previous,read,run


def command(p,q,*opts,kit=BUILD):
    result=subprocess.run([sys.executable,"-B","-X","utf8",kit/"omnis_anchors.py",p,q,"--json",*opts],
                          stdin=subprocess.DEVNULL,capture_output=True,timeout=100,env=dict(os.environ,PATH=""))
    if result.returncode==2:
        assert not result.stdout
        return dict(status="error",text=result.stderr.decode())
    assert result.returncode in (0,1) and not result.stderr,(q,result.stderr[:400])
    return json.loads(result.stdout)


class Basis(unittest.TestCase):
    def check(self,phrase,left,right,axis=0,part="",expected=0,cuts=None):
        if cuts is None:
            cuts=[[phrase[:i],phrase[i+1:]] for i,c in enumerate(phrase) if c==" "]
        args=(phrase,left,right,[a for a,b in cuts],[b for a,b in cuts],axis,part)
        flags=[a for v in args for a in ("--arg",run.wire(v))]
        proc=subprocess.run([BUILD/"omnis.exe","run",BUILD/"수량표현.obc","표현::판독",*flags],
                            capture_output=True,timeout=30,cwd=BUILD)
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertEqual(int(proc.stdout),expected,(phrase,axis,part))

    def test_unique_units(self):
        a,b=["차량","대","car"],["출동","회","dispatch"]
        for s,k in [("차량 한 대당",2),("출동할 때마다",3),("한 번만 드는 준비",1),
                    ("처음 한 번만 넣는 양을",1),("차량당 출동할 때마다",4),
                    ("출동할 때마다 차량 한 대당",4),("per car 출동할 때마다",4)]:
            self.check(s,a,b,expected=k)
        self.check("차량당 출동할 때마다",a,b,2,"차량당",5)
        self.check("차량당 출동할 때마다",a,b,3,"차량당",4)
        self.check("차량당 출동할 때마다",a,b,2,"차량",4)
        self.check("차량당 출동할 때마다",a,b,2,"차량당",-1,[("차량당","회당")])
        self.check("차량당 출동할 때마다",a,b,expected=-1,cuts=[("차량당","출동할 때마다")]*2)

    def test_negative_scope(self):
        a,b=["차량","대"],["출동","회"]
        for s in ["차량 한 명당","차량 한 회당","차량 한 대당 제외","출동할 때만 빼고",
                  "출동할 때마다 말고","출동할 때마다 차량 한 대당 제외","차량당 차량 한 대당",
                  "차량당 또는 출동할 때마다","차량 총액","매번 한 번만","차량당 출동할 때마다 한 번만",
                  "미출동할 때마다","차량 두 대당","출동할 때마다 아니고 한번","차량당 출동할 때마다 차량당"]:
            self.check(s,a,b)
        for a,b in [(["단위"],["단위"]),([""],["길이"]),([],["길이"]),(["차량","대"],["대","건"])]:
            self.check("단위당",a,b,expected=-1)
        self.check("출동할 때마다",["출동할 때"],["출동"],expected=-1)

    def test_dictionary_binding(self):
        q="소형은 냉장고 한 대당 하루마다 740Wh에서 680Wh로 바꿔 줘."
        original=previous.BASE/"1"
        first=command(original,q)
        self.assertEqual(first["status"],"review")
        self.assertEqual(first["intent"]["rule"],4)
        self.assertEqual(first["evidence"]["request"]["results"][1]["text"],"냉장고 한 대당 하루마다")
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            w=Path(d)
            project=w/"project"
            shutil.copytree(original,project)
            dest=w/"out"
            key=first["proof"]["key"]
            for bad in [q.replace("680Wh","650Wh"),q.replace("소형은","대형은")]:
                r=command(project,bad,"--expect",key,"--out",dest)
                self.assertEqual(r["status"],"error")
                self.assertFalse(dest.exists())
            for name in ["unit0.words","unit0.units","unit0.ons","omnis.lock","program.omni"]:
                file=project/name
                data=file.read_bytes()
                file.write_bytes(data+b" ")
                self.assertEqual(command(project,q,"--expect",key,"--out",dest)["status"],"error",name)
                self.assertFalse(dest.exists())
                file.write_bytes(data)
            saved=command(project,q,"--expect",key,"--out",dest)
            self.assertEqual(saved["status"],"saved")
            self.assertEqual(saved["review"],first["review"])
            self.assertEqual(command(project,q,"--expect",key,"--out",dest)["status"],"error")
            self.assertEqual(run.anchor.editor.snapshot(project),run.anchor.editor.snapshot(original))

    def test_no_publication(self):
        p=previous.BASE/"2"
        for prefix in ["하천은 분석할 때마다 말고","하천은 분석할 때마다 제외하고","하천은 분석할 때마다 또는 시료당",
                       "해안과 하천은 분석할 때마다","하천은 분석할 때마다 안 바꾸고","하천은 처음 한 번만 분석할 때마다"]:
            result=command(p,prefix+" 750ml에서 710ml로 줄여 줘.")
            self.assertIn(result["status"],["held","ask"],(prefix,result["status"]))
        for end in ["750ml에서 710ml로 올려 줘.","750ml에서 710원으로 낮춰 줘.",
                    "750원에서 710원으로 내려 줘.","750ml에서 750ml로 바꿔 줘."]:
            self.assertIn(command(p,"하천은 분석할 때마다 "+end)["status"],["held","ask"])

    def test_development_replay(self):
        import projects_retry_sample as projects
        dev=previous
        cases=read(dev.SUITE)["cases"]
        configs=read(dev.PROJECTS)["projects"]
        saved=dev.lines(dev.RESPONSES)
        for i in [1,2,7,10,11,3,6]:
            replies=[a for a in saved if a["project"]==i and a["route"]=="names"]
            def fetch(project,j,messages,schema):
                ref=replies[j]
                self.assertEqual(project,i)
                self.assertEqual(messages,ref["messages"])
                self.assertEqual(schema,ref["schema"])
                return ref["reply"]
            from unittest.mock import patch
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d,patch.object(run,"BASE",dev.BASE):
                row=trial.evaluate(i,configs[i],cases[i],projects.lib,Path(d),fetch,"basis")
            self.assertTrue(row["complete"] and row["scope"] and row["behavior"],(i,row["status"],row["reason"]))
            self.assertEqual(row["calls"].count(["grade","run"]),14)
            self.assertTrue(row["review"]["checksPassed"])


if __name__=="__main__":
    unittest.main()
