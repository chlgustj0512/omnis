"""Direct offline links: identity, visibility, relocation and invalid inputs."""
from hashlib import sha256
from itertools import product
import json
import os
import subprocess
import unittest
from test_collections import EXE, ROOT, NativeFixture
from test_modules import fn, record, GAME
from test_package import canonical

START=ROOT/"examples/imports/시작.omni"
LOCK=ROOT/"examples/imports/점수.lock"
PUBLIC="module:M visibility:public"


class Imports(NativeFixture):
    def setUp(self):
        super().setUp()
        self.lock=self.base/"판본.lock"
        self.image=self.base/"결과.obc"
        self.pin=self.base/"고정.omni"

    def src(self,code):
        self.source.write_bytes(code.encode())
        return self.source

    def lib(self,code,name="가.ons"):
        dest=self.base/name
        self.cli("pack",dest,self.src(code))
        return dest

    def run_image(self,image=None,entry=None,error=None):
        args=[EXE,"run",image or self.image]+([entry] if entry else [])
        p=subprocess.run(args,capture_output=True,timeout=10,env={**os.environ,"PATH":""})
        if error:
            self.assertEqual(p.returncode,2,p)
            self.assertIn(" "+error+":",p.stderr.decode())
            return p.stderr.decode()
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertFalse(p.stderr)
        return p.stdout.decode().strip()

    def test_public_contract_only(self):
        exports=json.loads(self.cli("exports",GAME,"경기"))
        self.assertEqual([(e["module"],e["name"]) for e in exports],[("경기","기록"),("경기","계산")])
        self.assertEqual(exports[1]["inputs"],[{"name":"선수","type":"경기::기록"}])
        self.assertEqual(exports[1]["result"],"integer")
        ids=json.loads(self.cli("exports",GAME,"--ids"))
        self.assertEqual(ids[1]["inputs"][0]["type"],["record",ids[0]["id"]])
        self.cli("exports",GAME,"훈련",error="E_IMPORT")

    def test_impact_reaches_consumer_and_preserves_local_results(self):
        field=json.loads(self.cli("exports",GAME,"--ids"))[0]["fields"][0]["id"]
        alone=json.loads(self.cli("impact",GAME,field))
        raw=self.cli("impact-linked",field,LOCK,START,GAME)
        linked=json.loads(raw)
        self.assertEqual(linked["lockSha256"],sha256(LOCK.read_bytes()).hexdigest())
        self.assertEqual(linked["units"],[
            {"kind":"consumer","sourceTextSha256":sha256(START.read_bytes()).hexdigest()},
            {"kind":"package","packageId":json.loads(GAME.read_bytes())["packageId"],"revision":alone["revision"]}])
        self.assertEqual(linked["selected"],{"unit":1,**alone["selected"]})
        self.assertEqual(linked["scope"],"linked")
        narrow=json.loads(self.cli("impact-linked",field,LOCK,START,GAME,"--consumer-only"))
        expected_narrow={**linked,"scope":"consumer"}
        for group,expected in [("directUses",["1-2"]),("affectedRoots",["1"])]:
            self.assertEqual([n for n in linked[group] if n["unit"]==1],
                             [{"unit":1,**n} for n in alone[group]])
            self.assertEqual([n["path"] for n in linked[group] if n["unit"]==0],expected)
            expected_narrow[group]=[n for n in linked[group] if n["unit"]==0]
        self.assertEqual(narrow,expected_narrow)
        self.pkg.write_bytes(GAME.read_bytes())
        self.source.write_bytes(b"\xef\xbb\xbf"+START.read_bytes())
        self.assertEqual(self.cli("impact-linked",field,LOCK,self.source,self.pkg),raw)
        self.source.write_bytes(START.read_bytes()+b"\n")
        edited=json.loads(self.cli("impact-linked",field,LOCK,self.source,self.pkg))
        self.assertNotEqual(edited["units"][0],linked["units"][0])
        self.assertEqual(edited["directUses"],linked["directUses"])
        self.assertEqual(json.loads(self.cli("impact-linked","1-1",LOCK,START,GAME))["selected"],
                         {"unit":0,"kind":"output","path":"1-1"})
        self.cli("impact-linked","3",LOCK,START,GAME,error="E_ID")
        self.cli("impact-linked","00000000-0000-4000-8000-000000000000",LOCK,START,GAME,error="E_ID")
        self.cli("impact-linked",field,LOCK,START,error="E_IMPORT")

    def test_linked_impact_follows_types_and_distinguishes_identical_packages(self):
        text=record(1,"M","visibility:public","option<integer>")
        a=self.lib(text)
        b=self.lib(text,"B.ons")
        self.cli("lock",self.lock,a,"M","A",b,"M","B")
        consumer=self.src(fn(1,"main","omitted().v",result="option<integer>")+
                          fn(2,"omitted","A::R()",result="A::R")+
                          fn(3,"nested","[]",result="list<option<A::R>>")+
                          fn(4,"other","B::R().v",result="option<integer>"))
        field=json.loads(self.cli("exports",a,"--ids"))[0]["fields"][0]["id"]
        raw=self.cli("impact-linked",field,self.lock,consumer,a,b)
        self.assertEqual(self.cli("impact-linked",field,self.lock,consumer,b,a),raw)
        data=json.loads(raw)
        self.assertEqual([(n["unit"],n["path"]) for n in data["directUses"]],[(0,"1-2")])
        self.assertEqual([n["name"] for n in data["affectedRoots"] if n["unit"]==0],["main","omitted","nested"])
        roots=[n for n in data["affectedRoots"] if n["unit"]]
        self.assertEqual(len(roots),1)
        self.assertEqual(roots[0]["unit"],data["selected"]["unit"])
        self.assertEqual(data["units"][roots[0]["unit"]]["packageId"],json.loads(a.read_bytes())["packageId"])

    def test_linked_impact_checks_the_actual_upgraded_contract(self):
        old=self.lib(record(1,"M","visibility:public"))
        self.cli("lock",self.lock,old,"M","A")
        consumer=self.src(fn(1,"main","A::R(v:7).v"))
        self.cli("bind",self.pin,self.lock,consumer,old)
        api=json.loads(self.cli("exports",old,"--ids"))[0]
        field=api["fields"][0]["id"]
        def report(lock,src,lib):
            return json.loads(self.cli("impact-linked",field,lock,src,lib))
        before=report(self.lock,self.pin,old)
        line=next(n for n in before["directUses"] if n["unit"]==0)
        self.assertEqual(line["kind"],"return")
        self.assertEqual(json.loads(self.cli("impact-linked",line["id"],self.lock,self.pin,old))["selected"],line)
        self.cli("link",self.image,self.lock,self.pin,old)
        self.assertEqual(self.run_image(),"7")
        revision=json.loads(old.read_bytes())["revision"]
        new=self.base/"글자.ons"
        self.cli("patch",old,revision,new,field,"type","text")
        self.cli("impact-linked",field,self.lock,self.pin,new,error="E_REVISION")
        candidate_lock=self.base/"변경.lock"
        self.cli("lock",candidate_lock,new,"M","A")
        self.cli("impact-linked",field,candidate_lock,self.pin,new,error="E_TYPE")
        self.cli("link",self.base/"bad.obc",candidate_lock,self.pin,new,error="E_TYPE")
        self.assertFalse((self.base/"bad.obc").exists())
        corrected=self.src(fn(1,"main",'A::R(v:"완료").v',result="text"))
        after=report(candidate_lock,corrected,new)
        self.assertEqual(after["selected"]["id"],before["selected"]["id"])
        self.assertNotEqual(after["lockSha256"],before["lockSha256"])
        self.assertEqual([n["path"] for n in after["directUses"] if not n["unit"]],["1-2"])
        result=self.base/"new.obc"
        self.cli("link",result,candidate_lock,corrected,new)
        self.cli("verify-link",result,candidate_lock,corrected,new)
        self.assertEqual(self.run_image(result),"완료")

    def test_relocate_and_remove_all_build_inputs(self):
        self.pkg.write_bytes(GAME.read_bytes())
        self.cli("lock",self.lock,self.pkg,"경기","리그")
        self.assertEqual(self.lock.read_bytes(),LOCK.read_bytes())
        moved=self.pkg.rename(self.base/"moving.ons")
        self.source.write_bytes(START.read_bytes())
        self.cli("link",self.image,self.lock,self.source,moved)
        self.assertEqual(self.image.read_bytes()[8],3)
        self.assertNotIn(str(self.base).encode(),self.image.read_bytes())
        for p in (moved,self.source,self.lock): p.unlink()
        self.assertEqual(self.cli("imports",self.image),LOCK.read_text(encoding="utf8"))
        self.assertEqual(self.run_image(),"12")
        self.run_image(entry="경기::보너스",error="E_NAME")
        self.run_image(entry="리그::계산",error="E_NAME")

    def test_same_modules_in_two_packages_and_reordered_arguments(self):
        def rule(bonus):
            return fn(1,"f","helper()",PUBLIC)+fn(2,"helper",bonus,"module:M")
        a=self.lib(rule(1))
        b=self.lib(rule(2),"나.ons")
        self.cli("lock",self.lock,a,"M","A",b,"M","B")
        self.cli("lock",self.lock,b,"M","B",a,"M","A")
        src=self.src(fn(1,"main","A::f()*10+B::f()"))
        self.cli("link",self.image,self.lock,src,a,b)
        other=self.base/"other.obc"
        self.cli("link",other,self.lock,src,b,a)
        self.assertEqual(self.image.read_bytes(),other.read_bytes())
        self.assertEqual(self.run_image(),"12")
        self.cli("link",self.base/"bad.obc",self.lock,src,a,a,error="E_IMPORT")

    def test_nominal_types_keep_their_owners(self):
        text=record(1,"M","visibility:public")
        a=self.lib(text)
        b=self.lib(text,"b.ons")
        self.cli("lock",self.lock,a,"M","A",b,"M","B")
        self.cli("link",self.image,self.lock,self.src(fn(1,"main","B::R(v:1)",result="A::R")),a,b,error="E_TYPE")
        self.assertFalse(self.image.exists())
        self.cli("link",self.image,self.lock,self.src(fn(1,"main","B::R(v:1)",result="B::R")),a,b)
        self.assertEqual(self.run_image(),"B::R(v: 1)")

    def test_internal_type_and_hidden_module(self):
        code=fn(1,"f","Back::h()",PUBLIC)+fn(2,"h",11,"module:Back visibility:package")
        code+=record(3,"M","visibility:package")+fn(4,"q",9,"module:O visibility:public")
        lib=self.lib(code)
        self.cli("lock",self.lock,lib,"M","Front")
        self.cli("link",self.image,self.lock,self.src(fn(1,"main","Front::f()")),lib)
        self.assertEqual(self.run_image(),"11")
        by_name={n["attributes"].get("name"):n["id"] for n in json.loads(lib.read_bytes())["nodes"]}
        for value,err in [("M::f()","E_NAME"),("Front::R(v:2).v","E_VISIBILITY"),
                          (f'fake@"{by_name["q"]}"()', "E_VISIBILITY"),
                          (f'Front::f@"{by_name["h"]}"()', "E_VISIBILITY")]:
            out=self.base/"bad.obc"
            self.cli("link",out,self.lock,self.src(fn(1,"main",value)),lib,error=err)
            self.assertFalse(out.exists())

    def test_exposed_type_dependency(self):
        lib=self.lib(record(1,"T","visibility:public")+fn(2,"get","T::R(v:3)",PUBLIC,"T::R"))
        code=fn(1,"main","X::get().v")
        self.cli("lock",self.lock,lib,"M","X")
        self.cli("link",self.image,self.lock,self.src(code),lib,error="E_IMPORT")
        self.lock.unlink()
        self.cli("lock",self.lock,lib,"T","Types",lib,"M","X")
        self.cli("link",self.image,self.lock,self.source,lib)
        self.assertEqual(self.run_image(),"3")

    def test_changed_library_and_explicit_rename_upgrade(self):
        self.cli("bind",self.pin,LOCK,START,GAME)
        rev=json.loads(GAME.read_bytes())["revision"]
        exports=json.loads(self.cli("exports",GAME,"--ids"))
        item,fun=exports
        self.cli("patch",GAME,rev,self.pkg,fun["id"],"name","더함",item["id"],"name","자료",
                 fun["inputs"][0]["id"],"name","사람",item["fields"][0]["id"],"name","기본점")
        self.cli("link",self.image,LOCK,self.pin,self.pkg,error="E_REVISION")
        self.assertFalse(self.image.exists())
        self.cli("lock",self.lock,self.pkg,"경기","새이름")
        self.cli("link",self.image,self.lock,self.pin,self.pkg)
        self.assertEqual(self.run_image(),"12")
        refreshed=self.cli("show-linked",self.lock,self.pin,self.pkg,"--lang","ko","--compact")
        for token in ("새이름::더함","새이름::자료","사람:","기본점:"):
            self.assertIn(token,refreshed)
        self.assertNotIn("리그",refreshed)

    def test_visibility_narrowing_even_on_pinned_calls(self):
        self.cli("bind",self.pin,LOCK,START,GAME)
        func=json.loads(self.cli("exports",GAME,"--ids"))[1]
        self.cli("patch",GAME,json.loads(GAME.read_bytes())["revision"],self.pkg,func["id"],"범위","패키지")
        self.cli("lock",self.lock,self.pkg,"경기","리그")
        self.cli("link",self.image,self.lock,self.pin,self.pkg,error="E_VISIBILITY")
        self.assertFalse(self.image.exists())

    def test_bilingual_projection_and_idempotent_pinning(self):
        self.cli("bind",self.pin,LOCK,START,GAME)
        self.cli("bind",self.base/"twice.omni",LOCK,self.pin,GAME)
        self.assertEqual((self.base/"twice.omni").read_bytes(),self.pin.read_bytes())
        images=set()
        for lang,labels in product(["en","ko","both"],["--explicit","--compact"]):
            view=self.cli("show-linked",LOCK,self.pin,GAME,"--lang",lang,labels)
            self.assertNotIn("@",view)
            self.assertNotIn("보너스",view)
            self.cli("link",self.image,LOCK,self.src(view),GAME)
            self.assertEqual(self.run_image(),"12")
            images.add(self.image.read_bytes())
            self.image.unlink()
        self.assertEqual(len(images),1)

    def test_wrong_package_missing_file_and_self_link(self):
        lib=self.lib(fn(1,"f",9,PUBLIC))
        self.cli("link",self.image,LOCK,START,lib,error="E_IMPORT")
        self.cli("link",self.image,LOCK,START,error="E_IMPORT")
        pid=json.loads(GAME.read_bytes())["packageId"]
        self.cli("link",self.image,LOCK,self.src(f'@package "{pid}" {{}}\n'+fn(1,"main",2)),GAME,error="E_IMPORT")
        self.assertFalse(self.image.exists())

    def test_alias_and_declaration_collisions(self):
        lib=self.lib(fn(1,"f",9,PUBLIC))
        for args in [(GAME,"훈련","Test"),(GAME,"경기","A",lib,"M","A"),(lib,"M","A",lib,"M","B"),
                     (lib,"M","a::b")]:
            self.cli("lock",self.lock,*args,error="E_IMPORT")
            self.assertFalse(self.lock.exists())
        for opts,err in [("module:리그","E_IMPORT"),
                         (f'@id:"{json.loads(GAME.read_bytes())["roots"][0]}"',"E_ID")]:
            self.cli("link",self.image,LOCK,self.src(fn(1,"main",1,opts)),GAME,error=err)

    def test_invalid_lock_and_no_path_from_lock(self):
        for key,value,code in [("revision","f"*64,"E_REVISION"),("revision","0","E_IMPORT"),
                               ("path","library.ons","E_PACKAGE")]:
            d=json.loads(LOCK.read_bytes())
            d["imports"][0][key]=value
            self.lock.write_bytes(canonical(d))
            self.cli("link",self.image,self.lock,START,GAME,error=code)
            self.assertFalse(self.image.exists())

    def test_runtime_location_in_provider(self):
        lib=self.lib(fn(1,"f","1%0",PUBLIC))
        self.cli("lock",self.lock,lib,"M","X")
        self.cli("link",self.image,self.lock,self.src(fn(1,"main","X::f()")),lib)
        err=self.run_image(error="E_ZERO_DIVIDE")
        doc=json.loads(lib.read_bytes())
        self.assertIn(doc["packageId"]+".ons",err)
        self.assertIn(next(n["id"] for n in doc["nodes"] if n["kind"]=="return"),err)

    def test_omit_unreachable_helper_but_keep_recursive_callee(self):
        source=fn(1,"unused",'"DROP-THIS-TEXT"',"module:M","text")
        source+=fn(2,"start","rec(10)",PUBLIC)
        source+=("3 function rec module:M\n3-1 input n type:integer\n3-2 output integer\n"
                 "3-3 if n=0\n3-3-1 then\n3-3-1-1 return 0\n"
                 "3-3-2 else\n3-3-2-1 return (n+rec(n-1))\n")
        lib=self.lib(source)
        self.cli("lock",self.lock,lib,"M","X")
        local=fn(1,"main",0)+fn(2,"other","X::start()")
        self.cli("link",self.image,self.lock,self.src(local),lib)
        self.assertEqual(self.run_image(),"0")
        self.assertEqual(self.run_image(entry="other"),"55")
        self.assertNotIn(b"DROP-THIS-TEXT",self.image.read_bytes())
        self.assertIn(b"rec",self.image.read_bytes())

    def test_binary_reader_rechecks_boundary(self):
        lib=self.lib(fn(1,"f",2,"module:Alpha visibility:public"))
        self.cli("lock",self.lock,lib,"Alpha","X")
        self.cli("link",self.image,self.lock,self.src(fn(1,"main","X::f()")),lib)
        data=self.image.read_bytes()[:-64]
        self.assertEqual(data.count(b"\x03\x05Alpha"),1)
        data=data.replace(b"\x03\x05Alpha",b"\x02\x05Alpha")
        self.image.write_bytes(data+sha256(data).hexdigest().encode())
        self.cli("check",self.image,error="E_VISIBILITY")

    def test_rebuild_detects_a_valid_image_with_a_changed_constant(self):
        lib=self.lib(fn(1,"f",13579,PUBLIC))
        self.cli("lock",self.lock,lib,"M","X")
        src=self.src(fn(1,"main","X::f()"))
        self.cli("link",self.image,self.lock,src,lib)
        self.cli("verify-link",self.image,self.lock,src,lib)
        data=self.image.read_bytes()[:-64]
        self.assertEqual(data.count(b"\x0513579"),1)
        data=data.replace(b"\x0513579",b"\x0524680")
        alternative=data+sha256(data).hexdigest().encode()
        self.image.write_bytes(alternative)
        self.cli("check",self.image)
        self.assertEqual(self.cli("imports",self.image),self.lock.read_text(encoding="utf8"))
        self.cli("verify-link",self.image,self.lock,src,lib,error="E_VERIFY")
        self.assertEqual(self.image.read_bytes(),alternative)


if __name__=="__main__":
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Imports))
    report={"suite":"imports","methods":result.testsRun,"passed":result.wasSuccessful(),
            "executable_sha256":sha256(EXE.read_bytes()).hexdigest()}
    (ROOT/"build"/(EXE.stem+"-imports.json")).write_text(json.dumps(report,indent=2),encoding="utf8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
