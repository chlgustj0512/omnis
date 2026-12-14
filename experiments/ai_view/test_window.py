"""Structural and executable contracts for the local editor adapter."""
from concurrent.futures import ThreadPoolExecutor
import json
import difflib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from omnis_view import ROOT, Window, bind_command, bound_schema, native, parse_reply
from fixtures import fixtures, held_out, package, pin
from compare import Trial
from surfaces import apply_diff


class Adapter(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.base = Path(self.work.name)
        self.case = fixtures()[0]
        self.pkg = package(self.case,self.base)
        self.trial = Trial(self.case,self.pkg,"omnis-short")
        self.view,self.cmd = self.trial.view,self.trial.correct
        self.original = self.pkg.read_bytes()

    def test_unknown_keys_types_bounds_and_retry(self):
        edits = ({"row":"999"},{"row":False},{"new":True},{"old":"7"},{"old":2},{"new":7},
                 {"new":-1},{"new":2147483648},{"window":self.view.revision},{"extra":0})
        for fields in edits:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.view.apply({**self.cmd,**fields})
        with self.assertRaises(ValueError):
            self.view.apply({})
        with self.assertRaises(ValueError):
            parse_reply('{"row":1,"row":2}')
        self.assertEqual(self.original,self.pkg.read_bytes())
        with ThreadPoolExecutor(2) as pool:
            a,b = list(pool.map(self.view.apply,[self.cmd,self.cmd]))
        self.assertEqual(a,b)

    def test_stale_scope_and_full_revision(self):
        uid = self.view.rows[self.cmd["row"]][0]
        other = Window(self.pkg,uid)
        with self.assertRaises(ValueError):
            other.apply(self.cmd)
        changed = self.view.apply(self.cmd)
        self.pkg.write_bytes(changed)
        with self.assertRaises(ValueError):
            self.view.apply(self.cmd)
        self.assertEqual(self.pkg.read_bytes(),changed)

    def test_other_package_same_display(self):
        source = self.original
        a = json.loads(source)
        example = (self.base/"0.omni").read_text(encoding="utf8")
        import uuid
        other = self.base/"different.omni"
        other.write_bytes(example.replace(a["packageId"],str(uuid.uuid4())).encode())
        dest = self.base/"different.ons"
        native("pack",dest,other)
        self.pkg.write_bytes(dest.read_bytes())
        with self.assertRaises(ValueError):
            self.view.apply(self.cmd)

    def test_public_standard_io_and_conflict(self):
        dest=self.base/"out.ons"
        root = next(n["id"] for n in self.view.document["nodes"] if n["kind"]=="function")
        def request(new, echo=False):
            cmd = [sys.executable,"-X","utf8",str(Path(__file__).with_name("omnis_view.py")),str(self.pkg),root,str(dest)]
            if echo:
                cmd.extend(["--echo-window","--short"])
            with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  text=True,encoding="utf8") as p:
                visible=json.loads(p.stdout.readline())
                row=next(line.rsplit("#",1)[1] for line in visible["code"].splitlines() if "return 7 " in line)
                edit = {"row":row,"old":7,"new":new}
                if echo:
                    edit["window"] = visible["window"]
                else:
                    self.assertIn(row,visible["schema"]["properties"]["row"]["enum"])
                    self.assertEqual(row,self.view.rows[self.cmd["row"]][0])
                out,err=p.communicate(json.dumps(edit)+"\n",timeout=20)
                return p.returncode,out,err
        code,reply,_=request(11)
        self.assertEqual(code,0)
        self.assertEqual(json.loads(reply)["node"],self.view.rows[self.cmd["row"]][0])
        self.assertEqual(native("run",dest,"main").strip(),"11")
        old=dest.read_bytes()
        self.assertEqual(request(11,echo=True)[0],0)
        self.assertIn("E_CONFLICT",request(12)[2])
        self.assertEqual(dest.read_bytes(),old)
        self.assertEqual(self.pkg.read_bytes(),self.original)

    def test_selected_literal_cli_keeps_the_editors_choice(self):
        path = "5-2"
        pkg = ROOT/"examples/modules/점수.ons"
        view = Window(pkg,"5")
        uid = view.select(path,view.revision)
        dest = self.base/"selected.ons"
        cli = [sys.executable,"-X","utf8",str(Path(__file__).with_name("omnis_view.py")),str(pkg),"5",str(dest)]
        def request(edit, selector=path, base=view.revision):
            return subprocess.run([*cli,"--short","--select",selector,"--base",base],input=json.dumps(edit),
                                  capture_output=True,text=True,encoding="utf8",timeout=20)
        for edit,selector,base in [({"new":3},path,"old"),({"new":3},"6-2",view.revision),
                                    ({"row":"1","new":3},uid,view.revision),({"old":2,"new":3},uid,view.revision),
                                    ({"new":True},path,view.revision),({"new":2},path,view.revision)]:
            with self.subTest(edit=edit,selector=selector,base=base):
                self.assertNotEqual(request(edit,selector,base).returncode,0)
                self.assertFalse(dest.exists())
        for selector in (path,uid):
            response=request({"new":5},selector)
            self.assertEqual(response.returncode,0,response.stderr)
            packet,receipt=map(json.loads,response.stdout.splitlines())
            self.assertEqual(packet["schema"]["required"],["new"])
            self.assertEqual(packet["selected"],"1")
            self.assertEqual(receipt["node"],uid)
        self.assertEqual(native("run",dest,"주함수").strip(),"[15, 30]")

    def test_selected_offset_preserves_file_grant_and_cleanup(self):
        source=(ROOT/"examples/files/첫바이트.omni").read_text(encoding="utf8")
        source=source.replace("1-4 반환 파일.바이트읽기(읽기표,0)",
                              "1-4 상수 위치 값:0\n1-5 반환 파일.바이트읽기(읽기표,위치)")
        raw,pkg,dest=[self.base/name for name in ("read.omni","read.ons","new.ons")]
        raw.write_bytes(pin(source,"selected-read-offset",0,True).encode())
        native("pack",pkg,raw)
        view=Window(pkg,"2")
        selected=view.select("1-4",view.revision)
        self.assertEqual(bound_schema(view,selected)["required"],["new"])
        cmd=bind_command(view,{"new":1},selected)
        dest.write_bytes(view.apply(cmd))
        data=self.base/"input.bin"
        data.write_bytes(bytes([0,255]))
        traces=[]
        for file,byte in [(pkg,0),(dest,255)]:
            with self.assertRaisesRegex(ValueError,"E_ENTRY"):
                native("run",file)
            image=file.with_suffix(".obc")
            native("build",file,image)
            args=["--read-file",data]
            expected=f"성공(성공(있음({byte})))"
            for op,target in [("run",file),("run-ir",file),("run",image)]:
                self.assertEqual(native(op,target,*args).strip(),expected)
            traces.append([json.loads(s) for s in native("trace-tasks",image,*args).splitlines()])
            self.assertEqual(traces[-1][-1]["value"],expected)
        self.assertEqual(traces[0][:-1],traces[1][:-1])
        self.assertIn("file-close",[r["event"] for r in traces[0][:-1]])
        pkg.write_bytes(dest.read_bytes())
        with self.assertRaisesRegex(ValueError,"revision"):
            view.apply(cmd)

    def test_goal_checks_actual_output_before_publication(self):
        pkg=ROOT/"examples/modules/점수.ons"
        revision=json.loads(pkg.read_bytes())["revision"]
        dest=self.base/"scored.ons"
        cli=[sys.executable,"-X","utf8",str(Path(__file__).with_name("omnis_view.py")),
             str(pkg),"5",str(dest),"--select","5-2","--base",revision,"--entry","주함수","--expect-output","[17, 30]"]
        def request(number):
            return subprocess.run(cli,input=json.dumps({"new":number}),text=True,encoding="utf8",
                                  capture_output=True,timeout=20)
        failed=request(17)
        self.assertNotEqual(failed.returncode,0)
        self.assertIn("observed '[27, 30]'",failed.stderr)
        self.assertFalse(dest.exists())
        passed=request(7)
        self.assertEqual(passed.returncode,0,passed.stderr)
        self.assertEqual(json.loads(passed.stdout.splitlines()[-1])["verifiedOutput"],"[17, 30]")
        keep=dest.read_bytes()
        self.assertNotEqual(request(17).returncode,0)
        self.assertEqual(dest.read_bytes(),keep)

    def test_absent_unknown_failed_and_found_stay_distinct(self):
        raw=(ROOT/"examples/values/연락처.omni").read_text(encoding="utf8")
        raw+="\n6 function test\n6-1 output integer\n6-2 return 1\n"
        source=self.base/"states.omni"
        source.write_bytes(pin(raw,"states-adapter",0,True).encode())
        pkg=self.base/"states.ons"
        native("pack",pkg,source)
        doc=json.loads(pkg.read_bytes())
        root=next(n["id"] for n in doc["nodes"] if n["attributes"].get("name")=="test")
        view=Window(pkg,root,short=True)
        self.assertEqual(len(view.rows),1)
        dest=self.base/"states-new.ons"
        dest.write_bytes(view.apply({"window":view.ticket,"row":"1","old":1,"new":2}))
        outputs={"주함수":"등록된 연락처 없음","미확인예제":"전화번호 확인 권한이 없음",
                 "실패예제":"조회 요청 실패","등록예제":"내선 204"}
        for entry,want in outputs.items():
            for path in (pkg,dest):
                self.assertEqual(native("run",path,entry).strip(),want)
        self.assertEqual(native("run",dest,"test").strip(),"2")

    def test_async_trace_order_and_scope_failure(self):
        case=next(c for c in fixtures() if c.name=="tasks")
        folder=self.base/"tasks"
        folder.mkdir()
        pkg=package(case,folder)
        trial=Trial(case,pkg,"omnis-short")
        target=folder/"after.ons"
        target.write_bytes(trial.view.apply(trial.correct))
        def trace(path):
            return [json.loads(x) for x in native("trace-tasks",path).splitlines()]
        before,after=trace(pkg),trace(target)
        self.assertEqual(before[:-1],after[:-1])
        self.assertEqual({**before[-1],"value":case.after},after[-1])
        release=next((ROOT/"output").glob("seed-0.22*/화면닫기.ons")).parent
        self.assertEqual(trace(release/"화면닫기.obc"),trace(release/"화면닫기.ons"))
        self.assertEqual(trace(release/"화면닫기.ons"),[json.loads(x) for x in (release/"화면닫기.trace.jsonl").read_bytes().splitlines()])

    def test_python_diff_is_checked_before_execution(self):
        trial = Trial(self.case,self.pkg,"python-location")
        text = self.case.python["main.py"]
        def diff(new):
            return {"diff":"".join(difflib.unified_diff(text.splitlines(True),new.splitlines(True),
                                                         "a/main.py","b/main.py",n=1))}
        apply_diff(trial,diff(text.replace("return 7","return 11")))
        with self.assertRaises(ValueError):
            apply_diff(trial,diff(text.replace("return 8","return 11")))
        invalid = diff(text.replace("return 7","return 11"))["diff"]
        with self.assertRaises(ValueError):
            apply_diff(trial,{"diff":invalid.replace("main.py","../other.py")})

    def test_equal_observable_result_can_hide_wrong_owner(self):
        case = next(c for c in held_out() if c.name=="function-tie")
        folder = self.base/"two-ones"
        folder.mkdir()
        trial = Trial(case,package(case,folder),"omnis-short")
        other = next(key for key,(_,value,_) in trial.view.rows.items()
                     if value=="1" and key!=trial.correct["row"])
        wrong = {**trial.correct,"row":other}
        dest = folder/"other.ons"
        dest.write_bytes(trial.view.apply(wrong))
        self.assertEqual(native("run",dest,case.entry).strip(),case.after)
        with self.assertRaisesRegex(ValueError,"requested edit"):
            trial.verify(wrong)


if __name__=="__main__":
    unittest.main(verbosity=2)
