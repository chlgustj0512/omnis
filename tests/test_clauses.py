"""Development only, plus historical regression. No names from the evaluation set."""
import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
from test_reach import dev
import trial_clauses as t
from test_edit_meter import Fake
from trial_clauses import phrases as m

class Binding(unittest.TestCase):
    def test_polarity(self):
        for a,b in (("동부","서부"),("오전","오후"),("분홍","노랑")):
            roles=["앱::"+x+"접수" for x in (a,b)]
            for q in (f"{a}만 12로 늘려",f"3만큼 줄여 줘. {a} 접수 쪽이야.",f"{a} 접수만 8로 낮춰 줘.",
                      f"{b}는 유지하고 {a}만 12로 변경해",f"{a}는 12로 올려. {b}는 그대로 둬.",
                      f"{b}는 건드리지 말고 {a} 전용 비용을 조정해 줘.",f"21로 바꿔 줘. {a}에서만."):
                with self.subTest(q=q):
                    out=m.resolve(q,roles,[])
                    self.assertTrue(out)
                    self.assertEqual(out[:2],(roles[0],None))
                    self.assertTrue(all(q[i:j]==quote for i,j,quote in out[2]))
            for q in (f"{a}만",f"{a}는 유지하고 21로 올려",f"{a}만 올리지 마",f"{a}를 12로 바꿔. 취소",
                      f"{a}를 유지하지 말고 {b}를 올려",f"{a}는 12로 올려. {a}는 그대로",
                      f"{a}를 제외하고 12로 변경",f"{a}에서만 12로 안 바꿔도 돼",f"{a}와 {b}를 12로 올려",
                      f"{a} 또는 {b} 중 한쪽만 12로 올려",f"{a}를 12로 올려. {b}도 12로 올려",
                      f"{a}를 올리고 {b}도 12로 올려",f"{a}지점에서 12로 올려",f"{a}만 12로 올려도 돼?"):
                with self.subTest(q=q):
                    self.assertIsNone(m.resolve(q,roles,[]))

            guarded=m.resolve(f"{a}를 지우지 말고 {b}를 12로 올려",roles,[])
            self.assertEqual(guarded[0],roles[1])

    def test_collisions(self):
        self.assertIsNone(m.resolve("정문쪽은 15로 변경",["앱::정문접수","앱::정문쪽접수"],[]))
        names=["외부::금액","내부::금액"]
        roles=["앱::동부접수","앱::서부접수"]
        bind=lambda q:m.resolve(q,roles,names,dict(외부=roles[0],내부=roles[1]))
        self.assertEqual(bind("동부 전용 외부::금액을 21로 변경해")[1],names[0])
        for q in ["서부 전용 외부::금액을 21로 변경해","외부::금액을 제외하고 변경","동부 외부::금액표만 올려","외부::금액은 그대로"]:
            self.assertIsNone(bind(q))

    def test_past_negatives(self):
        projects=t.read(t.prev.PROJECTS)["projects"]
        cases=t.read(t.prev.SUITE)["cases"]
        for i in [1,5,6,16,17,18,19]:
            p=projects[i]
            q=cases[i]["steps"][0]["request"]
            roles=["앱::"+x for x in p["roles"]]
            got=m.resolve(q,roles,[])
            if i<12:
                self.assertTrue(got)
                self.assertEqual(got[0],roles[cases[i]["side"]])
            else:
                self.assertIsNone(got)

    def test_one_scope(self):
        cfg=dict(dev(),roles=["동부접수","서부접수"])
        with tempfile.TemporaryDirectory(dir=t.ROOT/"tmp") as tmp:
            home=Path(tmp)
            p=home/"app"
            cfg["files"]=t.f.build(p,cfg)
            q="한 개당 9원을 12원으로 늘려 줘. 동부 전용 항목 하나만."
            case=dict(group="open",side=0,new=12,allow=[1,2],steps=[dict(request=q)])
            def reply(messages,fmt,j):
                self.assertEqual(fmt,t.strict.schema(t.base.SCHEMA))
                if j==0:
                    action=dict(tool="list")
                else:
                    rows=json.loads(messages[-1]["content"])["편집후보"]
                    self.assertEqual({r["함수"] for r in rows},{"봄빛::소리","봄빛::바른"})
                    action=dict(tool="edit",at=1,target=rows[1]["target"],old=9,new=12)
                return dict(answer=json.dumps(action),input=42,output=13)
            row=t.execute(p,home,cfg,case,"split",reply)
            self.assertTrue(row["verdict"]["complete"])
            self.assertEqual(row["stats"]["builds"],2)
            self.assertEqual(t.literal.files(p),cfg["files"])

    def test_preflight(self):
        cfg=t.protocol()
        with tempfile.TemporaryDirectory(dir=t.ROOT/"tmp") as tmp,patch.object(t.driver.model_trials,"CLIENT",Fake()):
            for seed in t.SEEDS:
                for arm in t.ARMS:
                    self.assertEqual(t.meter.capture(Path(tmp)/f"{arm}-{seed}",[],seed,t.MODEL,cfg["split"])["input"],23)


if __name__=="__main__":
    unittest.main()
