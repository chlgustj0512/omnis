"""Public CLI, independent structural oracle, identity, and execution of exact literal edits."""
import copy
import json
import subprocess
import unittest

from test_collections import EXE, ROOT, NativeFixture


class ReplaceInteger(NativeFixture):
    def package(self, source):
        self.source.write_text(source,encoding="utf8")
        self.cli("pack",self.pkg,self.source)
        return json.loads(self.pkg.read_bytes())

    def verify(self, doc, address, old, new, original_expr, expected_expr, result):
        target = next(n["id"] for n in doc["nodes"] if n["attributes"].get("value") == original_expr)
        dest = self.base/"candidate.ons"
        before = self.pkg.read_bytes()
        args = ["replace-int",self.pkg,doc["revision"],dest,address,str(old),str(new)]
        rev = self.cli(*args)
        self.assertEqual(self.cli(*args),rev)
        self.assertEqual(self.pkg.read_bytes(),before)
        want = copy.deepcopy(doc)
        want["revision"] = rev
        self.assertNotEqual(rev,doc["revision"])
        next(n for n in want["nodes"] if n["id"] == target)["attributes"]["value"] = expected_expr
        self.assertEqual(json.loads(dest.read_bytes()),want)
        img = self.base/"saved.obc"
        self.cli("build",dest,img)
        self.assertEqual(self.cli("run",dest),result)
        self.assertEqual(subprocess.check_output([EXE,"run",img],timeout=15).decode().strip(),result)
        return dest

    def test_record_nested_list_call_unary_sign_and_huge_integer(self):
        doc = self.package("1 record Box\n1-1 field n type:integer\n"
                           "2 function take\n2-1 input x type:integer\n2-2 output integer\n2-3 return x\n"
                           "3 function main\n3-1 output list<integer>\n"
                           "3-2 return list<integer>.of(1,Box(n:take(x:-7)).n,8)\n")
        n = next(n for n in doc["nodes"] if n["kind"]=="return" and n["attributes"]["value"][0]=="list")
        original = n["attributes"]["value"]
        updated = copy.deepcopy(original)
        call_arg = updated[2][1][1][2][0][1][2][0]
        self.assertEqual(call_arg[1],["unary","-",["integer","7"]])
        big = str(2**160+37)
        call_arg[1] = ["integer",big]
        self.verify(doc,n["id"],-7,big,original,updated,f"[1, {big}, 8]")

    def test_literal_signs_rational_text_and_unrelated_declaration(self):
        base = '1 function other\n1-1 output integer\n1-2 return 8\n2 function main\n2-1 output list<integer>\n'
        doc = self.package(base+'2-2 const note value:"8"\n2-3 const ratio value:8.0\n'
                           '2-4 return list<integer>.of(-8,8,+3,other())\n')
        node = next(n for n in doc["nodes"] if n["kind"]=="return" and n["attributes"]["value"][0]=="list")
        original = node["attributes"]["value"]
        root = next(n["id"] for n in doc["nodes"] if n["attributes"].get("name")=="main")
        for old,new,index,expected,result in [(8,-9,1,["unary","-",["integer","9"]],"[-8, -9, 3, 8]"),
                                          (3,6,2,["unary","+",["integer","6"]],"[-8, 8, 6, 8]")]:
            with self.subTest(old=old):
                updated = copy.deepcopy(original)
                updated[2][index] = expected
                self.verify(doc,root,old,new,original,updated,result)
                (self.base/"candidate.ons").unlink()
                (self.base/"saved.obc").unlink()

    def test_ambiguity_and_failures_leave_input_and_destination_intact(self):
        doc = self.package("1 function main\n1-1 output integer\n1-2 var a type:integer value:2\n"
                           "1-3 loop mode:times count:2\n1-3-1 set target:a value:a+3\n1-4 return a\n")
        before = self.pkg.read_bytes()
        dest = self.base/"result.ons"
        root = doc["roots"][0]
        for scope,old,new,base,code in [(root,"2","5",doc["revision"],"E_PATCH"),
              (root,"11","4",doc["revision"],"E_PATCH"), (root,"3","3",doc["revision"],"E_PATCH"),
              (root,"3","2+2",doc["revision"],"E_PATCH"), ("99999","3","0",doc["revision"],"E_ID"),
              (root,"3","4","0"*64,"E_REVISION")]:
            self.cli("replace-int",self.pkg,base,dest,scope,old,new,error=code)
            self.assertFalse(dest.exists())
        loop = next(n for n in doc["nodes"] if n["kind"]=="loop")
        self.cli("replace-int",self.pkg,doc["revision"],dest,loop["id"],"2","3")
        self.assertEqual(self.cli("run",dest),"11")
        self.cli("replace-int",self.pkg,doc["revision"],dest,loop["id"],"2","4",error="E_CONFLICT")
        self.assertEqual(self.cli("run",dest),"11")
        self.assertEqual(self.pkg.read_bytes(),before)

    def test_same_number_twice_in_one_expression(self):
        doc = self.package("1 function main\n1-1 output integer\n1-2 return 5+5\n")
        target = next(n["id"] for n in doc["nodes"] if n["kind"]=="return")
        dest = self.base/"ambiguous.ons"
        self.cli("replace-int",self.pkg,doc["revision"],dest,target,"5","7",error="E_PATCH")
        self.assertFalse(dest.exists())

    def test_nested_file_offset_keeps_the_required_grant_and_close_order(self):
        src = ROOT/"output/seed-0.23-dev-handoff/읽기인계.ons"
        data = ROOT/"examples/files/인사.txt"
        found = json.loads(self.cli("find",src,"--name","인계후읽기","--kind","함수"))
        func, = found["matches"]
        self.cli("replace-int",src,found["revision"],self.pkg,func["declaration"]["id"],"0","1")
        def trace(pkg):
            return [json.loads(s) for s in self.cli("trace-tasks",pkg,"--read-file",data).splitlines()]
        before, after = trace(src), trace(self.pkg)
        self.assertEqual(before[:-1],after[:-1])
        self.assertEqual(after[-1]["value"],f"성공(성공(있음({data.read_bytes()[1]})))")
        self.assertNotEqual(before[-1]["value"],after[-1]["value"])
        self.assertEqual([r["event"] for r in after if r["event"].startswith("file-")],
                         ["file-open","file-move","file-close"])
        self.cli("run",self.pkg,error="E_ENTRY")


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(ReplaceInteger))
    raise SystemExit(not result.wasSuccessful())
