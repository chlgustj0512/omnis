"""Track reader generations through nominal record construction, copies, joins and imports."""
import json
import unittest

from source_fixture import fixed_id,pin
from test_collections import NativeFixture,ROOT
from test_files import fn
from test_reader_review import BYTE,MOVED,Readers

BOX="2 record Box\n2-1 field primary type:file.reader\n2-2 field spare type:file.reader\n"
NEST="3 record Chest\n3-1 field inner type:Box\n3-2 field marker type:integer\n"
ARGS=[("a","Box"),("b","Box"),("dst","file.receiver"),("flag","boolean")]
SAMPLE=ROOT/"examples/files/보관함인계.omni"


class ReaderRecords(NativeFixture):
    review=Readers.review
    read_file=Readers.read_file
    write=Readers.write

    def run_body(self,body,args=ARGS,extra="",schema=BOX+NEST):
        return self.review("review-readers",self.write(fn(1,"probe",args,BYTE,body)+schema+extra),"1")

    def test_korean_source_and_canonical_ids(self):
        original=SAMPLE.read_bytes()
        report=self.review("review-readers",SAMPLE)
        item,=report["findings"]
        self.assertEqual(report["conditional"],[])
        self.assertEqual(original[item["startByte"]:item["endByte"]].decode(),"이전.주표")
        self.assertEqual([x["path"] for x in item["fields"]],["4-1"])
        self.assertEqual((item["binding"]["path"],item["transfers"][0]["site"]["path"],item["use"]["path"]),("1-6","1-7","1-9"))
        self.cli("pack",self.pkg,self.write(pin(original.decode(),"field-sample",1,True)))
        pk=self.review("review-readers",self.pkg)
        self.assertEqual(pk["findings"][0]["fields"][0]["id"],fixed_id("field-sample/1/4-1"))
        self.assertEqual(pk["revision"],json.loads(self.pkg.read_bytes())["revision"])
        for expr in ("이후.주표","이전.예비표","이후.예비표"):
            s=original.decode().replace("바이트읽기(이전.주표","바이트읽기("+expr)
            report=self.review("review-readers",self.write(s))
            self.assertFalse(report["findings"] or report["conditional"])
            self.assertEqual(self.read_file(self.source,ROOT/"examples/files/인사.txt"),'성공(성공("읽음"))')

    def test_inherited_and_overridden_nested_fields(self):
        args=[("x","Chest"),("other","file.reader"),("dst","file.receiver")]
        start=["const old value:record.copy(x,marker:3)","const changed value:record.copy(x.inner,primary:other)",
               "const revised value:record.copy(x,inner:changed)","const now value:propagate(file.move_read(x.inner.primary,dst))"]
        for field,expected in (("old.inner.primary",1),("old.inner.spare",0),("revised.inner.primary",0),("x.inner.primary",1)):
            report=self.run_body([*start,f"return file.byte_at({field},0)"],args)
            self.assertEqual(len(report["findings"]),expected)
            self.assertFalse(report["conditional"])
            if expected:
                self.assertEqual([p["name"] for p in report["findings"][0]["fields"]],["inner","primary"])

    def test_join_keeps_each_field_bound_to_its_own_branch(self):
        common=["var selected type:Box value:a"]
        def arm(move,choose):
            return (f"const adopted value:propagate(file.move_read({move}.primary,dst))",
                    f"set target:selected value:{choose}")
        for x,y,want in (("a","b",(1,0)),("b","a",(0,0)),("a","a",(0,1))):
            t1,t2=arm("a",x); e1,e2=arm("b",y)
            choose=f"if flag\n@-1 then\n@-1-1 {t1}\n@-1-2 {t2}\n@-2 else\n@-2-1 {e1}\n@-2-2 {e2}"
            report=self.run_body([*common,choose,"return file.byte_at(selected.primary,0)"])
            self.assertEqual((len(report["findings"]),len(report["conditional"])),want)
            if want==(1,0): self.assertEqual(len(report["findings"][0]["transfers"]),2)

    def test_joined_scalar_alias_and_parallel_record_aliases(self):
        setup=["var selected type:Box value:a","var copy type:Box value:a","var direct type:file.reader value:a.primary",
               "if flag\n@-1 then\n@-1-1 const n value:0\n@-2 else\n@-2-1 set target:selected value:b\n"
               "@-2-2 set target:copy value:b\n@-2-3 set target:direct value:b.primary"]
        for first,target in (("direct","selected.primary"),("selected.primary","direct"),("copy.primary","selected.primary")):
            report=self.run_body([*setup,f"const moved value:propagate(file.move_read({first},dst))",f"return file.byte_at({target},0)"])
            self.assertEqual((len(report["findings"]),len(report["conditional"])),(1,0))

    def test_transfer_after_selection_in_both_directions(self):
        select=["var x type:Box value:a","var y type:Box value:b",
                "if flag\n@-1 then\n@-1-1 const n value:0\n@-2 else\n@-2-1 set target:x value:b\n@-2-2 set target:y value:a"]
        for moves,target,want in ((["a"],"x",(0,1)),(["x"],"a",(0,1)),(["x"],"x",(1,0)),
                                  (["x"],"y",(0,0)),(["a","b"],"x",(1,0))):
            body=select+[f"const rr{i} value:propagate(file.move_read({m}.primary,dst))" for i,m in enumerate(moves)]
            report=self.run_body([*body,f"return file.byte_at({target}.primary,0)"])
            self.assertEqual((len(report["findings"]),len(report["conditional"])),want,(moves,target))

    def test_evaluation_order_and_stored_move_result(self):
        # The first field argument snapshots the old generation. The second argument revokes it.
        body=["const x value:Box(primary:a.primary,spare:propagate(file.move_read(a.primary,dst)))",
              "return file.byte_at(x.primary,0)"]
        self.assertEqual(len(self.run_body(body)["findings"]),1)
        body[-1]="return file.byte_at(x.spare,0)"
        self.assertFalse(self.run_body(body)["findings"])
        schema=BOX+NEST+"4 record Pending\n4-1 field handoff type:"+MOVED+"\n4-2 field old type:file.reader\n"
        body=["const p value:Pending(handoff:file.move_read(a.primary,dst),old:a.primary)",
              "const moved value:propagate(p.handoff)","return file.byte_at(p.old,0)"]
        self.assertEqual(len(self.run_body(body,schema=schema)["findings"]),1)

    def test_checked_accessors_and_locked_field_declarations(self):
        lib=BOX.replace("record Box","record Box module:M visibility:public")
        lib+=NEST.replace("record Chest","record Chest module:M visibility:public")
        def public(n,name,args,ret,body):
            return fn(n,name,args,ret,[body]).replace("function "+name,"function "+name+" module:M visibility:public")
        lib+=public(4,"give",[("x","Box"),("dst","file.receiver")],MOVED,"return file.move_read(x.primary,dst)")
        lib+=public(5,"forward",[("c","Chest"),("to","file.receiver")],MOVED,"return give(dst:to,x:c.inner)")
        lib+=public(6,"peek",[("c","Chest")],BYTE,"return file.byte_at(c.inner.primary,0)")
        lib+=public(7,"getBox",[("c","Chest")],"Box","return c.inner")
        lib+=public(8,"pick",[("x","Box")],"file.reader","return x.primary")
        self.cli("pack",self.pkg,self.write(pin(lib,"record-bridge",1,True)))
        lock=self.base/"m.lock"; self.cli("lock",lock,self.pkg,"M","L")
        setup="const fresh value:propagate(L::forward(to:dst,c:c))"
        def linked(last):
            self.write(fn(1,"use",[("c","L::Chest"),("dst","file.receiver")],BYTE,[setup,last]))
            return self.review("review-readers-linked","1",lock,self.source,self.pkg)
        hit,=linked("return L::peek(c)")["findings"]
        self.assertEqual([v["id"] for v in hit["calleeFields"]],[fixed_id("record-bridge/1/"+p) for p in ("3-1","2-1")])
        self.assertEqual([v["unit"] for v in hit["transfers"][0]["route"]],[1,1])
        self.assertEqual(hit["useRoute"][0]["id"],fixed_id("record-bridge/1/6-3"))
        hit,=linked("return file.byte_at(L::pick(L::getBox(c)),0)")["findings"]
        self.assertEqual(hit["accessorRoute"][0]["id"],fixed_id("record-bridge/1/8-3"))
        self.assertFalse(linked("return file.byte_at(c.inner.spare,0)")["findings"])

    def test_wide_value_schema_and_long_copy_chain(self):
        args=[("tree","Layer24"),("dst","file.receiver")]
        schema=BOX+"".join(f"{i+3} record Layer{i}\n{i+3}-1 field left type:{child}\n{i+3}-2 field right type:{child}\n"
                           for i in range(1,25) for child in ["Box" if i==1 else f"Layer{i-1}"])
        path="tree"+".left"*24+".primary"
        result=self.run_body([f"const moved value:propagate(file.move_read({path},dst))",f"return file.byte_at({path},0)"],
                             args,schema=schema)
        self.assertEqual(len(result["findings"][0]["fields"]),25)
        setup=["var c type:Chest value:Chest(inner:a,marker:0)",
               *[f"set target:c value:record.copy(c,marker:{i})" for i in range(600)],
               "const moved value:propagate(file.move_read(a.primary,dst))"]
        self.assertEqual(len(self.run_body([*setup,"return file.byte_at(c.inner.primary,0)"])["findings"]),1)


if __name__=="__main__":
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(ReaderRecords))
    raise SystemExit(not result.wasSuccessful())
