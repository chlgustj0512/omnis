"""Review proven reader revocation on checked source, canonical packages and locked imports."""
from hashlib import sha256
import json
import subprocess
import sys
import unittest

from source_fixture import fixed_id, pin
from test_collections import EXE, ROOT, NativeFixture
from test_file_handoff import branches, programs
from test_files import fn

SAMPLE=ROOT/"examples/files/옛표검토.omni"
READER="file.reader"
DEST="file.receiver"
BYTE="result<option<integer>,file.error>"
MOVED="result<file.reader,file.error>"
ARGS=[("r",READER),("dst",DEST),("other",READER),("flag","boolean")]
MOVE="const fresh value:propagate(file.move_read(r,dst))"


class Readers(NativeFixture):
    def read_file(self,source,data):
        if "--standalone" not in sys.argv:
            return self.cli("run",source,"--read-file",data)
        # The current tool accepts source or OBC. The seed's run-ir entry
        # is private. Check the same outcome after saving the image instead.
        from check_refactor import run
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(dir=self.base) as tmp:
            image=Path(tmp)/"review.obc"
            run(EXE,"build",source,image)
            direct=run(EXE,"run",source,"--read-file",data)
            self.assertEqual(direct,run(EXE,"run",image,"--read-file",data))
            return direct

    def write(self,code):
        self.source.write_bytes(code.encode())
        return self.source

    def review(self,*args):
        p=subprocess.run([EXE,*args],capture_output=True,timeout=20)
        self.assertIn(p.returncode,(0,1),p.stderr)
        self.assertFalse(p.stderr)
        data=json.loads(p.stdout)
        self.assertEqual(p.returncode,int(bool(data["findings"])))
        return data

    def local(self,body,result=BYTE):
        return self.review("review-readers",self.write(fn(1,"probe",ARGS,result,body)))["findings"]

    def test_legacy_handoffs_partition_read_expiration_from_other_errors(self):
        for name,source,_ in programs():
            with self.subTest(name=name):
                report=self.review("review-readers",self.write(source))
                found=[(row["use"]["path"],row["operation"]) for row in report["findings"]]
                expected={
                    "revoked-alias":[("1-7","file.byte_at"),("1-7-1-1","file.move_read")],
                    "after-destination":[("9-3-2-1-2-1","file.byte_at")],
                }
                self.assertEqual(found,expected.get(name,[]))
                self.assertEqual(report["conditional"],[])
                if name=="after-destination":
                    hit,=report["findings"]
                    origin,=hit["scopeExits"]
                    self.assertEqual(hit["transfers"],[])
                    self.assertEqual((origin["site"]["path"],origin["acquire"]["path"],origin["operation"]),
                                     ("9-3","1-5","file.move_read"))

    def test_location_identity_bom_and_execution(self):
        source=SAMPLE.read_bytes()
        self.source.write_bytes(b"\xef\xbb\xbf"+source)
        report=self.review("review-readers",self.source,"1")
        self.assertEqual(report["sourceTextSha256"],sha256(source).hexdigest())
        item,=report["findings"]
        self.assertEqual(source[item["startByte"]:item["endByte"]].decode(),"사본")
        self.assertEqual([item["transfers"][0]["site"]["path"],item["binding"]["path"],item["use"]["path"]],["1-6","1-5","1-7"])
        self.assertEqual(self.review("review-readers",self.source,"2")["findings"],[])
        if "--standalone" in sys.argv:
            image=self.base/"reader.obc"
            self.cli("build",self.source,image)
            self.cli("check",image)
        else:
            self.cli("check",self.source)
        self.cli("review-readers",self.source,"1-2",error="E_VIEW")
        self.cli("review-readers",self.source,"99",error="E_ID")
        self.write(pin(source.decode(),"reader-location",1,True))
        self.cli("pack",self.pkg,self.source)
        result=self.review("review-readers",self.pkg,fixed_id("reader-location/1/1"))
        info=result["findings"][0]
        self.assertEqual(result["revision"],json.loads(self.pkg.read_bytes())["revision"])
        self.assertEqual(info["use"]["id"],fixed_id("reader-location/1/1-7"))
        data=ROOT/"examples/files/인사.txt"
        self.assertEqual(self.read_file(self.pkg,data),'성공(성공("expired"))')
        self.write(source.decode().replace("바이트읽기(사본","바이트읽기(새표"))
        self.assertEqual(self.review("review-readers",self.source)["findings"],[])
        self.assertEqual(self.read_file(self.source,data),'성공(성공("읽음"))')

    def test_aliases_and_stored_transfer_result(self):
        cases=branches("saved",("실패(reason)",["return file.byte_at(r,0)"]),
                       ("성공(fresh)",["return file.byte_at(alias,0)"]))
        row,=self.local(["const alias value:r","const saved value:file.move_read(r,dst)",cases])
        self.assertEqual(row["binding"]["name"],"alias")
        self.assertEqual(row["transfers"][0]["site"]["path"],"1-7")
        self.assertTrue(row["use"]["path"].endswith("-2-1"))
        clean=cases.replace("file.byte_at(alias,0)","file.byte_at(fresh,0)")
        self.assertEqual(self.local(["const alias value:r","const saved value:file.move_read(r,dst)",clean]),[])
        result=self.local([MOVE,"const copy value:r","return file.move_read(copy,dst)"],MOVED)
        self.assertEqual([r["operation"] for r in result],["file.move_read"])

    def test_joins_return_and_mutable_rebinding(self):
        # Only paths with a successful transfer reach the final read.
        guarded="if flag\n@-1 then\n@-1-1 "+MOVE+"\n@-2 else\n@-2-1 return file.byte_at(r,0)"
        self.assertEqual(len(self.local([guarded,"return file.byte_at(r,0)"])),1)
        both=guarded.replace("return file.byte_at(r,0)","const x value:1")
        self.assertFalse(self.local([both,"return file.byte_at(r,0)"]))
        always=both.replace("const x value:1",MOVE)
        row,=self.local(["const copy value:r",always,"return file.byte_at(copy,0)"])
        self.assertEqual([s["site"]["path"] for s in row["transfers"]],["1-7-1-1","1-7-2-1"])
        start=["var saved type:file.reader value:r","const alias value:saved",MOVE,"set target:saved value:other"]
        self.assertFalse(self.local([*start,"return file.byte_at(saved,0)"]))
        self.assertEqual(len(self.local([*start,"return file.byte_at(alias,0)"])),1)
        # A stored result still refers to the reader as it was at the attempt.
        body=["var saved type:file.reader value:r","const m value:file.move_read(saved,dst)",
              "set target:saved value:other","const adopted value:propagate(m)"]
        self.assertFalse(self.local([*body,"return file.byte_at(saved,0)"]))
        self.assertEqual(len(self.local([*body,"return file.byte_at(r,0)"])),1)

    def test_loops_do_not_confuse_generations_or_unreachable_uses(self):
        ops=["var saved type:file.reader value:r",MOVE,
             "loop mode:times count:2\n@-1 set target:saved value:other"]
        self.assertFalse(self.local([*ops,"return file.byte_at(saved,0)"]))
        self.assertEqual(len(self.local([*ops,"return file.byte_at(r,0)"])),1)
        for cond in ("times count:0","while test:false"):
            self.assertFalse(self.local([MOVE,"loop mode:"+cond+"\n@-1 return file.byte_at(r,0)",
                                          "return file.byte_at(fresh,0)"]))
        dead=branches("file.byte_at(r,0)",("실패(why)",["return file.byte_at(fresh,0)"]),
                      ("성공(v)",["return file.byte_at(r,0)"]))
        self.assertEqual(len(self.local([MOVE,dead])),1)

    def test_partial_branches_are_review_items_and_do_not_force_failure(self):
        branch="if flag\n@-1 then\n@-1-1 "+MOVE+"\n@-2 else\n@-2-1 const noop value:0"
        checked=branches("file.byte_at(r,0)",("실패(why)",["return ok(없음())"]),
                         ("성공(v)",["return ok(v)"]))
        report=self.review("review-readers",self.write(fn(1,"probe",ARGS,BYTE,[branch,checked])))
        self.assertEqual(report["findings"],[])
        possible,=report["conditional"]
        self.assertEqual((possible["code"],possible["operation"],possible["use"]["path"]),("conditional-reader","file.byte_at","1-7"))
        self.assertEqual([w["site"]["path"] for w in possible["transfers"]],["1-6-1-1"])

    def test_short_circuit_and_task_arguments(self):
        helper=fn(2,"accept",[("rr",READER)],"boolean",["return true"])
        for test,expected in (("flag and",0),("false and",0),("true or",0),("true and",1)):
            body=[f"const test value:{test} accept(propagate(file.move_read(r,dst)))","return file.byte_at(r,0)"]
            src=self.write(fn(1,"probe",ARGS,BYTE,body)+helper)
            self.assertEqual(len(self.review("review-readers",src)["findings"]),expected)
        worker=fn(2,"worker",[("rr",READER)],"result<boolean,text>",["return ok(true)"])
        # Direct arguments run before the task, even if its body never executes.
        result="result<result<task<boolean,text>,task.start_error>,file.error>"
        # Handle the start result before a later propagation can abandon it.
        body=[branches("task.start(worker(propagate(file.move_read(r,dst))))",
                       ("실패(e)",["return ok(err(e))"]),
                       ("성공(t)",["const v value:propagate(file.byte_at(r,0))","return ok(ok(t))"]))]
        self.assertEqual(len(self.review("review-readers",self.write(fn(1,"probe",ARGS,result,body)+worker))["findings"]),1)

    def test_locked_forwarders_follow_named_arguments_and_yield_real_ids(self):
        lib=fn(1,"give",[("dest",DEST),("item",READER)],MOVED,["return file.move_read(item,dest)"])
        lib+=fn(2,"passOn",[("a",READER),("b",DEST)],MOVED,["return give(item:a,dest:b)"])
        lib+=fn(3,"peek",[("item",READER)],BYTE,["return file.byte_at(item,0)"])
        lib=lib.replace("function give","function give module:M").replace("function passOn","function passOn module:M visibility:public").replace("function peek","function peek module:M visibility:public")
        self.cli("pack",self.pkg,self.write(pin(lib,"reader-bridge",1,True)))
        lock=self.base/"lib.lock"; self.cli("lock",lock,self.pkg,"M","A")
        body=["const alias value:r","const newReader value:propagate(A::passOn(b:dst,a:alias))","return A::peek(r)"]
        self.write(fn(1,"probe",ARGS,BYTE,body))
        report=self.review("review-readers-linked","1",lock,self.source,self.pkg)
        self.assertEqual(report["units"][1]["revision"],json.loads(self.pkg.read_bytes())["revision"])
        item,=report["findings"]
        self.assertEqual([s["id"] for s in item["transfers"][0]["route"]],[fixed_id("reader-bridge/1/"+p) for p in ("2-4","1-4")])
        self.assertEqual(item["useRoute"][0]["id"],fixed_id("reader-bridge/1/3-3"))
        self.assertEqual(item["operation"],"file.byte_at")
        self.assertEqual(self.review("review-readers-linked",fixed_id("reader-bridge/1/2"),lock,self.source,self.pkg)["findings"],[])
        self.write(fn(1,"probe",ARGS,BYTE,[body[0],body[1],"return A::peek(newReader)"]))
        self.assertFalse(self.review("review-readers-linked","1",lock,self.source,self.pkg)["findings"])


if __name__=="__main__":
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Readers))
    raise SystemExit(not result.wasSuccessful())
