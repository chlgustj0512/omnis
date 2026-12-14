"""Revision-bound tree edits, dense labels and independent ordering checks."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import combinations
import json
import random
import subprocess
import unittest

from test_collections import EXE, ROOT, NativeFixture

GAME = """@package "e10a25ba-63b0-49c4-952e-95b8eb899277" {"editor":"점수"}
7 함수 이름:주함수
7-10 output type:integer
7-20 변수 이름:점수 종류:정수 값:10
7-30 바꾸기 대상:점수 값:점수+5
7-40 set target:점수 value:점수*2
7-50 반환 값:점수
"""


def indexed(doc):
    return {n["id"]:n for n in doc["nodes"]}


class TreeEdits(NativeFixture):
    def pack(self, source):
        self.source.write_bytes(source.encode())
        self.cli("pack", self.pkg, self.source)
        self.original = self.pkg.read_bytes()
        self.doc = json.loads(self.original)
        self.out = self.base / "새 판본.ons"
        self.part = self.base / "조각.omni"

    def change(self, *operations, error=None, out=None):
        dest = out or self.out
        prior = dest.read_bytes() if dest.exists() else None
        result = self.cli("edit", self.pkg, self.doc["revision"], dest, *operations, error=error)
        self.assertEqual(self.pkg.read_bytes(),self.original)
        if error:
            self.assertEqual(dest.read_bytes() if dest.exists() else None, prior)
            return
        changed = json.loads(dest.read_bytes())
        self.assertEqual(changed["revision"], result)
        self.assertEqual(changed["packageId"], self.doc["packageId"])
        self.assertEqual(changed["extensions"], self.doc["extensions"])
        a,b = indexed(self.doc),indexed(changed)
        for key in a.keys() & b.keys():
            self.assertEqual(a[key]["attributes"], b[key]["attributes"])
        return changed

    def test_dense_view_uses_numeric_order_and_preserves_quoted_text(self):
        src = (' 9-30 return value:x\r\n9-20 const name:x value:"9-10\n9-20"\r\n'
               '9 function name:main\r\n9-10 output type:text\r\n')
        self.pack(src)
        shown = self.cli("show", self.source, "1-2", "--dense")
        self.assertIn('1-2 const name:x value:"9-10\n9-20"', shown)
        self.assertEqual(self.source.read_bytes(),src.encode())
        self.assertEqual(self.cli("show", self.pkg, "1-2", "--deps", "--dense"),
                         self.cli("show", self.pkg, "--dense"))
        report = json.loads(self.cli("impact", self.pkg, "1-2", "--dense"))
        self.assertEqual([r["path"] for r in report["directUses"]],["1-3"])
        self.assertEqual(report["revision"], self.doc["revision"])
        self.assertEqual(self.pkg.read_bytes(),self.original)

    def test_sparse_move_and_intentional_behavior_change(self):
        self.pack(GAME)
        root = self.doc["roots"][0]
        original = indexed(self.doc)
        operation = ("move","1-4","before","1-3","--dense")
        moved = self.change(*operation)
        self.assertEqual(self.change(*operation),moved)
        self.assertEqual(self.cli("run",self.pkg),"30")
        self.assertEqual(self.cli("run",self.out),"25")
        current = indexed(moved)
        self.assertEqual(set(current),set(original))
        self.assertEqual([k for k in current if current[k]!=original[k]],[root])
        a,b = [{c["id"]:c["positionKey"] for c in state[root]["children"]} for state in (original,current)]
        self.assertEqual([k for k in a if a[k]!=b[k]],[original[root]["children"][3]["id"]])
        self.change("remove","1-30",error="E_CONFLICT")

    def test_loop_target_follows_renumbering_and_whole_subtree(self):
        self.pack(GAME.replace("7-30 바꾸기 대상:점수 값:점수+5",
            '7-30 loop mode:times count:10\n7-30-5 loop mode:times count:1\n'
            '7-30-5-8 set target:점수 value:점수+5\n7-30-5-9 break target:"7-30"'))
        self.assertIn('target:"1-3"',self.cli("show",self.source,"1-3","--dense"))
        self.change("move","1-30","after","1-40")
        view = self.cli("show",self.out,"--dense")
        self.assertIn('target:"1-4"',view)
        self.source.write_bytes(view.encode())
        self.assertEqual(self.cli("run",self.source),"25")
        self.assertEqual(self.cli("run",self.out),"25")
        self.change("move","1-30-5","after","1-30",error="E_LOOP")
        self.change("move","1-30","first","1-30-5",error="E_EDIT")

    def test_insert_remove_together_and_numbered_fragment(self):
        self.pack(GAME)
        self.part.write_bytes(('9 반복 방식:정해진횟수 횟수:10\n9-3 loop mode:times count:2\n'
                               '9-3-1 set target:점수 value:점수+1\n9-3-2 break target:"9"').encode())
        d = self.change("remove","1-30","insert",self.part,"before","1-40")
        self.assertEqual(len(d["nodes"]),len(self.doc["nodes"])+3)
        self.assertEqual(self.cli("run",self.out),"22")
        self.assertIn('target:"1-3"',self.cli("show",self.out,"--dense"))

    def test_new_roots_cross_reference_and_atomic_replacement(self):
        self.pack(GAME)
        self.part.write_text("1 function name:f\n1-1 output type:integer\n1-2 return value:6",encoding="utf-8")
        ret = self.base/"ret.omni"
        ret.write_text("1 return value:f()+점수",encoding="utf-8")
        ops=("insert",self.part,"last","roots","remove","1-50","insert",ret,"last","1")
        first=self.change(*ops)
        self.assertEqual(self.change(*ops),first)
        self.assertEqual(self.cli("run",self.out),"36")

    def test_wrap_siblings_exactly_once_in_storage(self):
        self.pack(GAME)
        self.part.write_text("1 반복 방식:정해진횟수 횟수:2",encoding="utf-8")
        ops=("wrap","1-3","1-4",self.part,"--dense")
        doc=self.change(*ops)
        self.assertEqual(self.change(*ops),doc)
        self.assertEqual(len(doc["nodes"]),len(self.doc["nodes"])+1)
        self.assertEqual(self.cli("run",self.out),"70")
        self.change("wrap","1-20","1-30",self.part,error="E_ID")
        self.change("wrap","1-40","1-30",self.part,error="E_EDIT")
        self.part.write_text("1 loop mode:times count:3",encoding="utf-8")
        self.change(*ops,error="E_CONFLICT")
        self.part.write_text("1 loop mode:times count:3\n1-1 break",encoding="utf-8")
        self.change(*ops,error="E_EDIT")

    def test_wrap_preserves_original_implicit_outer_continue(self):
        self.pack(GAME.replace("7-30 바꾸기 대상:점수 값:점수+5",
                               "7-30 loop mode:times count:2\n7-30-1 set target:점수 value:점수+1\n"
                               "7-30-2 continue"))
        self.part.write_text("1 loop mode:times count:5",encoding="utf-8")
        self.change("wrap","1-30-1","1-30-2",self.part)
        self.assertIn('target:"1-3"',self.cli("show",self.out,"--dense"))
        self.assertEqual(self.cli("run",self.pkg),"24")
        self.assertEqual(self.cli("run",self.out),"24")

    def test_same_spelling_never_rebinds_to_other_variable(self):
        src = ('1 function name:main\n1-1 output type:integer\n1-2 if value:true\n'
               '1-2-1 then\n1-2-1-1 var name:x type:integer value:4\n1-2-1-2 set target:x value:x+1\n'
               '1-2-1-3 return value:x\n1-2-2 else\n1-2-2-1 var name:x type:integer value:40\n'
               '1-2-2-2 return value:x\n')
        self.pack(src)
        self.change("move","1-2-1-2","before","1-2-2-2",error="E_ID")
        self.change("remove","1-2-1-1",error="E_ID")
        self.change("remove","1-2-1","move","1-2-1-2","last","1-2-2",error="E_EDIT")

    def test_combined_moves_use_addresses_of_base_revision(self):
        self.pack(GAME.replace("7-50 반환", "7-45 loop mode:times count:2\n7-50 반환"))
        self.change("move","1-3","first","1-5","move","1-4","after","1-3","--dense")
        self.assertEqual(self.cli("run",self.out),"70")
        view = self.cli("show",self.out,"1-3","--dense")
        self.assertIn("1-3-1 set",view)
        self.assertIn("1-3-2 set",view)

    def test_field_and_input_order_preserve_explicit_bindings(self):
        self.pack('1 record name:Pair\n1-10 field name:x type:integer\n1-20 field name:y type:integer\n'
                  '2 function name:f\n2-1 input name:a type:integer\n2-2 input name:b type:integer\n'
                  '2-3 output type:integer\n2-4 return value:a-b\n'
                  '3 function name:main\n3-1 output type:integer\n3-2 const name:p value:Pair(y:9,x:2)\n'
                  '3-3 return value:f(b:p.x,a:p.y)')
        ids = {n["attributes"]["name"]:n["id"] for n in self.doc["nodes"] if "name" in n["attributes"]}
        self.change("move",ids["x"],"after",ids["y"],"move",ids["a"],"after",ids["b"])
        self.assertEqual(self.cli("run",self.out),"7")
        rows = self.cli("run-revisions","main",self.pkg,self.out).splitlines()
        self.assertEqual([json.loads(r)["value"] for r in rows],["7","7"])

    def test_illegal_edits_and_stale_revision(self):
        self.pack(GAME)
        self.cli("edit",self.pkg,"old",self.out,"remove","1-30",error="E_REVISION")
        for op,code in [(("move","1-30","after","1-50"),"E_UNREACHABLE"),
                        (("move","1-20","after","1-30"),"E_ID"),
                        (("move","1","first","1-30"),"E_EDIT"),
                        (("remove","1-50"),"E_RETURN"), (("remove","1"),"E_STRUCTURE"),
                        (("remove","unknown"),"E_ID"), (("move","1-30","around","1-40"),"E_EDIT")]:
            self.change(*op,error=code)
        original = indexed(self.doc)[self.doc["roots"][0]]["children"][2]["id"]
        self.part.write_text(f'1 set target:점수 value:9 @id:"{original}"',encoding="utf-8")
        self.change("remove","1-30","insert",self.part,"before","1-40",error="E_ID")

    def test_concurrent_retries(self):
        self.pack(GAME)
        self.part.write_text('1 set target:점수 value:8 @id:"c0b9466b-35af-48bd-a520-db7652792c2a"',encoding="utf-8")
        args=[EXE,"edit",self.pkg,self.doc["revision"],self.out,"insert",self.part,"after","1-30"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _:subprocess.run(args,capture_output=True,timeout=15),range(4)))
        self.assertEqual([r.returncode for r in results],[0]*4,[r.stderr.decode("utf8",errors="replace") for r in results])
        self.assertEqual(len({r.stdout for r in results}),1)
        self.assertEqual(self.cli("run",self.out),"16")

    def test_identical_retry_while_destination_is_open_for_reading(self):
        self.pack(GAME)
        self.part.write_text('1 set target:점수 value:8 @id:"c0b9466b-35af-48bd-a520-db7652792c2a"',encoding="utf-8")
        args=("edit",self.pkg,self.doc["revision"],self.out,"insert",self.part,"after","1-30")
        revision=self.cli(*args)
        with self.out.open("rb") as reader:
            original=reader.read()
            self.assertEqual(self.cli(*args),revision)
            self.part.write_text(self.part.read_text(encoding="utf-8").replace("value:8","value:9"),encoding="utf-8")
            self.cli(*args,error="E_CONFLICT")
        self.assertEqual(self.out.read_bytes(),original)

    def test_locked_retry_distinguishes_unreadable_from_different(self):
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL("kernel32",use_last_error=True)
        open_file=kernel.CreateFileW
        open_file.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,wintypes.LPVOID,
                            wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
        open_file.restype=wintypes.HANDLE
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        self.pack(GAME)
        self.part.write_text('1 set target:점수 value:8 @id:"c0b9466b-35af-48bd-a520-db7652792c2a"',encoding="utf-8")
        args=("edit",self.pkg,self.doc["revision"],self.out,"insert",self.part,"after","1-30")
        revision=self.cli(*args)
        handle=open_file(str(self.out),0x80000000,0,None,3,0x80,None)  # read, share none, open existing
        self.assertNotEqual(handle,ctypes.c_void_p(-1).value)
        try:
            self.cli(*args,error="E_IO")
            proc=subprocess.Popen([EXE,*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                proc.wait(timeout=0.1)
            except subprocess.TimeoutExpired:
                pass
        finally:
            kernel.CloseHandle(handle)
        stdout,stderr=proc.communicate(timeout=15)
        self.assertEqual(proc.returncode,0,stderr)
        self.assertEqual(stdout.decode().strip(),revision)
        self.assertEqual(self.cli("run",self.out),"16")

    def test_auto_id_retry_and_competing_same_size_inserts(self):
        self.pack(GAME)
        self.part.write_text("1 const name:y value:8\n2 set target:점수 value:y",encoding="utf-8")
        other = self.base/"other.omni"
        other.write_text(self.part.read_text(encoding="utf-8").replace("8","9"),encoding="utf-8")
        def submit(file):
            return subprocess.run([EXE,"edit",self.pkg,self.doc["revision"],self.out,"insert",file,
                                   "after","1-30"],capture_output=True,timeout=15)
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(submit,[self.part,other]*3))
        self.assertEqual(sorted(r.returncode for r in results),[0]*3+[2]*3)
        winners = [r.stdout.decode().strip() for r in results if r.returncode==0]
        self.assertEqual(set(winners),{json.loads(self.out.read_bytes())["revision"]})
        self.assertTrue(all(b"E_CONFLICT" in r.stderr for r in results if r.returncode))
        self.assertIn(self.cli("run",self.out),["16","18"])

    def test_large_sparse_document_small_edit(self):
        src="1 function name:main\n1-1 output type:integer\n1-2 var name:n type:integer value:0\n"
        src+="".join(f"1-{10*i} set target:n value:n+1\n" for i in range(1,1001))
        self.pack(src+"1-10001 return value:n")
        doc=self.change("move","1-10","after","1-9990")
        old,new = indexed(self.doc),indexed(doc)
        self.assertEqual([k for k in old if old[k]!=new[k]],[self.doc["roots"][0]])
        self.assertEqual(self.cli("run",self.out),"1000")

    def test_node_limit_insert_and_replay_within_arena_budget(self):
        header="1 function name:main\n1-1 output type:integer\n1-2 var name:x type:integer value:0\n"
        body="".join(f"1-{10*k} set target:x value:x+1\n" for k in range(1,4092))
        self.pack(header+body+"1-41000 return value:x\n")
        self.part.write_text("1 set target:x value:x+1",encoding="utf-8")
        ops=("insert",self.part,"before","1-10")
        doc=self.change(*ops)
        self.assertEqual(len(doc["nodes"]),4096)
        self.assertEqual(self.change(*ops),doc)
        self.assertEqual(self.cli("run",self.out),"4092")

    def test_fewest_untouched_keys_changed_against_exhaustive_search(self):
        rng = random.Random(319)
        for trial in range(36):
            keys = sorted(rng.sample(list(range(1,10))+list(range(999995,1000001)),8))
            lines = ["output type:integer",*(f"const name:x{i} value:{i}" for i in range(6)),
                     "return value:x3"]
            self.pack("1 function name:main\n"+"".join(f"1-{k} {line}\n" for k,line in zip(keys,lines)))
            root = self.doc["roots"][0]
            base = indexed(self.doc)[root]["children"]
            order = list(range(8))
            ops,moved = [],set()
            for _ in range(4):
                i,j = rng.sample(range(1,7),2)
                order.remove(i)
                order.insert(order.index(j),i)
                moved.add(i)
                ops.extend(["move",f"1-{keys[i]}","before",f"1-{keys[j]}"])
            children = indexed(self.change(*ops))[root]["children"]
            self.assertEqual([c["id"] for c in children],[base[i]["id"] for i in order])
            untouched = [(j,keys[i]) for j,i in enumerate(order) if i not in moved]
            best = 0
            for size in range(1,len(untouched)+1):
                for keep in combinations(untouched,size):
                    bounds = [(-1,0),*keep,(8,1000001)]
                    if all(b-a<=y-x for (a,x),(b,y) in zip(bounds,bounds[1:])):
                        best = size
            self.assertEqual(sum(int(children[j]["positionKey"])==v for j,v in untouched),best)
            self.out.unlink()
            self.pkg.unlink()


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(TreeEdits))
    report = {"suite":"tree-edit","methods":result.testsRun,"passed":result.wasSuccessful(),
              "ordering_examples":36,"executable_sha256":sha256(EXE.read_bytes()).hexdigest()}
    (ROOT/"build"/(EXE.stem+"-tree-edit.json")).write_text(json.dumps(report,indent=2),encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
