"""Development only. Deterministic responses are not included in model scores."""
from pathlib import Path
import tempfile,json,unittest
from unittest.mock import patch
from test_reach import dev
import trial_recall as t


module=t.f.module("previous_value",t.ROOT/"src/tools/clauses/value_feedback.py")


class Assistant(module.ValueFeedback,t.before.Revised):
    pass


class Feedback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(dir=t.ROOT/"tmp")
        cls.base=Path(cls.tmp.name)/"base"
        cls.p=dict(dev(),roles=["동부접수","서부접수"])
        cls.p["files"]=t.f.build(cls.base,cls.p)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def editor(self):
        src,lock,*libs=t.literal.paths(self.base)
        tool=Assistant(src,lock,libs)
        tool.request_text="동부만 9원에서 12원으로 올려 줘."
        data=tool.accept(dict(tool="list"),tool.tools())
        return tool,data

    def test_no_auto_apply(self):
        tool,data=self.editor()
        target=tool.selected[0]
        report=tool.accept(dict(tool="edit",target=target,old=12,new=9,at=1),tool.tools())
        self.assertEqual(report["현재값"],9)
        self.assertNotIn("new",report)
        self.assertIn("방향",report["안내"])
        self.assertEqual(tool.events.count("편집거절"),1)
        again=tool.accept(dict(tool="edit",target=target,old=12,new=11,at=1),tool.tools())
        self.assertNotIn("방향",again["안내"])
        self.assertFalse(tool.tools())
        self.assertEqual(t.literal.files(self.base),self.p["files"])

    def test_not_authorized(self):
        for mode in ["other","stale","bad-position","session"]:
            tool,data=self.editor()
            a=dict(tool="edit",target=tool.selected[0],old=12,new=9,at=1)
            if mode=="other":
                a["target"]=data["나머지표지"][0]
            if mode=="bad-position":
                a["at"]=7
            if mode=="session":
                tool.offer_session="old"
            if mode=="stale":
                with patch.object(tool,"hashes",return_value=[]):
                    report=tool.accept(a,tool.tools())
            else:
                report=tool.accept(a,tool.tools())
            self.assertIn("error",report)
            self.assertNotIn("현재값",report)
            if mode in ("session","stale"):
                self.assertEqual(report["status"],"stale")

    def test_separate_correction(self):
        c=dict(group="open",side=0,new=12,allow=[1,2],steps=[dict(request="동부만 9원에서 12원으로 올려 줘.")])
        def reply(messages,schema,j):
            if j==0:
                a=dict(tool="list")
            else:
                prior=json.loads(messages[-1]["content"])
                if j==1:
                    a=dict(tool="edit",target=prior["편집후보"][0]["target"],old=12,new=9,at=1)
                else:
                    self.assertEqual(j,2)
                    a=dict(tool="edit",target=prior["target"],old=prior["현재값"],new=12,at=prior["at"])
            return dict(answer=json.dumps(a),input=5,output=5)
        with tempfile.TemporaryDirectory(dir=t.ROOT/"tmp") as temp,patch.object(t.before,"Revised",Assistant):
            row=t.execute(self.base,Path(temp),self.p,c,"focus",reply)
        self.assertTrue(row["verdict"]["complete"])
        self.assertEqual(row["stats"]["denied"],1)
        self.assertEqual(row["stats"]["retries"],1)
        self.assertEqual(row["commands"].count("save-literals"),1)
        self.assertEqual(t.literal.files(self.base),self.p["files"])


if __name__=="__main__":
    unittest.main()
