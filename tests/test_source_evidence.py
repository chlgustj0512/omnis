"""Optional extra evidence after a source read. No benchmark fixtures or model calls."""
from pathlib import Path
import json,tempfile,unittest
from unittest.mock import patch
from test_reach import dev
import trial_temporal as t

recall=t.f.module("source_recall",t.ROOT/"src/tools/clauses/recall.py")


class WithEvidence(recall.SourceEvidence,t.Revised):
    pass


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(dir=t.ROOT/"tmp")
        cls.source=Path(cls.tmp.name)/"work"
        cls.dev=dict(dev(),roles=["동부접수","서부접수"])
        cls.dev["files"]=t.f.build(cls.source,cls.dev)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def editor(self,q):
        src,lock,*libs=t.literal.paths(self.source)
        app=WithEvidence(src,lock,libs)
        app.request_text=q
        data=app.accept({"tool":"list"},app.tools())
        return app,data

    def test_only_offered(self):
        app,before=self.editor("동부에서만 9원을 12원으로 올려 줘.")
        reply=app.accept({"tool":"source"},app.tools())
        rows=reply["앞서확인한후보"]
        self.assertTrue({"program","식","직접호출표"}<=reply.keys())
        self.assertEqual([x["target"] for x in rows],list(app.selected))
        self.assertEqual({r["함수"] for r in rows},{"봄빛::소리","봄빛::바른"})
        self.assertEqual([r["values"] for r in rows],[[9],[9]])
        self.assertTrue(all(r["연결된공개함수"].endswith("::산정") for r in rows))
        bad=before["나머지표지"][0]
        result=app.accept(dict(tool="edit",target=bad,old=9,new=12,at=1),app.tools())
        self.assertIn("error",result)
        self.assertEqual(t.literal.files(self.source),self.dev["files"])

    def test_ambiguous(self):
        app,_=self.editor("9원을 12원으로 올려 줘.")
        reply=app.accept({"tool":"source"},app.tools())
        self.assertNotIn("앞서확인한후보",reply)
        self.assertFalse(app.selected)

    def test_stale(self):
        app,_=self.editor("서부에서만 9원을 12원으로 올려 줘.")
        app.offer_session="expired"
        reply=app.accept({"tool":"source"},app.tools())
        self.assertEqual(reply,dict(error="E_SNAPSHOT",status="stale"))
        self.assertFalse(app.refs or app.session or app.tools())

    def test_valid_edit(self):
        with tempfile.TemporaryDirectory(dir=t.ROOT/"tmp") as tmp, patch.object(t,"Revised",WithEvidence):
            case=dict(group="open",side=0,new=12,allow=[1,2],steps=[dict(request="동부만 한 개당 9원을 12원으로 늘려 줘.")])
            def reply(messages,schema,j):
                if j<2:
                    a=dict(tool=["list","source"][j])
                else:
                    facts=json.loads(messages[-1]["content"])["앞서확인한후보"]
                    a=dict(tool="edit",target=facts[0]["target"],old=9,new=12,at=1)
                return dict(answer=json.dumps(a),input=42,output=13)
            got=t.execute(self.source,Path(tmp),self.dev,case,"split",reply)
            self.assertTrue(got["verdict"]["complete"])
            self.assertEqual(t.literal.files(self.source),self.dev["files"])


if __name__=="__main__":
    unittest.main()
