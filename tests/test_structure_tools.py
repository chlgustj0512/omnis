"""Exercise revision-bound edits and reverse references through the native CLI."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import random
import subprocess
import unittest

from test_collections import EXE, ROOT, NativeFixture


class StructureTools(NativeFixture):
    def pack(self, source):
        self.source.write_bytes(source.encode())
        self.cli("pack", self.pkg, self.source)
        return json.loads(self.pkg.read_bytes())

    def impact(self, path, selector):
        return json.loads(self.cli("impact", path, selector))

    def patch(self, revision, out, *changes, base=None, error=None):
        return self.cli("patch", base or self.pkg, revision, out,
                        *(part for change in changes for part in change), error=error)

    @staticmethod
    def node(doc, kind, name=None):
        return next(n for n in doc["nodes"] if n["kind"] == kind
                    and (name is None or n["attributes"].get("name") == name))

    def test_direct_field_uses_and_conservative_callers(self):
        source = ('1 record name:선수\n1-1 field name:점수 type:option<integer>\n'
                  '2 function name:명시\n2-1 output type:option<integer>\n'
                  '2-2 return value:선수(점수:있음(5)).점수\n'
                  '3 function name:생략\n3-1 output type:선수\n3-2 return value:선수()\n'
                  '4 function name:비교\n4-1 output type:boolean\n4-2 return value:생략()=생략()\n'
                  '5 function name:main\n5-1 output type:boolean\n5-2 return value:비교()\n'
                  '6 record name:팀\n6-1 field name:점수 type:integer\n'
                  '7 function name:무관\n7-1 output type:integer\n7-2 return value:팀(점수:2).점수\n')
        doc = self.pack(source)
        plain = self.impact(self.source, "1-1")
        self.assertNotIn("revision", plain)
        self.assertEqual([n["path"] for n in plain["directUses"]], ["2-2"])
        expected = {"선수","명시","생략","비교","main"}
        self.assertEqual({n["name"] for n in plain["affectedRoots"]}, expected)
        owner = self.node(doc, "record", "선수")
        field = owner["children"][0]["id"]
        pinned = self.impact(self.pkg, field)
        self.assertEqual(pinned["selected"]["id"], field)
        self.assertEqual(pinned["revision"], doc["revision"])
        self.assertEqual({n["name"] for n in pinned["affectedRoots"]}, expected)
        self.assertEqual(len(pinned["directUses"]), 1)

    def test_inputs_local_targets_loops_and_call_cycles(self):
        source = ('1 function name:a\n1-1 input name:x type:integer\n1-2 output type:integer\n'
                  '1-3 var name:y type:integer value:x\n1-4 loop mode:times count:1\n'
                  '1-4-1 set target:y value:y+1\n1-4-2 break\n1-5 return value:b(y)\n'
                  '2 function name:b\n2-1 input name:v type:integer\n2-2 output type:integer\n'
                  '2-3 return value:a(v)\n3 function name:main\n3-1 output type:text\n'
                  '3-2 return value:"a(x) y"\n')
        self.source.write_bytes(source.encode())
        for selected, direct in [("1-1", {"1-3","2-3"}), ("1-4", {"1-4-2"}),
                                 ("1-3", {"1-4-1","1-5"}), ("1-4-1", set())]:
            with self.subTest(selected=selected):
                report = self.impact(self.source, selected)
                self.assertEqual({n["path"] for n in report["directUses"]}, direct)
                self.assertEqual({n["name"] for n in report["affectedRoots"]}, {"a","b"})
        self.cli("impact", self.source, "9999", error="E_ID")

    def test_multi_attribute_transaction_preserves_metadata_and_retries(self):
        doc = self.pack('@package "e10a25ba-63b0-49c4-952e-95b8eb899277" {"editor":"원본"}\n'
                        '1 function name:main\n1-1 output type:integer\n1-2 return value:5\n')
        initial = self.pkg.read_bytes()
        output = self.node(doc, "output")["id"]
        ret = self.node(doc, "return")["id"]
        new = self.base/"수정.ons"
        changes = [(ret,"값",'"첫줄\n둘째줄"'), (output,"종류","글자")]
        revision = self.patch(doc["revision"], new, *changes)
        updated = json.loads(new.read_bytes())
        self.assertEqual(revision, updated["revision"])
        self.assertNotEqual(revision, doc["revision"])
        self.assertEqual(self.cli("run", new).splitlines(), ["첫줄","둘째줄"])
        self.assertEqual(self.pkg.read_bytes(), initial)
        self.assertEqual(self.cli("run", self.pkg), "5")
        self.assertEqual(revision, self.patch(doc["revision"], new, *reversed(changes)))
        for key in ("extensions","roots","packageId","formatVersion"):
            self.assertEqual(updated[key], doc[key])
        for before, after in zip(doc["nodes"], updated["nodes"], strict=True):
            self.assertEqual([before[k] for k in ("kind","id","children")],
                             [after[k] for k in ("kind","id","children")])
        self.patch(doc["revision"], self.base/"오래됨.ons", *changes, base=new, error="E_REVISION")
        self.assertFalse((self.base/"오래됨.ons").exists())

    def test_rename_and_expression_bind_through_stored_ids(self):
        doc = self.pack('1 function name:main\n1-1 output type:integer\n1-2 return value:점수(x:5)\n'
                        '2 function name:점수\n2-1 input name:x type:integer\n2-2 output type:integer\n'
                        '2-3 return value:x+3\n')
        renamed = self.base/"이름.ons"
        fn = self.node(doc,"function","점수")["id"]
        param = self.node(doc,"input","x")["id"]
        self.patch(doc["revision"], renamed, (fn,"이름","최종 점수"), (param,"name","인자"))
        self.assertEqual(self.cli("run", renamed), "8")
        self.assertIn("최종 점수", self.cli("show", renamed))
        old_nodes = {n["id"]:n for n in doc["nodes"]}
        for n in json.loads(renamed.read_bytes())["nodes"]:
            if n["id"] not in {fn,param}:
                self.assertEqual(n, old_nodes[n["id"]])
        self.patch(doc["revision"], self.base/"금지.ons",
                   (self.node(doc,"function","main")["id"],"name","other"), error="E_ENTRY")

    def test_invalid_stale_duplicate_and_outside_field_keep_destinations(self):
        doc = self.pack("1 function name:main\n1-1 output type:integer\n1-2 return value:1\n")
        ret = self.node(doc,"return")["id"]
        out = self.base/"새.ons"
        for changes, code in [
            ([(ret,"value","2"),(ret,"값","3")], "E_PATCH"),
            ([(ret,"value",'"잘못된 종류"')], "E_TYPE"),
            ([(ret,"name","새 이름")], "E_PATCH"),
            ([(ret,"value","2\n900 function name:다른함수\n900-1 output type:integer\n900-2 return value:0")], "E_PATCH"),
            ([("c0b9466b-35af-48bd-a520-db7652792c2a","value","1")], "E_ID"),
        ]:
            with self.subTest(code=code, changes=changes):
                self.patch(doc["revision"], out, *changes, error=code)
                self.assertFalse(out.exists())
        self.patch("0"*64, out, (ret,"값","5"), error="E_REVISION")
        self.patch(doc["revision"], out, (ret,"value","7"), base=self.source, error="E_PATCH")
        out.write_bytes(b"existing")
        self.patch(doc["revision"], out, (ret,"value","2"), error="E_CONFLICT")
        self.assertEqual(out.read_bytes(), b"existing")

    def test_concurrent_retries_and_competing_updates(self):
        doc = self.pack("1 function name:main\n1-1 output type:integer\n1-2 return value:1\n")
        ret = self.node(doc,"return")["id"]
        def submit(pair):
            out, value = pair
            return subprocess.run([EXE,"patch",self.pkg,doc["revision"],out,ret,"value",value],
                                  capture_output=True,timeout=15)
        with ThreadPoolExecutor(max_workers=4) as pool:
            out = self.base/"같음.ons"
            equal = list(pool.map(submit, [(out,"5")]*4))
            self.assertEqual([r.returncode for r in equal], [0]*4)
            self.assertEqual(len({r.stdout for r in equal}),1)
            other = self.base/"경합.ons"
            race = list(pool.map(submit, [(other,"6"),(other,"7")]))
        self.assertEqual(sorted(r.returncode for r in race), [0,2])
        self.assertIn(b"E_CONFLICT", next(r.stderr for r in race if r.returncode))
        self.assertIn(self.cli("run",other), {"6","7"})

    def test_error_address_survives_display_changes(self):
        doc = self.pack("1 function name:main\n1-1 output type:rational\n1-2 return value:1/0\n")
        ret = self.node(doc,"return")["id"]
        run = subprocess.run([EXE,"run",self.pkg], capture_output=True,timeout=15)
        self.assertEqual(run.returncode,2)
        self.assertIn("E_ZERO_DIVIDE",run.stderr.decode())
        self.assertIn("[id="+ret+"]",run.stderr.decode())
        # Revision failure concerns the package, not the last node checked
        # while loading it.
        stale = subprocess.run([EXE,"patch",self.pkg,"0"*64,self.base/"out.ons",ret,"값","0"],
                               capture_output=True,timeout=15)
        self.assertEqual(stale.returncode,2)
        self.assertIn(b"E_REVISION",stale.stderr)
        self.assertNotIn(b"[id=",stale.stderr)

    def test_reverse_closure_matches_independent_graph_across_two_files(self):
        rng = random.Random(481)
        size = 23
        calls = [set(rng.sample(range(size),rng.randrange(4))) for _ in range(size)]
        parts = ["",""]
        for i, targets in enumerate(calls):
            pos = i + 1
            expression = "+".join(["0", *(f"f{t}()" for t in sorted(targets))])
            parts[i%2] += (f"{pos} function name:f{i}\n{pos}-1 output type:integer\n"
                           f"{pos}-2 return value:{expression}\n")
        other = self.base/"library.omni"
        self.source.write_bytes(parts[0].encode()); other.write_bytes(parts[1].encode())
        self.cli("pack",self.pkg,self.source,other)
        doc = json.loads(self.pkg.read_bytes())
        for i in range(size):
            wanted = {i}
            while True:
                callers = {j for j, targets in enumerate(calls) if targets & wanted}
                if callers <= wanted:
                    break
                wanted |= callers
            info = self.impact(self.pkg,self.node(doc,"function",f"f{i}")["id"])
            self.assertEqual({n["name"] for n in info["affectedRoots"]}, {f"f{j}" for j in wanted})
            self.assertEqual(len(info["directUses"]), sum(i in targets for targets in calls))

    def test_loop_fields_and_pattern_bound_name(self):
        doc = self.pack("1 function name:main\n1-1 output type:integer\n"
                        "1-2 var name:a type:integer value:0\n1-3 var name:b type:integer value:3\n"
                        "1-4 loop mode:times count:1\n1-4-1 set target:a value:a+2\n"
                        "1-5 loop mode:each name:i items:[1]\n1-5-1 set target:b value:b+i\n"
                        "1-6 loop mode:while test:false\n1-6-1 set target:b value:b+1\n"
                        "1-7 return value:a+b\n")
        loops = {n["attributes"]["mode"]:n for n in doc["nodes"] if n["kind"]=="loop"}
        each_set = loops["each"]["children"][0]["id"]
        updated = self.base/"수정한반복.ons"
        self.patch(doc["revision"],updated,(loops["times"]["id"],"횟수","2"),
                   (loops["each"]["id"],"모음","[3,4]"),(each_set,"대상","a"),
                   (loops["while"]["id"],"조건값","b<6"),(loops["times"]["id"],"방식","정해진횟수"))
        self.assertEqual(self.cli("run",updated),"13")
        self.assertEqual(self.cli("run",self.pkg),"6")
        contacts = self.base/"연락처.ons"
        self.cli("pack",contacts,ROOT/"examples/values/연락처.omni")
        contact = json.loads(contacts.read_bytes())
        case = self.node(contact,"case","번호")["id"]
        for key,value in [("패턴","성공(확인(있음(새번호)))"),("이름","표시 번호")]:
            target = self.base/(key+".ons")
            self.patch(contact["revision"],target,(case,key,value),base=contacts)
            self.assertEqual(self.cli("run",target,"등록예제"),"내선 204")
        self.patch(contact["revision"],self.base/"겹침.ons",(case,"이름","번호2"),
                   (case,"패턴","성공(확인(있음(새번호)))"),base=contacts,error="E_PATCH")


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(StructureTools))
    report = {"suite":"structure", "methods":result.testsRun, "passed":result.wasSuccessful(),
              "executable_sha256":sha256(EXE.read_bytes()).hexdigest()}
    (ROOT/"build"/(EXE.stem+"-structure.json")).write_text(json.dumps(report,indent=2),encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
