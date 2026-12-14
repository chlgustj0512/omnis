"""Scope, visibility and identity across text, packages, revisions and bytecode."""
from hashlib import sha256
from itertools import product
import json
import subprocess
import unicodedata
import unittest

from test_collections import EXE, ROOT, NativeFixture
from test_package import canonical, revision

EXAMPLES=ROOT/"examples/modules"
GAME=EXAMPLES/"점수.ons"


def fn(k,name,body,opts="",result="integer"):
    return f"{k} function {name} {opts}\n{k}-1 output {result}\n{k}-2 return {body}\n"


def record(k,scope,vis="",field="integer"):
    return f"{k} record R module:{scope} {vis}\n{k}-1 field v type:{field}\n"


class Modules(NativeFixture):
    def src(self,text):
        self.source.write_bytes(text.encode("utf-8"))
        return self.source

    def error(self,code,*args):
        p=subprocess.run([EXE,*args],capture_output=True,timeout=15)
        self.assertEqual(p.returncode,2,p)
        self.assertIn(f" {code}:",p.stderr.decode())
        self.assertFalse(p.stdout)

    def test_two_modules_three_files_and_saved_image(self):
        self.cli("pack",self.pkg,*(EXAMPLES/(x+".omni") for x in ["훈련","시작","경기"]))
        self.assertEqual(self.cli("run",self.pkg),"[12, 30]")
        self.assertEqual(self.cli("run",GAME),"[12, 30]")
        image=self.base/"게임.obc"
        self.cli("build",self.pkg,image)
        self.pkg.unlink()
        self.assertEqual(subprocess.check_output([EXE,"run",image]).strip(),b"[12, 30]")
        self.assertEqual(image.read_bytes()[8],2)
        self.error("E_VISIBILITY","run",image,"경기::보너스")

    def test_one_module_across_two_files(self):
        a=self.src(fn(1,"go","helper()","module:A visibility:package"))
        b=self.base/"b.omni"
        b.write_text(fn(1,"helper",9,"module:A"))
        self.cli("pack",self.pkg,a,b)
        self.assertEqual(self.cli("run",self.pkg,"A::go"),"9")
        self.error("E_VISIBILITY","run",self.pkg,"A::helper")

    def test_six_views(self):
        contents=None
        for lang,style in product(["ko","en","both"],["--compact","--explicit"]):
            args=["--lang",lang,style]
            view=self.cli("show",GAME,*args)
            self.assertIn("경기::계산",view)
            self.assertEqual("경기::보너스" in view,style=="--explicit")
            self.assertEqual(self.cli("run",self.src(view)),"[12, 30]")
            self.assertEqual(self.cli("show",self.source,*args),view)
            image=self.base/"result.obc"
            self.cli("build",self.source,image)
            if contents is None:
                contents=image.read_bytes()
            self.assertEqual(image.read_bytes(),contents)
            image.unlink()
            pinned=self.base/"고정.omni"
            self.cli("unpack",GAME,pinned,*args)
            self.cli("pack",self.pkg,pinned)
            self.assertEqual(self.pkg.read_bytes(),GAME.read_bytes())
            pinned.unlink()
            self.pkg.unlink()

    def test_whole_module_rename_preserves_every_id_and_reference(self):
        old=json.loads(GAME.read_bytes())
        self.assertEqual(old["formatVersion"],2)
        args=["rename-module",GAME,old["revision"],self.pkg,"경기","새 경기"]
        self.assertEqual(self.cli(*args),self.cli(*args))
        new=json.loads(self.pkg.read_bytes())
        for n in old["nodes"]:
            if n["attributes"].get("module")=="경기":
                n["attributes"]["module"]="새 경기"
        old["revision"]=revision(old)
        self.assertEqual(new,old)
        self.assertEqual(self.cli("run",self.pkg),"[12, 30]")
        self.assertIn("`새 경기`::계산",self.cli("show",self.pkg))
        for name,rev,err in [("훈련",args[2],"E_NAME"),("X","bad","E_REVISION")]:
            out=self.base/"bad.ons"
            self.cli("rename-module",GAME,rev,out,"경기",name,error=err)
            self.assertFalse(out.exists())

    def test_rename_one_member_and_impact(self):
        old=json.loads(GAME.read_bytes())
        def ident(name):
            return next(n["id"] for n in old["nodes"] if n["attributes"].get("module")=="경기"
                        and n["attributes"]["name"]==name)
        key=ident("계산")
        info=json.loads(self.cli("impact",GAME,key))
        self.assertEqual(info["selected"]["module"],"경기")
        self.assertEqual(len(info["directUses"]),1)
        view=self.cli("show",GAME,key,"--deps","--dense","--compact")
        self.assertNotIn("훈련",view)
        self.cli("patch",GAME,old["revision"],self.pkg,key,"이름","더함",ident("기록"),"name","점수표")
        view=self.cli("show",self.pkg)
        for s in ("경기::더함","경기::점수표","훈련::계산","훈련::기록"):
            self.assertIn(s,view)
        self.assertEqual(self.cli("run",self.pkg),"[12, 30]")
        self.cli("patch",GAME,old["revision"],self.base/"bad.ons",key,"범위","모듈",error="E_VISIBILITY")

    def test_no_implicit_search_or_duplicate_local_names(self):
        a=fn(1,"f","1","module:A visibility:public")
        for tail in (fn(2,"main","f()"),fn(2,"f","2","module:A"),fn(2,"main","B::f()"),
                     "2 record f module:A\n2-1 field v type:integer\n"):
            self.cli("check",self.src(a+tail),error="E_NAME")

    def test_id_is_not_a_permission(self):
        uid="aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa"
        for mark in (""," visibility:module"):
            a=fn(1,"f","2",f'module:A @id:"{uid}"'+mark)
            for call in ('A::f()',f'fake@"{uid}"()',f'B::fake@"{uid}"()'):
                self.cli("run",self.src(a+fn(2,"main",call)),error="E_VISIBILITY")
        a=fn(1,"f","2",f'module:A visibility:public @id:"{uid}"')
        path=self.src(a+fn(2,"main",f'B::fake@"{uid}"()'))
        self.assertEqual(self.cli("run",path),"2")
        self.assertIn("A::f()",self.cli("show",path))

    def test_visibility_matrix_and_transitive_types(self):
        for i,owner in enumerate(["module","package","public"]):
            for j,child in enumerate(["module","package","public"]):
                code=record(1,"M","visibility:"+child)
                code+=fn(2,"f","[]","module:M visibility:"+owner,"list<option<R>>")
                self.cli("check",self.src(code),error="E_VISIBILITY" if i>j else None)
        code=record(1,"M")+"2 record Outer module:M visibility:public\n2-1 field v type:option<R>\n"
        self.cli("check",self.src(code),error="E_VISIBILITY")
        for use in (fn(2,"main","M::R(v:1).v"),fn(2,"main","[]",result="list<M::R>")):
            self.cli("check",self.src(record(1,"M")+use),error="E_VISIBILITY")
        code=record(1,"M")+fn(2,"f","R(v:6).v","module:M visibility:public")+fn(3,"main","M::f()")
        self.assertEqual(self.cli("run",self.src(code)),"6")

    def test_nominal_types_never_merge(self):
        a=record(1,"A","visibility:public")+record(2,"B","visibility:public")
        self.cli("run",self.src(a+fn(3,"main","B::R(v:1)",result="A::R")),error="E_TYPE")
        a+=fn(3,"main","list<A::R>.of(A::R(v:5))",result="list<A::R>")
        self.assertEqual(self.cli("run",self.src(a)),"[A::R(v: 5)]")

    def test_builtins_and_quoted_names(self):
        code=fn(1,"some","8",'module:"목록" visibility:public')
        code+=fn(2,"main","some(목록::some())",result="option<integer>")
        self.assertEqual(self.cli("run",self.src(code)),"있음(8)")
        self.cli("pack",self.pkg,self.source)
        self.assertEqual(self.cli("run",self.pkg),"있음(8)")
        code=fn(1,'"a::b"',"8",'module:"A B" visibility:public')
        self.assertEqual(self.cli("run",self.src(code+fn(2,"main","`A B`::`a::b`()"))),"8")
        self.assertEqual(self.cli("run",self.source,"A B::a::b"),"8")

    def test_normalized_scopes_and_rejections(self):
        raw=unicodedata.normalize("NFD","경기")
        code=fn(1,"f",2,f'module:"{raw}" visibility:package')+fn(2,"main","경기::f()")
        self.assertEqual(self.cli("run",self.src(code)),"2")
        for opts,err in [('module:"a:b"',"E_NAME"),("visibility:public","E_VISIBILITY"),
                         ("module:A visibility:all","E_VISIBILITY"),("module:A 모듈:B","E_FIELD")]:
            self.cli("check",self.src(fn(1,"f",2,opts)),error=err)

    def test_revisions_bind_same_named_functions_by_scope(self):
        def program(first,second):
            return fn(1,"f",1,"module:"+first+" visibility:public")+fn(2,"f",2,"module:"+second+" visibility:public")+fn(3,"main","A::f()")
        self.src(program("A","B"))
        other=self.base/"other.omni"
        other.write_text(program("B","A"))
        rows=self.cli("run-revisions","main",self.source,other,other).splitlines()
        self.assertEqual([json.loads(row)["value"] for row in rows],["1","2","2"])
        self.assertEqual(json.loads(rows[-1])["reused"],2)

    def test_rehashed_binary_is_rechecked(self):
        src=self.src(fn(1,"go",2,"module:Alpha visibility:public")+fn(2,"main","Alpha::go()"))
        image=self.base/"game.obc"
        self.cli("build",src,image)
        data=image.read_bytes()[:-64]
        self.assertEqual(data.count(b"\x03\x05Alpha"),1)
        for val,err in [(1,"E_VISIBILITY"),(4,"E_OBC")]:
            new=data.replace(b"\x03\x05Alpha",bytes([val])+b"\x05Alpha")
            image.write_bytes(new+sha256(new).hexdigest().encode())
            self.error(err,"check",image)

    def test_rehashed_package_is_rechecked(self):
        d=json.loads(GAME.read_bytes())
        def save():
            d["revision"]=revision(d)
            self.pkg.write_bytes(canonical(d))
        d["formatVersion"]=1
        save()
        self.cli("check",self.pkg,error="E_PACKAGE")
        d["formatVersion"]=2
        for row in d["nodes"]:
            if row["attributes"].get("module")=="훈련": row["attributes"]["visibility"]="module"
        save()
        self.cli("check",self.pkg,error="E_VISIBILITY")


if __name__=="__main__":
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Modules))
    report={"suite":"modules","methods":result.testsRun,"passed":result.wasSuccessful(),
            "executable_sha256":sha256(EXE.read_bytes()).hexdigest()}
    (ROOT/"build"/(EXE.stem+"-modules.json")).write_text(json.dumps(report,indent=2),encoding="utf8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
