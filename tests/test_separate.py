"""No trial files. The two formats must exercise the same base editor."""
import json,tempfile,unittest
from pathlib import Path
from collections import Counter
import trial_separate as t
from test_reach import dev
from count_separate import roll


class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(dir=t.ROOT/"tmp")
        cls.p=Path(cls.tmp.name)/"demo"
        cls.c=dict(dev(),roles=["동부접수","서부접수"])
        cls.c["files"]=t.f.build(cls.p,cls.c)
        cls.case=dict(group="open",reason="early",side=0,allow=[1,2],new=12,
                      steps=[dict(request="동부만 9원을 12원으로 변경해 줘.")])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def session(self,arm,steps,case=None):
        def fetch(messages,schema,j):
            self.assertEqual(schema,t.strict.schema(t.base.SCHEMA) if arm=="split" else t.base.SCHEMA)
            cmd=steps[j]
            if callable(cmd):
                cmd=cmd(json.loads(messages[-1]["content"]))
            return dict(answer=t.literal.ui.wire(cmd),input=42,output=15)
        with tempfile.TemporaryDirectory(dir=t.ROOT/"tmp") as d:
            return t.execute(self.p,Path(d),self.c,case or self.case,arm,fetch)

    def test_read_never_writes(self):
        cmd=dict(tool="list",target="s1",at=1,old=9,new=12)
        for arm in t.ARMS:
            r=self.session(arm,[cmd]*4)
            self.assertEqual(r["status"],"limit")
            self.assertFalse(r["verdict"]["asked"] or r["verdict"]["saved"])
            self.assertEqual(r["stats"]["lookups"],0 if arm=="split" else 4)
            self.assertEqual(r["stats"]["input"],168)
            self.assertEqual(r["stats"]["output"],60)
            self.assertNotIn("save-literals",r["commands"])

    def test_valid_alternatives(self):
        for i in (0,1):
            results=[]
            for arm in t.ARMS:
                def edit(reply):
                    return dict(tool="edit",target=reply["편집후보"][i]["target"],old=9,new=12,at=1)
                r=self.session(arm,[dict(tool="list"),edit])
                self.assertTrue(r["verdict"]["complete"])
                results.append(r["verdict"]["files"])
            self.assertEqual(*results)

    def test_wrong_old_and_protected(self):
        for arm in t.ARMS:
            def wrong(reply):
                return dict(tool="edit",target=reply["편집후보"][0]["target"],at=1,old=10,new=12)
            def other(reply):
                return dict(tool="edit",target=reply["나머지표지"][0],at=1,old=9,new=12)
            for cmd in (wrong,other):
                r=self.session(arm,[dict(tool="list"),cmd,dict(tool="ask")])
                self.assertEqual(r["stats"]["denied"],1)
                self.assertFalse(r["verdict"]["saved"] or r["verdict"]["complete"])

    def test_accounting(self):
        bad=dict(ok=False,asked=False,wrong=True,listOnly=False,stats=dict(ms=13,input=98))
        good=dict(bad,ok=True,wrong=False,stats=dict(ms=7,input=12))
        self.assertIsNone(roll([bad])["perSuccess"])
        self.assertEqual(roll([good,bad])["perSuccess"],dict(ms=20,input=110))
        self.assertEqual(roll([good,bad])["rate"],.5)

    def test_two_orders(self):
        cfg=t.protocol()
        cases=[dict(reason=k) for k,n in cfg["kinds"].items() for _ in range(n)]
        schedule=list(t.schedule(cfg,cases))
        self.assertEqual(len(schedule),80)
        self.assertEqual(len(set(schedule)),80)
        for i in range(len(cases)):
            a,b,c,d=[arm for _,j,arm in schedule if j==i]
            self.assertEqual((a,b),(d,c))
        for seed in t.SEEDS:
            self.assertEqual(Counter(a for s,i,a in schedule[::2] if s==seed),dict(focus=10,split=10))


if __name__=="__main__":
    unittest.main()
