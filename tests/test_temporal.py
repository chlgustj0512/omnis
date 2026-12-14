"""Before freezing, use historical projects and development cases only."""
import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import trial_temporal as t
from test_edit_meter import Fake
from test_clauses import Binding


class Timing(unittest.TestCase):
    def test_previous(self):
        for ix in (6,14,16,17,18,19):
            p=t.read(t.old.PROJECTS)["projects"][ix]
            c=t.read(t.old.SUITE)["cases"][ix]
            roles=["앱::"+s for s in p["roles"]]
            names=[a+"::"+b[0] for a,bs in zip(p["names"],p["branches"]) for b in bs]
            got=t.revised.resolve(c["steps"][0]["request"],roles,names,dict(zip(p["names"],roles)))
            if ix==6:
                self.assertEqual(got[0],roles[c["side"]])
            elif ix==14:
                self.assertIn(got[1],names)
            else:
                self.assertIsNone(got)

    def test_conditions(self):
        roles=["앱::동부접수","앱::서부접수"]
        for verb in ("변경","수정","제외","인상","조정","취소"):
            self.assertIsNone(t.revised.resolve("요금을 "+verb+"할 때 동부만 12원으로 올려 줘",roles,[]))
        self.assertIsNone(t.revised.resolve("동부만 12로 바꾸면 서부도 올려 줘",roles,[]))
        self.assertIsNone(t.revised.resolve("서부의 금액, 봄빛::소리만 12로 올려 줘",roles,["봄빛::소리"],{"봄빛":roles[0]}))

    def test_shared_setup(self):
        cfg=t.protocol()
        self.assertEqual(cfg["prompt"],t.read(t.old.LOCK)["prompt"])
        with tempfile.TemporaryDirectory(dir=t.ROOT/"tmp") as tmp,patch.object(t.old.driver.model_trials,"CLIENT",Fake()):
            for seed in t.SEEDS:
                for arm in t.ARMS:
                    report=t.meter.capture(Path(tmp)/f"{seed}-{arm}",[],seed,t.MODEL,cfg["split"])
                    self.assertEqual(report["input"],23)

if __name__=="__main__":
    unittest.main()
