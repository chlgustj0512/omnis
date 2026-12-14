"""Inspect compiler-produced instructions independently through the seed CLI."""
from hashlib import sha256
import json
import subprocess
import unittest

from test_collections import EXE, ROOT, NativeFixture


class CoreIR(NativeFixture):
    def series(self,entry,*paths):
        proc=subprocess.run([EXE,"run-revisions",entry,*paths],capture_output=True,timeout=30)
        self.assertEqual(proc.returncode,0,proc.stderr.decode())
        rows=[json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r["file"] for r in rows],list(map(str,paths)))
        for row,path in zip(rows,paths,strict=True):
            self.assertEqual(row["value"], self.cli("run",path,entry))
        return [(row["value"],row["lowered"],row["reused"]) for row in rows]

    def version(self,name,text):
        path=self.base/(name+".omni")
        path.write_bytes(text.encode())
        return path

    def test_revision_graph_shares_callers_not_values(self):
        source=("1 function name:main\n1-1 output type:integer\n1-2 return value:f()+f()\n"
                "2 function name:f\n2-1 output type:integer\n2-2 return value:11\n"
                "3 function name:unused\n3-1 output type:integer\n3-2 return value:3\n")
        a=self.version("하나",source)
        b=self.version("둘",source.replace("value:11","value:12"))
        c=self.version("셋",b.read_text(encoding="utf-8").replace("value:3","value:4"))
        self.assertEqual(self.series("main",a,b,c,a),[("22",2,0),("24",1,1),("24",0,2),("22",1,1)])
        bad=self.version("오류",source.replace("value:3",'value:"bad"'))
        for cmd in (["run-ir",bad],["run-revisions","main",a,bad,c]):
            p=subprocess.run([EXE,*cmd],capture_output=True,timeout=10)
            self.assertEqual(p.returncode,2)
            self.assertIn("E_TYPE:",p.stderr.decode())
            self.assertEqual(len(p.stdout.splitlines()),1 if cmd[0]=="run-revisions" else 0)

    def test_global_layout_changes_invalidate_positional_operands(self):
        text=("1 function name:f\n1-1 input name:a type:integer\n1-2 input name:b type:integer\n"
              "1-3 output type:integer\n1-4 return value:a-b\n2 function name:main\n"
              "2-1 output type:integer\n2-2 return value:f(b:3,a:8)\n")
        a=self.version("이전",text)
        b=self.version("입력순서",text.replace("1-1 input name:a","1-2 input name:a")
                                     .replace("1-2 input name:b","1-1 input name:b"))
        self.assertEqual(self.series("main",a,b,b),[("5",2,0),("5",2,0),("5",0,2)])
        rec=("1 record name:R\n1-1 field name:a type:integer\n1-2 field name:b type:text\n"
             '2 function name:main\n2-1 output type:integer\n2-2 return value:R(b:"x",a:7).a\n')
        ra=self.version("원래칸",rec)
        rb=self.version("칸순서",rec.replace("1-1 field name:a","1-2 field name:a")
                                   .replace("1-2 field name:b","1-1 field name:b"))
        self.assertEqual(self.series("main",ra,rb,rb),[("7",1,0),("7",1,0),("7",0,1)])

    def test_cached_source_maps_are_rebound_by_node(self):
        marker="249bf0b8-6110-4fb7-ad0f-310f814af393"
        source=("1 function name:main\n1-1 output type:integer\n1-2 return value:f(2)\n"
                "2 function name:f\n2-1 input name:a type:integer\n2-2 output type:integer\n"
                f'2-3 return value:(\n 9 % a) @id:"{marker}"\n')
        old=self.version("original",source)
        # Keep the helper's node texts, move its return physically before its declaration.
        header,body=source.replace("f(2)","f(0)").split("2-3 return")
        new=self.version("moved","\n\n2-3 return"+body+header)
        cold=subprocess.run([EXE,"run-ir",new],capture_output=True,timeout=10)
        self.assertEqual(cold.returncode,2)
        self.assertIn(f":4 [2-3] E_ZERO_DIVIDE:",cold.stderr.decode())
        self.assertIn(marker,cold.stderr.decode())
        warm=subprocess.run([EXE,"run-revisions","main",old,new],capture_output=True,timeout=10)
        self.assertEqual((warm.returncode,warm.stderr),(cold.returncode,cold.stderr))
        self.assertEqual(json.loads(warm.stdout)["value"],"1")

    def test_cache_preserves_literals_recursion_and_packages(self):
        for p,entry in [(ROOT/"examples/package/점수.ons","주함수"),
                        (ROOT/"examples/records/선수.omni","득점전후"),
                        (ROOT/"examples/values/연락처.omni","미확인예제"),
                        (ROOT/"examples/04-큰-정수.omni","main")]:
            one,two,three=self.series(entry,p,p,p)
            self.assertEqual([two,three],[(one[0],0,one[1])]*2)
        cycle=("1 function name:main\n1-1 output type:rational\n1-2 return value:f(2)\n"
               "2 function name:f\n2-1 input name:n type:integer\n2-2 output type:rational\n"
               "2-3 if value:n=0\n2-3-1 then\n2-3-1-1 return value:123456789123456789.175\n"
               "2-3-2 else\n2-3-2-1 return value:g(n-1)\n"
               "3 function name:g\n3-1 input name:n type:integer\n3-2 output type:rational\n"
               "3-3 return value:f(n)\n")
        p=self.version("cycle",cycle)
        fresh,warm=self.series("main",p,p)
        self.assertEqual((fresh[1:],warm[1:]),((3,0),(0,3)))

    def test_edited_persistent_package(self):
        path=ROOT/"examples/package/점수.ons"
        doc=json.loads(path.read_bytes())
        helper=next(n for n in doc["nodes"] if n["attributes"].get("name")=="점수더하기")
        ret=helper["children"][-1]["id"]
        new=self.base/"edit.ons"
        self.cli("patch",path,doc["revision"],new,ret,"값","기존 * 획득")
        self.assertEqual(self.series("주함수",path,new,new),[("5",2,0),("6",1,1),("6",0,2)])

    def test_series_resets_runtime_budget_each_time(self):
        source=("1 function name:main\n1-1 output type:integer\n1-2 var name:x type:integer value:0\n"
                "1-3 loop mode:times count:10000\n1-3-1 set target:x value:x+1\n1-4 return value:x\n")
        p=self.version("series",source)
        proc=subprocess.run([EXE,"run-revisions","main",*([p.name]*96)],cwd=self.base,
                            capture_output=True,timeout=30)
        self.assertEqual(proc.returncode,0,proc.stderr.decode())
        rows=[json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(len(rows),96)
        self.assertTrue(all(r["value"]=="10000" for r in rows))
        self.assertTrue(all(r["reused"]==1 for r in rows[1:]))
    def listing(self, path):
        doc = json.loads(self.cli("ir", path))
        self.assertEqual(doc["format"], "omnis-core-ir/1")
        for fn in doc["functions"]:
            self.assertLessEqual(fn["parameters"], len(fn["locals"]))
            self.assertEqual(fn["code"][-1]["op"], "end")
            for i in fn["code"]:
                self.assertTrue(0 <= i["type"] < len(doc["types"]))
                self.assertGreater(i["line"], 0)
                destinations = {"short":["target"], "jump":["target"], "branch":["false","true","unknown"],
                                "tag.branch":["first","second"], "iter.next":["exit"]}
                for key in destinations.get(i["op"], []):
                    self.assertTrue(0 <= i[key] < len(fn["code"]))
                if i["op"] == "call":
                    target = doc["functions"][i["callee"]]
                    self.assertEqual(sorted(i["argumentSlots"]), list(range(target["parameters"])))
        return doc

    def test_renamed_callee_keeps_id_and_named_order(self):
        self.source.write_text("1 function name:diff\n1-1 input name:a type:integer\n"
                               "1-2 input name:b type:integer\n1-3 output type:integer\n1-4 return value:a-b\n"
                               "2 function name:main\n2-1 output type:integer\n2-2 return value:diff(b:2,a:9)\n",
                               encoding="utf-8")
        self.cli("pack", self.pkg, self.source)
        before = self.listing(self.pkg)
        self.assertEqual(before, self.listing(self.pkg))
        call = next(i for f in before["functions"] for i in f["code"] if i["op"] == "call")
        callee = before["functions"][call["callee"]]
        self.assertEqual((callee["name"], call["argumentSlots"]), ("diff", [1, 0]))
        changed = self.base / "rename.ons"
        self.cli("rename", self.pkg, callee["id"], "차이", changed)
        after = self.listing(changed)
        renamed = next(f for f in after["functions"] if f["name"] == "차이")
        self.assertEqual(renamed["id"], callee["id"])
        for p in (self.pkg, changed):
            self.assertEqual(self.cli("run", p), "7")

    def test_error_identifies_caller_or_callee(self):
        template = ("1 function name:main\n1-1 output type:rational\n"
                    '1-2 return value:(1 / zero()) @id:"919bf0b8-6110-4fb7-ad0f-310f814af393"\n'
                    '2 function name:zero\n2-1 output type:integer\n'
                    '2-2 return value:VALUE @id:"249bf0b8-6110-4fb7-ad0f-310f814af393"\n')
        for value, marker in [("0","919bf0b8-6110-4fb7-ad0f-310f814af393"),
                              ("10%0","249bf0b8-6110-4fb7-ad0f-310f814af393")]:
            self.source.write_text(template.replace("VALUE", value), encoding="utf-8")
            self.cli("pack", self.pkg, self.source)
            for p in (self.source, self.pkg):
                self.cli("run", p, error="E_ZERO_DIVIDE")
                proc = subprocess.run([EXE,"run-ir",p],capture_output=True,timeout=10)
                self.assertIn(f"[id={marker}]", proc.stderr.decode())
            self.pkg.unlink()

    def test_source_and_packed_opcodes(self):
        for source in ("records/선수.omni","collections/점수판.omni","values/연락처.omni"):
            p = ROOT / "examples" / source
            self.cli("pack", self.pkg, p)
            direct, packed = self.listing(p), self.listing(self.pkg)
            def ops(doc):
                return {f["name"]:[i["op"] for i in f["code"]] for f in doc["functions"]}
            self.assertEqual(ops(direct), ops(packed))
            self.assertTrue(all("id" in i for f in packed["functions"] for i in f["code"]))
            if source.startswith("records"):
                fields = next(t["fields"] for t in packed["types"] if t.get("family") == "record")
                self.assertEqual([f["name"] for f in fields], ["성명", "점수", "별명"])
                self.assertEqual([f["slot"] for f in fields], [0, 1, 2])
            self.pkg.unlink()

    def test_listing_of_library_has_no_runtime_effect(self):
        self.source.write_text("1 function name:fail\n1-1 output type:rational\n1-2 return value:1/0\n",
                               encoding="utf-8")
        doc = self.listing(self.source)
        self.assertEqual([i["value"] for i in doc["functions"][0]["code"] if i["op"]=="constant"], ["1","0"])
        self.cli("run", self.source, error="E_ENTRY")
        self.cli("run", self.source, "fail", error="E_ZERO_DIVIDE")

    def test_propagation_in_first_named_argument(self):
        prefix = ("1 function name:f\n1-1 input name:a type:integer\n1-2 input name:b type:integer\n"
                  "1-3 output type:integer\n1-4 return value:a-b\n"
                  "2 function name:main\n2-1 output type:result<integer,text>\n")
        self.both(prefix + '2-2 return value:ok(f(b:전파(result<integer,text>.err("원인")),a:1%0))\n',
                  '실패("원인")')

    def test_multiline_runtime_locations(self):
        self.source.write_text("1 function name:main\n1-1 output type:integer\n"
                               "1-2 loop mode:times count:(\n  -1)\n1-3 return value:7\n",
                               encoding="utf-8")
        self.cli("run", self.source, error="E_DOMAIN")
        result = subprocess.run([EXE,"run-ir",self.source],capture_output=True,timeout=10)
        self.assertIn(":4 [1-2] E_DOMAIN:", result.stderr.decode())


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(CoreIR))
    report = {"suite":"core-ir","methods":result.testsRun,"passed":result.wasSuccessful(),
              "executable_sha256":sha256(EXE.read_bytes()).hexdigest()}
    (ROOT/"build"/(EXE.stem+"-core-ir.json")).write_text(json.dumps(report,indent=2),encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
