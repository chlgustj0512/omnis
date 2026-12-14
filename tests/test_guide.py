"""Isolated development projects and synthetic fault checks only."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import trial_guide as t
from trial_guide import f, literal, ROOT, Name, Prompt, prior
from test_reach import dev


class Guide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=TemporaryDirectory(dir=ROOT/"tmp")
        cls.home=Path(cls.tmp.name)
        cls.p=cls.home/"demo"
        cls.c=dict(dev(),roles=["동부접수","서부접수"])
        cls.c["files"]=f.build(cls.p,cls.c)
        cls.request="동부만 9에서 12로 올려 줘"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def session(self,kind):
        src,lock,*libs=literal.paths(self.p)
        editor=kind(src,lock,libs)
        editor.request_text=self.request
        return editor

    def test_native(self):
        for i,exe in enumerate([f.EXE,t.ENGINE]):
            path=self.home/f"n{i}.obc"
            f.flow.call("build",t.SRC/"이름표.omni",path,exe=exe)
            self.assertEqual(t.digest(path),Name.names_digest)
        e=self.session(Name)
        n="봄빛::바른"
        def reply(names,ids,ok,current="v",term=n):
            args=[]
            for value in ("v",current,names,ids,ok,term):
                args.extend(["--arg",literal.ui.wire(value)])
            return e.native("run",t.NAMES,"이름표::해석",*args)
        self.assertEqual(reply([n],["s1"],[True]),["OK","s1"])
        self.assertEqual(reply([n],["s1"],[True],"x"),["E_SNAPSHOT"])
        self.assertEqual(reply([n,n],["s1","s2"],[True,False]),["E_AMBIGUOUS"])
        self.assertEqual(reply([n,"봄빛::다른"],["s1","s1"],[True,True]),["E_AMBIGUOUS"])
        self.assertEqual(reply([n],["s1"],[False]),["E_PROTECTED"])
        self.assertEqual(reply([n],["s1"],[True],term="바른"),["E_UNKNOWN"])
        self.assertEqual(reply([n],[],[True]),["E_SHAPE"])

    def test_hint(self):
        a,b=self.session(prior.Filtered),self.session(Prompt)
        def query(editor):
            return editor.accept(dict(tool="list"),editor.tools())
        self.assertEqual(query(a),query(b))
        first,second=query(a),query(b)
        self.assertIn("edit",second.pop("다음선택"))
        self.assertIn("old",second.pop("수정방법"))
        self.assertEqual(first,second)
        self.assertEqual([x["command"] for x in b.log],["literals","run"]*2)
        b.request_text="한 곳을 골라 줘"
        self.assertNotIn("다음선택",query(b))
        self.assertNotIn("다음선택",query(b))

    def test_forbidden(self):
        for target,code in [("여름빛::바른","E_PROTECTED"),("봄빛::고리","E_PROTECTED"),
                            ("봄빛::바른합","E_UNKNOWN"),("봄빛::바른 ","E_UNKNOWN")]:
            e=self.session(Name)
            e.accept(dict(tool="list"),e.tools())
            result=e.accept(dict(tool="edit",target=target,at=1,old=9,new=12),e.tools())
            self.assertEqual(result["error"],code)
            self.assertFalse(any("literals" in r["command"] and r["command"]!="literals" for r in e.log))

    def test_stale_and_wrong_value(self):
        a=dict(tool="edit",target="봄빛::바른",old=9,new=12,at=1)
        for error in ["file","session","value","path","reply"]:
            e=self.session(Name)
            e.accept(dict(tool="list"),e.tools())
            if error=="file":
                with patch.object(e,"hashes",return_value=[]):
                    self.assertEqual(e.accept(a,e.tools())["status"],"stale")
            if error=="session":
                e.offer_session="old"
                self.assertEqual(e.accept(a,e.tools())["status"],"stale")
            if error=="value":
                self.assertIn("error",e.accept(dict(a,old=8),e.tools()))
            if error=="path":
                self.assertIn("error",e.accept(dict(a,at=2),e.tools()))
            if error=="reply":
                with patch.object(e,"native",return_value=["OK","s666"]), self.assertRaisesRegex(ValueError,"E_NAMES_BINDING"):
                    e.accept(a,e.tools())
            self.assertFalse(any("preview" in z["command"] for z in e.log))

    def test_same_change(self):
        c=dict(group="open",reason="early",side=0,allow=[1,2],new=12,
               steps=[dict(request=self.request)])
        for pos in (0,1):
            results=[]
            for cls in [Name,prior.Filtered,Prompt]:
                def answer(messages,schema,j):
                    a={"tool":"list"}
                    if j:
                        row=json.loads(messages[3]["content"])["편집후보"][pos]
                        a=dict(tool="edit",target=row["함수" if cls==Name else "target"],old=9,new=12,at=1)
                    return dict(answer=literal.ui.wire(a),input=1,output=1)
                with TemporaryDirectory(dir=ROOT/"tmp") as d,patch.object(f,"Editor",cls):
                    row=f.evaluate(self.p,Path(d),self.c,c,"dev",answer)
                self.assertTrue(row["verdict"]["complete"])
                results.append(row["verdict"]["files"])
            self.assertEqual(results[0],results[1])
            self.assertEqual(results[1],results[2])


if __name__=="__main__":
    unittest.main()
