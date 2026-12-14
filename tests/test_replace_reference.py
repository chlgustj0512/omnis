"""Exact value-read edits, scope, structural identity and observable behavior."""
import copy
import json
import subprocess
import unittest

from source_fixture import pin
from test_collections import EXE, NativeFixture, ROOT


class ReplaceReference(NativeFixture):
    def package(self, text):
        self.source.write_bytes(pin(text, "replace-ref", 1, True).encode())
        self.cli("pack", self.pkg, self.source)
        return json.loads(self.pkg.read_bytes())

    def reads(self, stmt):
        return json.loads(self.cli("read-refs", self.pkg, stmt))

    def test_repeated_reference_and_nested_expressions(self):
        doc = self.package("1 record Box\n1-1 field k type:integer\n"
                           "2 function keep\n2-1 input z type:integer\n2-2 output integer\n2-3 return z\n"
                           "3 function main\n3-1 output list<integer>\n3-2 const a value:7\n3-3 const b value:2\n"
                           "3-4 return list<integer>.of(a,Box(k:keep(z:a)).k,a-a)\n")
        read = self.reads("3-4")
        self.assertEqual(read["revision"], doc["revision"])
        self.assertEqual(read["packageId"], doc["packageId"])
        self.assertEqual([(r["index"],r["type"],r["target"]["path"]) for r in read["reads"]],
                         [(i,"integer","3-2") for i in range(4)])
        self.assertEqual(self.reads("3")["reads"], [])
        restored = self.base/"restored.omni"
        self.cli("unpack",self.pkg,restored)
        for r in read["reads"]:
            self.assertIn("a",restored.read_bytes()[r["startByte"]:r["endByte"]].decode())
        dest = self.base/"fresh.ons"
        before = self.pkg.read_bytes()
        stmt = read["statement"]["id"]
        old = read["reads"][0]["target"]["id"]
        new = next(n["id"] for n in doc["nodes"] if n["attributes"].get("name")=="b")
        args = ["replace-ref",self.pkg,doc["revision"],dest,stmt,"3",old,new]
        rev = self.cli(*args)
        self.assertEqual(self.cli(*args), rev)
        want = copy.deepcopy(doc)
        want["revision"] = rev
        expr = next(n for n in want["nodes"] if n["id"]==stmt)["attributes"]["value"]
        self.assertEqual(expr[2][2],["binary","-",["ref",old],["ref",old]])
        expr[2][2][3][1] = new
        self.assertEqual(json.loads(dest.read_bytes()),want)
        self.assertEqual(self.pkg.read_bytes(),before)
        self.assertEqual(self.cli("run",dest),"[7, 7, 5]")
        image = self.base/"candidate.obc"
        self.cli("build",dest,image)
        self.assertEqual(subprocess.check_output([EXE,"run",image],timeout=15).decode().strip(),"[7, 7, 5]")

    def test_rejection_and_atomic_publication(self):
        doc=self.package("1 function other\n1-1 input external type:integer\n1-2 output integer\n1-3 return external\n"
                         "2 function main\n2-1 output integer\n2-2 const a value:1\n2-3 const b value:2\n"
                         "2-4 const note value:\"a\"\n2-5 const saved value:a\n2-6 const later value:3\n2-7 return saved\n")
        before=self.pkg.read_bytes()
        rev=doc["revision"]
        dest=self.base/"candidate.ons"
        for index,old,new,code in (("0","2-3","2-2","E_PATCH"),("0","2-2","2-2","E_PATCH"),
                ("0","2-2","2-4","E_TYPE"),("0","2-2","1","E_TYPE"),("0","2-2","1-1","E_ID"),
                ("0","2-2","2-6","E_ID"),("0","2-2","2-5","E_ID"),("0","2-2","999","E_ID"),
                ("1","2-2","2-3","E_PATCH"),("-1","2-2","2-3","E_PATCH"),("8"*80,"2-2","2-3","E_PATCH")):
            with self.subTest(index=index,old=old,new=new):
                self.cli("replace-ref",self.pkg,rev,dest,"2-5",index,old,new,error=code)
                self.assertFalse(dest.exists())
        self.cli("replace-ref",self.pkg,"0"*64,dest,"2-5","0","2-2","2-3",error="E_REVISION")
        self.cli("read-refs",self.source,"2-5",error="E_VIEW")
        self.cli("replace-ref",self.source,rev,dest,"2-5","0","2-2","2-3",error="E_PATCH")
        self.cli("replace-ref",self.pkg,rev,dest,"2-5","0","2-2","2-3")
        content=dest.read_bytes()
        self.cli("replace-ref",self.pkg,rev,dest,"2-7","0","2-5","2-3",error="E_CONFLICT")
        self.assertEqual(dest.read_bytes(),content)
        self.assertEqual(self.pkg.read_bytes(),before)

    def test_assignment_targets_and_pattern_bindings(self):
        doc=self.package("1 function main\n1-1 output integer\n1-2 var total type:integer value:4\n"
                         "1-3 match some(3)\n1-3-1 case pattern:있음(item)\n1-3-1-1 set target:total value:total+total\n"
                         "1-3-2 case pattern:없음\n1-3-2-1 return total\n1-4 return total\n")
        self.assertEqual([v["target"]["path"] for v in self.reads("1-3-1-1")["reads"]],["1-2","1-2"])
        dest=self.base/"selected.ons"
        self.cli("replace-ref",self.pkg,doc["revision"],dest,"1-3-1-1","1","1-2","1-3-1")
        self.assertEqual(self.cli("run",dest),"7")
        self.cli("replace-ref",self.pkg,doc["revision"],self.base/"else.ons","1-3-2-1","0","1-2","1-3-1",error="E_ID")

    def test_nominal_type_and_pending_result_contract(self):
        doc=self.package("1 record A\n1-1 field n type:integer\n2 record B\n2-1 field n type:integer\n"
                         "3 function main\n3-1 output integer\n3-2 const x value:A(n:1)\n"
                         "3-3 const y value:B(n:2)\n3-4 return x.n\n")
        dest=self.base/"candidate.ons"
        self.cli("replace-ref",self.pkg,doc["revision"],dest,"3-4","0","3-2","3-3",error="E_TYPE")
        self.assertFalse(dest.exists())
        self.pkg.unlink()
        doc=self.package("1 function main\n1-1 output result<integer,text>\n"
                         "1-2 const a type:result<integer,text> value:ok(1)\n"
                         "1-3 const b type:result<integer,text> value:ok(2)\n"
                         "1-4 match a\n1-4-1 case pattern:성공(v)\n1-4-1-1 return b\n"
                         "1-4-2 case pattern:실패(e)\n1-4-2-1 return b\n")
        self.cli("replace-ref",self.pkg,doc["revision"],dest,"1-4","0","1-2","1-3",error="E_UNHANDLED")
        self.assertFalse(dest.exists())

    def test_korean_diagnosis_to_executable_candidate(self):
        doc=self.package((ROOT/"examples/files/보관함인계.omni").read_text(encoding="utf8"))
        def report(path,code):
            result=subprocess.run([EXE,"review-readers",path],capture_output=True,timeout=15)
            self.assertEqual(result.returncode,code,result.stderr)
            return json.loads(result.stdout)
        old,=report(self.pkg,1)["findings"]
        stmt=old["use"]["id"]
        selection,=self.reads(stmt)["reads"]
        self.assertEqual((selection["target"]["id"],selection["startByte"]),(old["binding"]["id"],old["startByte"]))
        dest=self.base/"repaired.ons"
        self.cli("replace-ref",self.pkg,doc["revision"],dest,stmt,str(selection["index"]),old["binding"]["id"],"1-8")
        self.assertEqual(report(dest,0)["findings"],[])
        data=ROOT/"examples/files/인사.txt"
        def trace(path):
            return [json.loads(line) for line in self.cli("trace-tasks",path,"--read-file",data).splitlines()]
        once,twice=trace(self.pkg),trace(dest)
        self.assertEqual(once[-1]["value"],'성공(성공("expired"))')
        self.assertEqual(twice[-1]["value"],'성공(성공("읽음"))')
        self.assertEqual(once[:-1],twice[:-1])
        image=self.base/"repaired.obc"
        self.cli("build",dest,image)
        self.assertEqual(trace(image),twice)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ReplaceReference)
    raise SystemExit(not unittest.TextTestRunner().run(suite).wasSuccessful())
