"""Prior examples and invented fragments only. No evaluation inputs."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import trial_names as t
import projects_independent as dev
import post_independent
from test_basis import command


class Names(unittest.TestCase):
    def test_bundle(self):
        data=t.assembly.files(t.previous.assembler,t.boundary,t.BUILD)
        self.assertTrue(all((t.BUILD/k).read_bytes()==v for k,v in data.items()))

    def test_prefix(self):
        import subprocess
        p=subprocess.run([sys.executable,"-B","-X","utf8","-c",post_independent.PARSER_TEST],
                         capture_output=True,cwd=t.BUILD,timeout=30)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(int(p.stdout),10)

    def test_ask_target(self):
        src=t.last.BASE/"1"
        q=post_independent.Q.replace("북쪽은","동부쪽은")
        core=t.reader.core
        meta=dict(roles=["앱::동부견적","앱::동부쪽견적"],axes=["정화조수","청소횟수"],names=["산들","가람"])
        index={k:[v+"::산출"] for k,v in zip(meta["roles"],meta["names"])}
        import trial_basis
        original=core.signals
        with patch.object(core,"signals",lambda *a:trial_basis.project_labels.recognize(original,*a)),\
             patch.object(core,"read",return_value=meta),patch.object(core,"discover",return_value=index),\
             patch.object(t.reader.editor,"snapshot",return_value={}),patch.object(t.reader.editor,"bindings"),\
             patch.object(t.reader.editor,"check_registration"),patch.dict(sys.modules,role_boundary=t.boundary):
            seen=[]
            r=t.reader.review(src,q,None,lambda *a:seen.append(a[0]))
            self.assertEqual(seen,["literals"])
            self.assertEqual((r["status"],r["reason"]),("ask","ask-target"))

    def test_real_copy(self):
        i=1
        c=t.read(t.last.PROJECTS)["projects"][i]
        case=t.read(t.last.SUITE)["cases"][i]
        history=[h for h in t.lines(t.last.RESPONSES) if h["project"]==i and h["route"]=="scope"]
        def fetch(index,j,messages,schema):
            self.assertEqual((index,messages,schema),(i,history[j]["messages"],history[j]["schema"]))
            return history[j]["reply"]
        with patch.object(t.run,"BASE",t.last.BASE):
            for arm in t.ARMS:
                with tempfile.TemporaryDirectory(dir=t.ROOT/"tmp") as d:
                    r=t.evaluate(i,c,case,dev.lib,Path(d),fetch,arm)
                self.assertEqual(r["saved"],arm=="names")
                self.assertEqual(r["complete"],arm=="names")
                if r["saved"]:
                    self.assertEqual(r["evidence"]["request"]["results"][0]["text"],"북쪽")
                    self.assertEqual(len(r["observed"]),14)
                    self.assertTrue(r["scope"] and r["behavior"])


if __name__=="__main__":
    unittest.main()
