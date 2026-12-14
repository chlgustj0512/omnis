"""Exercise public discovery and guarded publication, including ambiguous requests."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from named_literal import replace
from omnis_view import ROOT, function_window, native


class NamedLiteral(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.pkg = Path(work.name)/"game.ons"
        self.out = Path(work.name)/"candidate.ons"
        self.original = (ROOT/"examples/modules/점수.ons").read_bytes()
        self.pkg.write_bytes(self.original)
        self.rev = json.loads(self.original)["revision"]

    def command(self, *extra):
        return subprocess.run([sys.executable,"-X","utf8",Path(__file__).with_name("named_literal.py"),
            self.pkg,self.out,"보너스","2","5",*extra],capture_output=True,encoding="utf8",timeout=20)

    def test_live_search_cannot_choose_an_ambiguous_function(self):
        req = self.command()
        self.assertNotEqual(req.returncode,0)
        self.assertIn("훈련",req.stderr)
        self.assertIn("경기",req.stderr)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.pkg.read_bytes(),self.original)

    def test_published_candidate_preserves_the_other_module_and_retries(self):
        options = ["--module","경기","--base",self.rev,"--expect-output","[15, 30]","--entry","주함수"]
        ans = self.command(*options)
        self.assertEqual(ans.returncode,0,ans.stderr)
        self.assertEqual(self.command(*options).stdout,ans.stdout)
        self.assertEqual(json.loads(ans.stdout)["verifiedOutput"],"[15, 30]")
        img = self.out.with_suffix(".obc")
        native("build",self.out,img)
        self.assertEqual(native("run",img).strip(),"[15, 30]")
        self.assertEqual(self.pkg.read_bytes(),self.original)
        self.assertEqual(native("run",self.pkg).strip(),"[12, 30]")

    def test_saved_request_and_failed_assertion_do_not_publish(self):
        for opts in (["--base","0"*64],["--expect-output","[12, 50]"],["--entry","주함수"]):
            req = self.command("--module","경기",*opts)
            self.assertNotEqual(req.returncode,0)
            self.assertFalse(self.out.exists())
        with self.assertRaises(ValueError):
            replace(self.pkg,self.pkg,"보너스",2,5,module="경기")
        self.assertEqual(self.pkg.read_bytes(),self.original)

    def test_search_function_view_cannot_edit_numeric_callee(self):
        view = function_window(self.pkg,"계산","경기")
        self.assertFalse(view.rows)
        helper = function_window(self.pkg,"보너스","경기")
        self.assertEqual(len(helper.rows),1)
        self.assertNotIn("훈련",helper.text)


if __name__ == "__main__":
    unittest.main()
