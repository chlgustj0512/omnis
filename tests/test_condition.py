"""Development inputs only. Check zero calls, real save, stale state and zero-success costs."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import trial_condition as t
from test_reach import dev
from count_condition import roll
import json


class Sessions(unittest.TestCase):
    def test_denominator(self):
        row=dict(stats={"ms":2,"input":0,"tools":0},ok=False,wrong=False,asked=True,listOnly=False)
        self.assertIsNone(roll([row])["perSuccess"])
        actual=roll([row,dict(row,ok=True,stats={"ms":3,"input":2,"tools":1})])
        self.assertEqual(actual["perSuccess"]["ms"],5)
        self.assertEqual(actual["count"],2)

    def test_paired(self):
        with tempfile.TemporaryDirectory(dir=t.ROOT/"tmp") as folder:
            root=Path(folder)
            p=dict(dev(),roles=["동부접수","서부접수"])
            p["files"]=t.f.build(root/"app",p)
            for early in (True,False):
                for arm in t.ARMS:
                    question="동부만 9원에서 12원으로 올려 줘." + (" 승인 여부는 미정이야." if early else "")
                    c=dict(group="ask" if early else "open",side=None if early else 0,allow=[] if early else [1,2],
                           new=12,steps=[dict(request=question)])
                    def mock(messages,fmt,j):
                        assert not (early and arm=="split")
                        a=dict(tool="list")
                        if j:
                            target=json.loads(messages[-1]["content"])["편집후보"][0]["target"]
                            a=dict(tool="edit",target=target,old=9,new=12,at=1)
                        return dict(answer=json.dumps(a),input=13,output=6)
                    work=root/(arm+str(early))
                    work.mkdir()
                    row=t.execute(root/"app",work,p,c,arm,mock)
                    v=row["verdict"]
                    self.assertEqual(v["saved"],not (early and arm=="split"))
                    self.assertEqual(v["complete"],not early)
                    self.assertEqual(row["initialQuestion"],t.guard.QUESTION if early and arm=="split" else None)
                    if row["initialQuestion"]:
                        self.assertEqual(row["status"],"ask")
                        self.assertEqual(row["stats"]["modelCalls"],0)
                        self.assertGreater(row["stats"]["ms"],0)
                    self.assertEqual(t.literal.files(root/"app"),p["files"])

    def test_contract(self):
        cfg=t.protocol()
        self.assertEqual(cfg["split"],t.read(t.last.LOCK)["split"])
        self.assertEqual(len(list(t.schedule(cfg,[dict(reason=k) for k in cfg["kinds"] for _ in range(4)]))),128)


if __name__=="__main__":
    unittest.main()
