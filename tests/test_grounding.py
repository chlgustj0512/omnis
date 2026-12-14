"""Development examples only. No held-out projects."""
import trial_grounding as t
from trial_grounding import f,ROOT,Path,tempfile,patch,focus
from test_reach import dev
import json,unittest


class Development(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(dir=ROOT/"tmp")
        cls.p=Path(cls.tmp.name)/"p"
        cls.c=dict(dev(),roles=["동부접수","서부접수"])
        cls.c["files"]=f.build(cls.p,cls.c)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_logic(self):
        roles=["앱::동부접수","앱::서부접수"]
        names=["가을::계산","봄날::계산"]
        for text in ("동부만 12로 바꿔", "12로 동부만 바꿔", "서부는 유지하고 동부만 12로 바꿔",
                     "동부는 12로 낮춰. 서부는 그대로 둬."):
            self.assertEqual(focus.resolve(text,roles,names)[0],roles[0])
        for text in ("둘 중 하나만 올려", "동부를 유지해", "서부는 그대로", "서부와 동부 모두 바꿔",
                     "가을::계산값 변경", "서부는 바꾸지 말고", "동부는 그대로, 동부만 바꿔",
                     "가을::계산 말고 봄날::계산 변경", "서부는 유지하지 말고"):
            self.assertIsNone(focus.resolve(text,roles,names),text)
        self.assertEqual(focus.resolve("그중 봄날::계산을 바꿔",roles,names)[1],names[1])
        self.assertIsNone(focus.resolve("정문쪽은 15로 바꿔",["앱::정문접수","앱::정문쪽접수"],[]))

    def test_image(self):
        dest=Path(self.tmp.name)/"scope.obc"
        f.flow.call("build",t.SOURCE,dest,exe=f.EXE)
        self.assertEqual(t.digest(dest),t.Filtered.scope_digest)

    def session(self,q):
        src,lock,*libs=f.literal.paths(self.p)
        app=t.Filtered(src,lock,libs)
        app.request_text=q
        return app,app.accept(dict(tool="list"),app.tools())

    def test_guard(self):
        app,info=self.session("동부만 단가를 9에서 12로 올려 줘")
        self.assertEqual(sorted(x["함수"] for x in info["편집후보"]),["봄빛::바른","봄빛::소리"])
        self.assertEqual(info["다른위치수"],4)
        wrong=dict(tool="edit",target=info["나머지표지"][0],old=9,new=12,at=1)
        self.assertIn("error",app.accept(wrong,app.tools()))
        with patch.object(app,"hashes",return_value=[]):
            self.assertEqual(app.accept(wrong,app.tools())["error"],"E_SNAPSHOT")
        self.assertFalse(app.refs)
        for text in ("한쪽 단가를 바꿔","봄빛::고리에서 바꿔"):
            app,info=self.session(text)
            self.assertIn("확인필요",info)
            self.assertEqual(app.accept(wrong,app.tools())["status"],"ask")
            self.assertFalse(any("preview" in z["command"] for z in app.log))

    def test_real_save(self):
        case=dict(group="open",reason="both",side=0,allow=[1,2],new=21,
                  steps=[dict(request="서부는 유지하고 동부는 9에서 21로 올려")])
        for pos in (0,1):
            def fetch(m,s,j):
                if j==0:
                    command=dict(tool="list")
                else:
                    candidate=json.loads(m[3]["content"])["편집후보"][pos]
                    command=dict(tool="edit",target=candidate["target"],old=9,new=21,at=1)
                return dict(answer=json.dumps(command),input=1,output=1)
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
                r=t.evaluate(self.p,Path(d),self.c,case,"focus",fetch)
            self.assertTrue(r["verdict"]["complete"])
            self.assertEqual(r["commands"].count("save-literals"),1)
            self.assertEqual(r["stats"]["builds"],2)


if __name__=="__main__":
    unittest.main()
