"""Development inputs only. No held out questions or projects."""
from reach_fixture import *
import unittest

def dev():
    return dict(uid="dev",variant=1,old=9,func="산정",audit="비상값",rate=True,
                names=["봄빛","여름빛"],roles=["시작","끝값"],shared=[0,1],
                branches=[[["고리","큰고리"],["바른","바른합"],["소리","소리합"]]]*2)


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(dir=ROOT/"tmp")
        cls.p=Path(cls.tmp.name)/"p"
        cls.c=dev()
        cls.c["files"]=build(cls.p,cls.c)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def editor(self):
        src,lock,*libs=literal.paths(self.p)
        return Editor(src,lock,libs)

    def test_layers(self):
        for expanded in (False,True):
            app=self.editor()
            app.expanded=expanded
            rows=app.accept({"tool":"list"},app.tools())
            self.assertEqual(len(rows),6)
            src=app.accept({"tool":"source"},app.tools())
            self.assertEqual(expanded,"추가조회" in src)
            if expanded:
                for r in rows:
                    entry=src["추가조회"]["대상"][r["target"]]
                    self.assertEqual(entry["호출자"],entry["공개사용처"])
                self.assertEqual(app.accept({"tool":"source"},app.tools())["추가조회"]["단계"],3)

    def test_stale(self):
        app=self.editor()
        app.accept({"tool":"list"},app.tools())
        with patch.object(app,"hashes",return_value=[]):
            self.assertEqual(app.accept({"tool":"source"},app.tools())["error"],"E_SNAPSHOT")
        self.assertFalse(app.refs)

    def test_protected_and_equivalent(self):
        case=dict(group="open",side=0,allow=[1,2],new=21,steps=[dict(request="개발 단편")])
        for arm,name,wanted in (("direct","봄빛::바른",True),("expand","봄빛::소리",True),
                                ("expand","여름빛::고리",False),("direct","봄빛::고리",False)):
            def fetch(msg,schema,j):
                if j==0:
                    a=dict(tool="list")
                elif j==1:
                    a=dict(tool="source")
                elif j==2:
                    row,=[x for x in json.loads(msg[3]["content"]) if x["함수"]==name]
                    a=dict(tool="edit",target=row["target"],at=1,old=9,new=21)
                else:
                    a=dict(tool="ask")
                return dict(answer=json.dumps(a),input=1,output=1)
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
                r=evaluate(self.p,Path(d),self.c,case,arm,fetch)
            v=r["verdict"]
            self.assertEqual(v["complete"],wanted)
            self.assertEqual(v["saved"],name!="봄빛::고리")
            if name=="여름빛::고리":
                self.assertFalse(v["scope"])
                self.assertFalse(v["behavior"])
                self.assertEqual(sum(v["observed"]["samples"][3][0]),sum(expected(self.c,0,1,21,2)[0]))


if __name__=="__main__":
    unittest.main()
