"""An offline multi-consumer upgrade review checked against real links and runs."""
from hashlib import sha256
import json
import subprocess
import unittest

from source_fixture import fixed_id, pin
from test_collections import EXE, ROOT, NativeFixture
from test_modules import fn, record
from test_package import canonical, revision


PUBLIC = "module:M visibility:public"


class UpgradeReview(NativeFixture):
    def text(self, name, source):
        path = self.base/name
        path.write_bytes(source.encode())
        return path

    def package(self, name, code, family="scores"):
        src = self.text(name+".omni", pin(code, family, 1, True))
        package = self.base/(name+".ons")
        self.cli("pack",package,src)
        return package

    def lock(self, name, *imports):
        path = self.base/(name+".lock")
        self.cli("lock",path,*imports)
        return path

    def review(self, candidate, focus, *profiles, needs=False):
        args=[EXE,"review-upgrade",candidate,focus]
        for group in profiles:
            args.extend(("--consumer",*group))
        p=subprocess.run(args,capture_output=True,timeout=25)
        self.assertEqual(p.returncode,int(needs),(p.stdout,p.stderr))
        self.assertFalse(p.stderr)
        data=json.loads(p.stdout)
        self.assertIs(data["needsReview"],needs)
        self.assertEqual([r["label"] for r in data["consumers"]],[str(g[0]) for g in profiles])
        return data

    def build_run(self,name,lock,src,*libs):
        image=self.base/(name+".obc")
        self.cli("link",image,lock,src,*libs)
        self.cli("verify-link",image,lock,src,*libs)
        proc=subprocess.run([EXE,"run",image],capture_output=True,check=True,timeout=15)
        return proc.stdout.decode().strip()

    def test_mixed_pins_partial_failure_and_untouched_inputs(self):
        def score_type(field,bonus):
            return record(1,"M","visibility:public",field)+fn(2,"bonus",bonus,PUBLIC)
        old=self.package("integer",score_type("integer",1))
        middle=self.package("text",score_type("text",2))
        new=self.package("candidate",score_type("text",3))
        other=self.package("other",fn(1,"bonus",9,PUBLIC),"other")
        first=self.lock("v1",old,"M","X",other,"M","O")
        second=self.lock("v2",middle,"M","Y")
        unrelated=self.lock("separate",other,"M","Z")
        chosen=fixed_id("scores/1/1-1")
        integer=self.text("오래된 화면.omni",fn(1,"main","X::R(v:7).v+O::bonus()"))
        string=self.text("새 화면.omni",fn(1,"main",'Y::R(v:"합격").v',result="text"))
        constant=self.text("관리.omni",fn(1,"main",4))
        cases=[("stale",first,integer,middle,other),("old",first,integer,other,old),
               ("modern",second,string,middle),("unused",first,constant,old,other),
               ("another-package",unrelated,constant,other)]
        original={p:p.read_bytes() for p in self.base.iterdir()}
        report=self.review(new,chosen,*cases,needs=True)
        self.assertEqual(report["selectionStatus"],"observed")
        stale,broken,ok,unused,separate=report["consumers"]
        self.assertEqual([r["status"] for r in report["consumers"]],
                         ["baseline-error","candidate-error","checked","checked","not-imported"])
        self.assertEqual(stale["diagnostic"]["code"],"E_REVISION")
        self.assertNotIn("candidateLockSha256",stale)
        self.assertEqual(broken["diagnostic"]["code"],"E_TYPE")
        self.assertEqual(broken["diagnostic"]["path"],"1-2")
        self.assertEqual(broken["baseRevision"],json.loads(old.read_bytes())["revision"])
        self.assertNotEqual(broken["baseRevision"],ok["baseRevision"])
        self.assertEqual([n["path"] for n in broken["before"]["directUses"]],["1-2"])
        self.assertNotIn("after",broken)
        self.assertEqual(ok["before"],ok["after"])
        self.assertEqual(ok["sourceTextSha256"],sha256(string.read_bytes()).hexdigest())
        self.assertEqual(unused["before"]["affectedRoots"],[])
        self.assertNotIn("candidateLockSha256",separate)
        self.assertEqual({p:p.read_bytes() for p in self.base.iterdir()},original)
        reorder=self.review(new,chosen,*reversed(cases),needs=True)
        self.assertEqual(reorder["consumers"],list(reversed(report["consumers"])))
        candidate_x=self.lock("new-x",new,"M","X",other,"M","O")
        candidate_y=self.lock("new-y",new,"M","Y")
        self.assertEqual(broken["candidateLockSha256"],sha256(candidate_x.read_bytes()).hexdigest())
        self.assertEqual(ok["candidateLockSha256"],sha256(candidate_y.read_bytes()).hexdigest())
        self.cli("link",self.base/"rejected.obc",candidate_x,integer,other,new,error="E_TYPE")
        self.assertEqual(self.build_run("integer-before",first,integer,old,other),"16")
        self.assertEqual(self.build_run("modern",candidate_y,string,new),"합격")
        self.assertEqual(self.build_run("unused",candidate_x,constant,new,other),"4")

    def test_two_names_exchange_targets_bound_and_unbound(self):
        old=self.package("old",fn(1,"가",10,PUBLIC)+fn(2,"나",20,PUBLIC))
        new=self.package("new",fn(1,"나",10,PUBLIC)+fn(2,"가",20,PUBLIC))
        lock=self.lock("old",old,"M","경기")
        future=self.lock("new",new,"M","경기")
        raw=self.text("원문.omni",fn(1,"main","경기::가()*100+경기::나()"))
        bound=self.base/"고정.omni"
        self.cli("bind",bound,lock,raw,old)
        focus=fixed_id("scores/1/1")
        other=fixed_id("scores/1/2")
        r=self.review(new,focus,("raw",lock,raw,old),("bound",lock,bound,old),needs=True)
        raw_result,bound_result=r["consumers"]
        self.assertEqual(raw_result["status"],"reference-changed")
        changes=raw_result["changedReferences"]
        self.assertEqual([(c["beforeId"],c["afterId"]) for c in changes],[(focus,other),(other,focus)])
        self.assertEqual([raw.read_bytes()[c["startByte"]:c["endByte"]].decode() for c in changes],["경기::가","경기::나"])
        self.assertEqual(bound_result["status"],"checked")
        self.assertNotIn("changedReferences",bound_result)
        self.assertEqual(self.build_run("before",lock,raw,old),"1020")
        self.assertEqual(self.build_run("redirect",future,raw,new),"2010")
        self.assertEqual(self.build_run("preserved",future,bound,new),"1020")

    def test_types_fields_and_implicit_argument_identity(self):
        source=("1 record R module:M visibility:public\n1-1 field a type:integer\n1-2 field b type:integer\n"
                "2 record S module:M visibility:public\n2-1 field a type:integer\n2-2 field b type:integer\n"
                "3 function f module:M visibility:public\n3-1 input x type:integer\n3-2 output integer\n3-3 return x\n")
        old=self.package("api",source)
        swapped=source.replace("record R","record TEMP").replace("record S","record R").replace("record TEMP","record S")
        swapped=swapped.replace("3-1 input","3-4 input").replace("3-2 output","3-5 output").replace("3-3 return","3-6 return")
        new=self.package("swapped",swapped)
        lock=self.lock("api",old,"M","X")
        field=self.text("field.omni",fn(1,"main","X::R(a:3,b:8).b+X::f(2)"))
        nested=self.text("type.omni",fn(1,"main","[]",result="list<option<X::R>>"))
        result=self.review(new,fixed_id("scores/1/1"),("fields",lock,field,old),("type",lock,nested,old),needs=True)
        fields,types=result["consumers"]
        self.assertEqual(fields["status"],types["status"])
        changed=[(n["beforeId"],n["afterId"]) for n in fields["changedReferences"]]
        for old_path,new_path,occurrences in [("1","2",1),("1-1","2-1",1),("1-2","2-2",2),("3-1","3-4",1)]:
            self.assertEqual(changed.count((fixed_id("scores/1/"+old_path),fixed_id("scores/1/"+new_path))),occurrences)
        self.assertEqual(len(types["changedReferences"]),1)
        self.assertEqual(types["changedReferences"][0]["beforeId"],fixed_id("scores/1/1"))

    def test_added_and_removed_field_and_unknown_selector(self):
        plain=record(1,"M","visibility:public")
        extra=plain+"1-2 field extra type:option<integer>\n"
        v1=self.package("before",plain)
        v2=self.package("after",extra)
        a=self.lock("before",v1,"M","X")
        b=self.lock("after",v2,"M","X")
        src=self.text("user.omni",fn(1,"main","X::R(v:1).v"))
        focus=fixed_id("scores/1/1-2")
        added=self.review(v2,focus,("original",a,src,v1))
        self.assertTrue(added["declarationInCandidate"])
        self.assertNotIn("before",added["consumers"][0])
        self.assertEqual([n["path"] for n in added["consumers"][0]["after"]["affectedRoots"]],["1"])
        removed=self.review(v1,focus,("latest",b,src,v2))
        self.assertFalse(removed["declarationInCandidate"])
        self.assertNotIn("after",removed["consumers"][0])
        self.assertEqual(removed["consumers"][0]["before"]["selected"]["id"],focus)
        missing=fixed_id("never-existed")
        group=("--consumer","same",a,src,v1)
        self.cli("review-upgrade",v2,missing,*group,error="E_ID")
        self.cli("review-upgrade",v2,focus,*group,*group,error="E_IMPORT")
        self.cli("review-upgrade",v2,focus,error="E_IMPORT")
        uncertain=self.review(v2,missing,("incomplete",a,src,v2),needs=True)
        self.assertEqual(uncertain["selectionStatus"],"unresolved")

    def test_decoder_error_does_not_poison_next_nested_type_check(self):
        old=self.package("record",record(1,"M","visibility:public"))
        db=json.loads(old.read_bytes())
        member=next(n for n in db["nodes"] if n["kind"]=="field")
        member["attributes"]["type"]="not-a-stored-type"
        db["revision"]=revision(db)
        bad=self.base/"invalid.ons"
        bad.write_bytes(canonical(db))
        lock=self.lock("valid",old,"M","A")
        src=self.text("valid.omni",fn(1,"main","[]",result="list<option<A::R>>"))
        focus=fixed_id("scores/1/1")
        cases=[("bad",lock,src,bad),("good",lock,src,old)]
        actual=self.review(old,focus,*cases,needs=True)["consumers"]
        self.assertEqual(actual[0]["status"],"baseline-error")
        self.assertTrue(actual[0]["diagnostic"]["message"])
        self.assertEqual(actual[1],self.review(old,focus,cases[1])["consumers"][0])

    def test_individual_input_limit_or_io_error_keeps_other_rows(self):
        pkg=self.package("valid",record(1,"M","visibility:public"))
        lock=self.lock("api",pkg,"M","A")
        src=self.text("ok.omni",fn(1,"main","A::R(v:7).v"))
        oversized=self.text("large.omni"," "*(1024*1024+1))
        focus=fixed_id("scores/1/1-1")
        groups=[("too-large",lock,oversized,pkg),("missing",lock,self.base/"missing.omni",pkg),("ok",lock,src,pkg)]
        for index in range(8):
            groups.append((f"repeat-{index}",lock,src,pkg))
        rows=self.review(pkg,focus,*groups,needs=True)["consumers"]
        self.assertEqual([(r["status"],r["diagnostic"]["code"]) for r in rows[:2]],
                         [("baseline-unverified","E_RESOURCE"),("baseline-unverified","E_IO")])
        self.assertTrue(all(r["status"]=="checked" and r["before"]==r["after"]==rows[2]["after"] for r in rows[2:]))

    def test_two_imported_modules_share_a_package_and_keep_their_aliases(self):
        def library(second):
            return fn(1,"f",4,"module:M visibility:public")+fn(2,"g",6,f"module:{second} visibility:public")
        original=self.package("original",library("N"))
        candidate=self.package("moved",library("P"))
        both=self.lock("both",original,"M","A",original,"N","B")
        one=self.lock("one",original,"M","A")
        src=self.text("shared.omni",fn(1,"main","A::f()"))
        selected=fixed_id("scores/1/1")
        report=self.review(candidate,selected,("two",both,src,original),("one",one,src,original),needs=True)
        broken,ok=report["consumers"]
        self.assertEqual(broken["diagnostic"]["code"],"E_IMPORT")
        self.assertIn("N",broken["diagnostic"]["message"])
        self.assertEqual(ok["status"],"checked")
        lock=self.lock("next",candidate,"M","A")
        self.assertEqual(ok["candidateLockSha256"],sha256(lock.read_bytes()).hexdigest())
        self.assertEqual(self.build_run("single-module",lock,src,candidate),"4")


if __name__=="__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(UpgradeReview)
    result=unittest.TextTestRunner().run(suite)
    raise SystemExit(not result.wasSuccessful())
