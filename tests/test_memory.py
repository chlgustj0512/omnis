"""Precise roots and shared values, also run with a collection at every safe point."""
from fractions import Fraction
from hashlib import sha256
import json
import os
import subprocess
import unittest
from test_collections import EXE, ROOT, NativeFixture

os.environ["OMNIS_TEST_OBC"]="1"
OLD=ROOT/"output/seed-0.14-2026-12-06"
STRESS="gc-stress" in EXE.stem


class Memory(NativeFixture):
    def check(self,source,expected):
        self.source.write_bytes(source.encode())
        self.assertEqual(self.cli("run",self.source),str(expected))

    def test_old_file_or_small_stress_equivalent(self):
        text=(OLD/"pressure14.omni").read_text(encoding="utf8")
        if STRESS:
            text=text.replace("1024","16").replace("2000","24")
        else:
            self.assertEqual(subprocess.check_output([EXE,"run",OLD/"pressure14.obc"]).strip(),b"1")
        self.check(text,1)

    def test_temporary_return_value_and_lookup(self):
        self.check("""1 function make
1-1 output list<option<list<integer>>>
1-2 return [some([2^90]),some([2^91])]
2 function main
2-1 output option<option<list<integer>>>
2-2 const picked value:make()[2]
2-3 const ignored value:make()[1]
2-4 return picked""",f"있음(있음([{2**91}]))")

    def test_pending_arguments_and_out_of_order_slots(self):
        self.check("""1 function take
1-1 input left type:list<integer>
1-2 input right type:list<integer>
1-3 output list<list<integer>>
1-4 return [left, right]
2 function make
2-1 input n type:integer
2-2 output list<integer>
2-3 return [n+18446744073709551615]
3 function main
3-1 output list<list<integer>>
3-2 return take(right:make(2),left:make(1))""",f"[[{2**64}], [{2**64+1}]]")

    def test_inline_and_boxed_compare_the_same(self):
        self.check("""1 function main
1-1 output boolean
1-2 const xs value:[[2^100]]
1-3 const picked value:xs[1]
1-4 return (picked = some([2^100]))""","참")

    def test_nested_match_of_inline_record(self):
        self.check("""1 record Box
1-1 field n type:integer
2 function main
2-1 output integer
2-2 const xs value:[Box(n:2^90)]
2-3 const ys value:[xs[1]]
2-4 대조 값:ys[1]
2-4-1 경우 패턴:있음(있음(v))
2-4-1-1 return v.n
2-4-2 경우 패턴:있음(없음)
2-4-2-1 return 0
2-4-3 경우 패턴:없음
2-4-3-1 return 1""",2**90)

    def test_loop_keeps_its_initial_collection(self):
        self.check("""1 function main
1-1 output integer
1-2 var xs type:list<integer> value:[2^80,2^80,2^80]
1-3 var total type:integer value:0
1-4 loop mode:each name:x items:xs
1-4-1 set target:xs value:[1]
1-4-2 set target:total value:total+x
1-5 return total""",3*2**80)

    def test_shared_prefix_branches(self):
        self.check("""1 function main
1-1 output list<list<list<integer>>>
1-2 const xs value:list.append(list<list<integer>>.of(),[5])
1-3 const ys value:list.append(xs,[6])
1-4 const zs value:list.append(xs,[7])
1-5 const ws value:list.append(ys,[8])
1-6 return [ws,ys,xs,zs]""","[[[5], [6], [8]], [[5], [6]], [[5]], [[5], [7]]]")

    def test_partial_record_and_copy(self):
        self.check("""1 record Pair
1-1 field a type:list<integer>
1-2 field b type:list<integer>
2 function make
2-1 output list<integer>
2-2 return [2^70]
3 function main
3-1 output Pair
3-2 return record.copy(Pair(a:make(),b:[0]),b:make())""",f"Pair(a: [{2**70}], b: [{2**70}])")

    def test_left_operand_during_nested_call(self):
        self.check("""1 function part
1-1 input n type:integer
1-2 output rational
1-3 return 1/(2^94+n)
2 function main
2-1 output rational
2-2 return part(1)+part(3)""",Fraction(1,2**94+1)+Fraction(1,2**94+3))

    def test_pinned_literals_in_revision_cache(self):
        source=("1 function main\n1-1 output list<integer>\n"
                "1-2 return [18446744073709551616001,18446744073709551615+1]\n")
        value=f"[18446744073709551616001, {2**64}]"
        self.check(source,value)
        rows=self.cli("run-revisions","main",*(self.source for _ in range(4)))
        self.assertEqual([(x["value"],x["reused"]) for x in map(json.loads,rows.splitlines())],
                         [(value,j) for j in [0,1,1,1]])

    def test_failure_in_partially_constructed_value(self):
        self.check("""1 function failed
1-1 output result<integer,list<integer>>
1-2 return err([2^80])
2 function main
2-1 output result<list<integer>,list<integer>>
2-2 return ok([1,propagate(failed())])""",f"실패([{2**80}])")

    def test_recursive_function_preserves_parent(self):
        self.check("""1 function recur
1-1 input n type:integer
1-2 output integer
1-3 if n=0
1-3-1 then
1-3-1-1 return 0
1-3-2 else
1-3-2-1 return (2^65 + recur(n-1))
2 function main
2-1 output integer
2-2 return recur(12)""",12*2**65)

    def test_deep_shared_graph_bounded_native_stack(self):
        # A tree-shaped value with shared subtrees. A traversal without
        # visited marks would expand exponentially in the number of nodes.
        count=48 if STRESS else 14000
        self.check(f"""1 record Cell
1-1 field a type:option<Cell>
1-2 field b type:option<Cell>
1-3 field depth type:integer
2 function main
2-1 output integer
2-2 var x type:Cell value:Cell(depth:0)
2-3 loop mode:times count:{count}
2-3-1 set target:x value:Cell(a:some(x),b:some(x),depth:x.depth+1)
2-4 return x.depth""",count)

    def test_revisions_after_collection(self):
        source=(OLD/"pressure14.omni").read_text(encoding="utf8").replace("2000","42")
        if STRESS: source=source.replace("1024","4")
        self.source.write_bytes(source.encode())
        out=self.cli("run-revisions","주함수",self.source,self.source,self.source)
        self.assertEqual([json.loads(line)["value"] for line in out.splitlines()],["1"]*3)

    @unittest.skipIf(STRESS,"full pressure uses normal GC schedule")
    def test_truly_live_over_budget_fails(self):
        text=(OLD/"pressure14.omni").read_text(encoding="utf8")
        text=text.replace("사본 종류:목록<정수>","사본 종류:목록<목록<정수>>")
        text=text.replace("값:목록.추가(원본,2)","값:목록.추가(사본,목록.추가(원본,2))")
        self.source.write_bytes(text.encode())
        self.cli("run",self.source,error="E_RESOURCE")


if __name__=="__main__":
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Memory))
    report={"suite":"memory","methods":result.testsRun,"skipped":len(result.skipped),"passed":result.wasSuccessful(),
            "executable_sha256":sha256(EXE.read_bytes()).hexdigest()}
    (ROOT/"build"/(EXE.stem+"-memory.json")).write_text(json.dumps(report,indent=2),encoding="utf8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
