"""Checked effects, shortest witnesses, scheduling boundaries and upgrade deltas."""
from hashlib import sha256
import json
import subprocess
import unittest

from effect_examples import EXAMPLES, build_packages
from source_fixture import fixed_id, pin
from test_collections import EXE, ROOT, NativeFixture


def pairs(entries):
    return {(r["operation"],r["context"]) for r in entries}


def function(n,name,args,result,body,attributes=""):
    rows=[f"{n} function {name} {attributes}"]
    statements=[*(f"input {k} type:{v}" for k,v in args),f"output {result}",*body]
    rows.extend(f"{n}-{i} {statement}" for i,statement in enumerate(statements,1))
    return "\n".join(rows)+"\n"


class Effects(NativeFixture):
    def src(self,code):
        self.source.write_bytes(code.encode())
        return self.source

    def effects(self,source,selector):
        return json.loads(self.cli("effects",source,selector))["effects"]

    def review(self,lib,focus,lock,source,base,expected_status):
        p=subprocess.run([EXE,"review-upgrade",lib,focus,"--consumer","caller",lock,source,base],capture_output=True,timeout=25)
        self.assertEqual(p.returncode,int(expected_status!="checked"),(p.stderr,p.stdout))
        r=json.loads(p.stdout)
        row=r["consumers"][0]
        self.assertEqual(row["status"],expected_status)
        self.assertEqual(r["needsReview"],expected_status!="checked")
        return row

    def test_standalone_file_ownership_and_locations(self):
        path=ROOT/"examples/files/읽기인계.omni"
        original=json.loads(self.cli("effects",path,"3"))
        self.assertEqual(original["sourceTextSha256"],sha256(path.read_bytes().removeprefix(b"\xef\xbb\xbf")).hexdigest())
        operations=original["effects"]
        self.assertEqual(pairs(operations),{("file.open_read","scope"),("file.move_read","scope"),
                         ("file.byte_at","current"),("file.receive_here","current"),("task.scope","current"),("task.wait","current")})
        for op in operations:
            self.assertEqual(op["route"][0]["function"]["name"],"호출자")
            self.assertEqual(op["route"][-1]["action"],op["operation"])
        self.cli("pack",self.pkg,path)
        focus=json.loads(self.cli("find",self.pkg,"--name","호출자"))["matches"][0]["declaration"]["id"]
        packed=json.loads(self.cli("effects",self.pkg,focus))
        self.assertEqual(packed["revision"],json.loads(self.pkg.read_bytes())["revision"])
        self.assertEqual(pairs(packed["effects"]),pairs(operations))
        ids={n["id"] for n in json.loads(self.pkg.read_bytes())["nodes"]}
        for op in packed["effects"]:
            self.assertTrue(all(step[key]["id"] in ids for step in op["route"] for key in ("function","statement")))
        self.cli("effects",path,"1-1",error="E_VIEW")

    def test_primitive_queries_and_branch_overapproximation(self):
        code=(function(1,"fromTicket",[("t","task<integer,text>")],"option<list<task.issue>>",["return task.issues(t)"])+
              function(2,"fromReport",[("t","task.issue")],"option<list<task.issue>>",["return task.issues(t)"])+
              function(3,"inspect",[("e","file.error")],"text",["return file.error_code(e)"])+
              "4 function maybe\n4-1 input t type:task<integer,text>\n4-2 output boolean\n"
              "4-3 if false\n4-3-1 then\n4-3-1-1 return task.cancel(t)\n4-3-2 else\n4-3-2-1 return false\n")
        src=self.src(code)
        self.assertEqual(pairs(self.effects(src,"1")),{("task.issues","current")})
        self.assertEqual(self.effects(src,"2"),[])
        self.assertEqual(self.effects(src,"3"),[])
        self.assertEqual(pairs(self.effects(src,"4")),{("task.cancel","current")})

    def test_recursive_shortest_witness_and_nested_budget_and_arguments(self):
        ticket="task<integer,text>"
        code=("1 function first\n1-1 input t type:task<integer,text>\n1-2 output boolean\n"
              "1-3 return second(t)\n2 function second\n2-1 input t type:task<integer,text>\n2-2 output boolean\n"
              "2-3 if false\n2-3-1 then\n2-3-1-1 return first(t)\n2-3-2 else\n2-3-2-1 return task.cancel(t)\n")
        code+=function(3,"worker",[("v","boolean")],"result<boolean,text>",["return ok(v)"])
        code+=function(4,"budget",[("t",ticket)],"integer",["const q value:task.issues(t)","return 500"])
        code+=function(5,"launch",[("t",ticket)],"result<task<boolean,text>,task.start_error>",
                       ["return task.start(worker(first(t)),budget(t))"])
        code+=function(6,"other",[("t",ticket)],"result<integer,task_reason<text>>",["return task.wait(t)"])
        src=self.src(code)
        ops=self.effects(src,"5")
        self.assertEqual(pairs(ops),{("task.start","current"),("task.cancel","current"),("task.issues","current")})
        cancel=next(x for x in ops if x["operation"]=="task.cancel")
        self.assertEqual([s["function"]["name"] for s in cancel["route"]],["launch","first","second"])
        self.assertEqual([s["action"] for s in cancel["route"]],["call","call","task.cancel"])
        self.assertEqual(ops,self.effects(src,"5"))

    def test_nested_task_context_and_cleanup_migration(self):
        arg=[("t","task<integer,text>")]
        basecode=function(1,"work",arg,"result<boolean,task.start_error>",["return ok(task.cancel(t))"],"module:M")
        a=function(2,"api",arg,"result<boolean,task.start_error>",["return work(t)"],"module:M visibility:public")
        b=a.replace("return work(t)","return task.cleanup(work(t))")
        old=self.base/"old.ons"; new=self.base/"new.ons"
        for pkg,tail in ((old,a),(new,b)):
            self.cli("pack",pkg,self.src(pin(basecode+tail,"task-phase",1,True)))
        lock=self.base/"a.lock"; self.cli("lock",lock,old,"M","A")
        nxt=self.base/"b.lock"; self.cli("lock",nxt,new,"M","A")
        caller=self.src(function(1,"top",arg,"result<task<boolean,task.start_error>,task.start_error>",
                            ["return task.start(A::api(t))"]))
        report=json.loads(self.cli("effects-linked","1",nxt,caller,new))
        self.assertEqual(pairs(report["effects"]),{("task.start","current"),("task.cleanup","child"),("task.cancel","cleanup")})
        cancel=next(x for x in report["effects"] if x["operation"]=="task.cancel")
        self.assertEqual([s["action"] for s in cancel["route"]],["task.start","task.cleanup","task.cancel"])
        row=self.review(new,fixed_id("task-phase/1/2"),lock,caller,old,"effects-changed")
        group,=row["changedEffects"]
        self.assertEqual(group["sites"][0]["invocation"],"task.start")
        self.assertEqual(pairs(group["added"]),{("task.cleanup","current"),("task.cancel","cleanup")})
        self.assertEqual(pairs(group["removed"]),{("task.cancel","current")})

    def test_recursive_cleanup_has_two_distinct_contexts(self):
        src=self.src("1 function visit\n1-1 input t type:task<integer,text>\n"
                     "1-2 output result<boolean,task.start_error>\n1-3 if false\n1-3-1 then\n"
                     "1-3-1-1 return task.cleanup(visit(t))\n1-3-2 else\n1-3-2-1 return ok(task.cancel(t))\n")
        ops=self.effects(src,"1")
        self.assertEqual(pairs(ops),{(op,mode) for op in ("task.cancel","task.cleanup")
                                    for mode in ("current","cleanup")})
        delayed=next(item for item in ops if (item["operation"],item["context"])==("task.cancel","cleanup"))
        self.assertEqual([step["statement"]["path"] for step in delayed["route"]],["1-3-1-1","1-3-2-1"])

    def test_boundary_masking_even_when_entry_effects_match(self):
        base,new=(EXAMPLES/n for n in ("기준.ons","후보.ons"))
        lock,nxt=(EXAMPLES/n for n in ("기준.lock","후보.lock"))
        src=EXAMPLES/"안내판.omni"; focus=fixed_id("effect-score/1/3")
        self.assertEqual(pairs(json.loads(self.cli("effects-linked","2",lock,src,base))["effects"]),
                         pairs(json.loads(self.cli("effects-linked","2",nxt,src,new))["effects"]))
        row=self.review(new,focus,lock,src,base,"effects-changed")
        self.assertNotIn("changedReferences",row)
        group,=row["changedEffects"]
        self.assertEqual(group["removed"],[])
        site,=group["sites"]
        self.assertEqual(src.read_bytes()[site["startByte"]:site["endByte"]].decode(),"리그::예상")
        self.assertEqual(site["statement"]["path"],"1-4")
        self.assertEqual(pairs(group["added"]),{("file.byte_at","current"),("file.open_read","current")})
        for op in group["added"]:
            self.assertEqual([s["function"]["id"] for s in op["route"]],[focus,fixed_id("effect-score/1/1")])
            self.assertEqual(op["route"][1]["packageId"],fixed_id("effect-score"))
        self.assertEqual(self.review(base,focus,nxt,src,new,"effects-changed")["changedEffects"][0]["removed"],group["added"])
        self.assertNotIn("changedEffects",self.review(new,focus,nxt,src,new,"checked"))
        self.cli("effects-linked",focus,lock,src,new,error="E_REVISION")
        self.cli("effects-linked","3",lock,src,base,error="E_ID")
        build_packages(EXE,self.base)
        for path in (base,new,lock,nxt):
            self.assertEqual(path.read_bytes(),(self.base/path.name).read_bytes())

    def test_summary_drilldown_preserves_snapshot_and_every_witness(self):
        raw=ROOT/"examples/files/읽기인계.omni"
        for cmd in (("effects",raw,"3"),("effects-linked","2",EXAMPLES/"후보.lock",
                    EXAMPLES/"안내판.omni",EXAMPLES/"후보.ons")):
            full=json.loads(self.cli(*cmd))
            summary=json.loads(self.cli(*cmd,"--summary"))
            expected=[{k:v for k,v in e.items() if k!="route"} for e in full["effects"]]
            self.assertEqual(summary,{**full,"view":"summary","effects":expected})
            for pair,witness in zip(expected,full["effects"],strict=True):
                detail=json.loads(self.cli(*cmd,"--route",pair["operation"],pair["context"]))
                self.assertEqual(detail,{**full,"filter":pair,"effects":[witness]})
            absent=json.loads(self.cli(*cmd,"--route","task.cancel","cleanup"))
            self.assertEqual(absent["effects"],[])
            self.assertEqual(absent["filter"],{"operation":"task.cancel","context":"cleanup"})
            self.cli(*cmd,"--route","task.close","cleanup",error="E_VIEW")
            self.cli(*cmd,"--route","task.cancel",error="E_VIEW")

    def test_duplicated_calls_share_witnesses_and_rebinding_keeps_both_diagnostics(self):
        lib,base=(EXAMPLES/n for n in ("후보.ons","기준.ons")); lock=EXAMPLES/"기준.lock"
        r="result<option<integer>,file.error>"
        func=function(1,"caller",[("v","file.source")],r,
                      [*(f"const val{k} value:propagate(리그::예상(v))" for k in range(40)), "return 리그::예상(v)"])
        src=self.src(func)
        focus=fixed_id("effect-score/1/3")
        group,=self.review(lib,focus,lock,src,base,"effects-changed")["changedEffects"]
        self.assertEqual(len(group["sites"]),41)
        self.assertEqual(len(group["added"]),2)
        self.assertEqual([s["startByte"] for s in group["sites"]],sorted(s["startByte"] for s in group["sites"]))
        changed=self.base/"swap.ons"
        self.cli("patch",base,json.loads(base.read_bytes())["revision"],changed,focus,"name","기존",
                 fixed_id("effect-score/1/2"),"name","예상")
        row=self.review(changed,focus,lock,src,base,"reference-changed")
        self.assertEqual(len(row["changedEffects"][0]["sites"]),41)
        self.assertGreaterEqual(len(row["changedReferences"]),41)


if __name__=="__main__":
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Effects))
    raise SystemExit(not result.wasSuccessful())
