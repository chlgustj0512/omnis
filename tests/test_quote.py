"""Unit and integration tests use only invented fragments and old development projects."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import projects_basis
import trial_quote as trial
from trial_quote import candidate, ROOT, previous, run

SINGLE, PRODUCT, FIXED = "한 수량당", "두 수량의 곱", "처음 한 번만"


def answer(x,y="없음",rel=SINGLE):
    return run.wire(dict(첫째=x,둘째=y,관계=rel))


def invoke(*args):
    return run.t.decode(run.t.call(*map(str,args),exe=run.EXE))


class Quote(unittest.TestCase):
    def check(self,text,raw,rule,terms=(("차량","대"),("출동","회"))):
        prefix="단체는 "
        q=prefix+text+" 13원에서 15원으로 바꿔 줘."
        part=dict(text=text,byteRange=[len(prefix.encode()),len((prefix+text).encode())])
        proof=dict(coordinates="text",fileSha256=run.anchor.digest(q),results=[{},part])
        axes=[dict(words=list(t)) for t in terms]
        # Deliberately withhold the editor's computed rule from the quote verifier.
        proposal=dict(request=q,evidence=dict(request=proof),intent=dict(dimensions=dict(axes=axes)))
        record=candidate.verify(q,proposal,raw,invoke)
        self.assertEqual(record["rule"],rule,(text,record))
        if rule:
            self.assertEqual(" ".join(q.encode()[a:b].decode() for a,b in record["byteRanges"]),record["phrase"])
            with self.assertRaises(ValueError):
                candidate.verify(q+"!",proposal,raw,invoke)
        else:
            self.assertNotIn("byteRanges",record)

    def test_exact(self):
        self.check("차량 한 대당",answer("차량 한 대당"),2)
        self.check("출동할 때마다 비용을",answer("출동할 때마다"),3)
        self.check("처음 한 번만",answer("처음 한 번만","없음",FIXED),1)
        for a,b in [("차량당","출동할 때마다"),("출동마다","차량 한 대당")]:
            self.check(a+" "+b,answer(a,b,PRODUCT),4)

    def test_reject(self):
        for raw in [answer("차량당"),answer("출동마다"),answer("차량당","출동마다",SINGLE),
                    answer("출동마다","차량당",PRODUCT),answer("차량당","차량당",PRODUCT),
                    answer("차량당","출동마다",FIXED),answer("차량당","출동마다","모름"),
                    answer("차량당","회당",PRODUCT),answer("모름"),"null","{","{}","[]"*3000,
                    '{"첫째":"차량당","둘째":"출동마다","관계":"모름","관계":"두 수량의 곱"}']:
            self.check("차량당 출동마다",raw,0)
        self.check("차량 한 대당",answer("대당"),0)
        self.check("차량당",answer("차량당","없음",FIXED),0)
        self.check("차량당 대당",answer("차량당","대당",PRODUCT),0)
        self.check("차량당 출동마다 제외",answer("차량당","출동마다",PRODUCT),0)
        self.check("차량당",answer("차량당"),0,(["차량"],["차량"]))
        self.check("매번 차량당",answer("차량당"),0)
        with patch.object(candidate,"EXPECTED","0"*64), self.assertRaises(ValueError):
            self.check("차량당",answer("차량당"),2)

    def replay(self,i,reply=None,arm="quotes"):
        cases=trial.read(previous.SUITE)["cases"]
        configs=trial.read(previous.PROJECTS)["projects"]
        refs=[a for a in trial.lines(previous.RESPONSES) if a["route"]=="basis" and a["project"]==i]
        q=cases[i]["steps"][0]["request"]
        def fetch(project,j,messages,schema):
            self.assertEqual(project,i)
            if j==2 and arm=="quotes":
                self.assertIsNotNone(reply)
                self.assertEqual(schema,candidate.schema(q))
                self.assertEqual(messages[-1],dict(role="user",content=candidate.prompt(q)))
                self.assertEqual(messages[:-1],refs[2]["messages"][:-1])
                return dict(input=0,output=0,answer=reply)
            self.assertEqual(messages,refs[j]["messages"])
            self.assertEqual(schema,refs[j]["schema"])
            return refs[j]["reply"]
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d, patch.object(run,"BASE",previous.BASE):
            return trial.evaluate(i,configs[i],cases[i],projects_basis.lib,Path(d),fetch,arm)

    def test_dev(self):
        for i,raw in {0:answer("마이크 한 대당","하루마다",PRODUCT),5:answer("악기당","조율할 때마다",PRODUCT),
                      6:answer("선반 한 개당","하루마다",PRODUCT),8:answer("책자 한 권당"),10:answer("선수당"),
                      1:None}.items():
            row=self.replay(i,raw)
            self.assertTrue(row["complete"] and row["scope"] and row["behavior"],(i,row["reason"]))
            self.assertEqual(row["calls"].count(["grade","run"]),14)
            self.assertEqual("quotes" in row["trace"],raw is not None)

    def test_not_saved(self):
        for i,raw,arm in [(0,answer("마이크 한 대당"),"quotes"),(0,None,"names"),
                          (8,answer("모름"),"quotes"),(14,None,"quotes"),(15,None,"quotes")]:
            row=self.replay(i,raw,arm)
            self.assertFalse(row["complete"] or row["saved"])
            self.assertNotIn(["publish","save-linked"],row["calls"])
            if i>=14:
                self.assertTrue(row["answered"])
                self.assertNotIn("quotes",row["trace"])


if __name__=="__main__":
    unittest.main()
