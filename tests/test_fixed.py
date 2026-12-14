"""Cross-check machine integer policies against Python's exact arithmetic."""
from test_rv64 import EXE,ROOT,segment,independent,program,digest
from random import Random
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

stress="gc-stress" in EXE.name
comparisons=[]
def ty(w,s): return ("signed" if s else "unsigned")+f"<{w}>"
def limits(w,s):
    low=-(1<<(w-1)) if s else 0
    return low,low+(1<<w)-1

# Each predicate checks one independent result. False returns its number.
def matrix(w,s):
    rng=Random(w+100*s)
    t=ty(w,s)
    lo,hi=limits(w,s)
    cases=[]
    def checked(expr,n):
        fits=lo<=n<=hi
        cases.append((expr,f"(v = ({n}))" if fits else "false","false" if fits else "true"))
    def policies(op,args,n):
        a=(n-lo)%(1<<w)+lo
        b=max(lo,min(n,hi))
        for key,value in (("wrap",a),("saturate",b)):
            cases.append((f"({t}.{key}{op}({args}) = ({value}))",))
    pairs=[(hi,hi),(lo,lo),(lo,hi),(hi,lo),(rng.randint(lo,hi),rng.randint(lo,hi)),
           (lo if s else 0,-1 if s else 1)]
    for a,b in pairs:
        for op,sym,n in [("add","+",a+b),("sub","-",a-b),("mul","*",a*b)]:
            checked(f"{t}.of({a}) {sym} ({b})",n)
            policies("_"+op,f"{a},{b}",n)
    for n in (lo,hi):
        checked(f"-{t}.of({n})",-n)
    for n,src in [(-2**63,"signed<64>"),(2**64-1,"unsigned<64>"),(lo,t),(hi,t),(0,t)]:
        arg=f"{src}.of({n})"
        checked(f"{t}.checked({arg})",n)
        policies("",arg,n)
    cases.append((f"({t}.of({lo}) < {t}.of({hi}))",))
    funcs=[]
    for i,case in enumerate(cases,1):
        funcs.append(f"{i} function test{i}\n{i}-1 output boolean")
        if len(case)==1: funcs.append(f"{i}-2 return {case[0]}")
        else:
            expr,ok,err=case
            funcs.append(f"""{i}-2 대조 값:({expr})
{i}-2-1 경우 패턴:성공(v)
{i}-2-1-1 return {ok}
{i}-2-2 경우 패턴:실패(e)
{i}-2-2-1 return {err}""")
    # Return the first failing predicate number, or 0 after every check.
    j=len(cases)+1
    funcs.append(f"{j} function main\n{j}-1 output integer")
    for i in range(1,j):
        key=f"{j}-{i+1}"
        funcs.append(f"{key} if (not test{i}())\n{key}-1 then\n{key}-1-1 return {i}\n{key}-2 else")
    funcs.append(f"{j}-{j+1} return 0")
    return "\n".join(funcs),len(cases)

class Machine(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=ROOT/"build")
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        self.src=self.tmp/"원본.omni"

    def cli(self,*args,error=None):
        p=subprocess.run([EXE,*args],capture_output=True,timeout=20,env=dict(os.environ,PATH=""))
        if error:
            self.assertEqual(p.returncode,2,p.stderr.decode())
            self.assertIn(error,p.stderr.decode())
            self.assertFalse(p.stdout)
            return p.stderr.decode()
        self.assertEqual((p.returncode,p.stderr),(0,b""),p.stderr.decode())
        return p.stdout.decode().strip()

    def check(self,source,want,native=True,entry=None):
        self.src.write_bytes(source.encode())
        extra=[entry] if entry else []
        saved=self.tmp/"계산.obc"
        saved.unlink(missing_ok=True)
        self.cli("build",self.src,saved)
        for cmd,p in [("run",self.src),("run-ir",self.src),("run",saved)]:
            self.assertEqual(self.cli(cmd,p,*extra),str(want),cmd)
        if native:
            elf=self.tmp/"기계.elf"
            elf.unlink(missing_ok=True)
            self.cli("build-rv64",self.src,elf,*extra)
            raw=segment(elf)
            self.assertEqual(independent(raw)[0],str(want),"independent")
            stats=json.loads(self.cli("run-rv64",elf,"--stats"))
            self.assertEqual(stats["value"],str(want),"board")
            return dict(code=digest(raw),obc=digest(saved.read_bytes()),source=digest(source.encode()),**stats)

    def test_matrix(self):
        for w in ([1,8,64] if stress else range(1,65)):
            for s in (False,True):
                src,count=matrix(w,s)
                try: stats=self.check(src,0)
                except AssertionError as e: raise AssertionError(f"{ty(w,s)}: {e}") from e
                comparisons.append(dict(type=ty(w,s),checks=count,**stats))

    def test_examples(self):
        src=(ROOT/"examples/numbers/한칸.omni").read_text(encoding="utf8")
        for entry,want in [("주함수",'실패("E_RANGE")'),("순환예제",0),("포화예제",255),("일반예제",256)]:
            self.check(src,want,entry=entry)

    def test_call_result_and_propagation(self):
        src="""1 function stepUp
1-1 input x type:result<unsigned<8>,text>
1-2 output result<unsigned<8>,text>
1-3 const n value:propagate(x)
1-4 return n + 1
2 function main
2-1 output result<integer,text>
2-2 const y value:unsigned<8>.checked(INIT)
2-3 const r value:stepUp(y)
2-4 return ok(integer.widen(propagate(r)))"""
        for n,want in [(254,"성공(255)"),(255,'실패("E_RANGE")'),(-1,'실패("E_RANGE")')]:
            self.check(src.replace("INIT",str(n)),want)

    def test_width_and_sign(self):
        for k in ("0","65","-1","8.0","01","9999999","x"):
            self.src.write_text(program("1",f"unsigned<{k}>"),encoding="utf8")
            self.cli("check",self.src,error="E_WIDTH")
        for expr,typ,error in [
            ("-1","unsigned<8>","E_RANGE"),("128","signed<8>","E_RANGE"),
            ("1/2","unsigned<8>","E_TYPE"),("unsigned<8>.of(1+1)","unsigned<8>","E_TYPE"),
            ("signed<8>.of(1)+unsigned<8>.of(1)","signed<8>","E_TYPE"),
            ("unsigned<16>.of(1)","unsigned<8>","E_TYPE"),
            ("unsigned<8>.of(1)","integer","E_TYPE"),("unsigned<8>.of(1)+2","unsigned<8>","E_TYPE")]:
            self.src.write_text(program(expr,typ),encoding="utf8")
            self.cli("check",self.src,error=error)
        for expr in ("unsigned<8>.checked(-1)","unsigned<8>.of(255)+1","-signed<8>.of(-128)"):
            self.src.write_text(f"1 function main\n1-1 output integer\n1-2 const lost value:{expr}\n1-3 return 1",encoding="utf8")
            self.cli("check",self.src,error="E_UNHANDLED")

    def test_large_integer_and_collections(self):
        self.check(program("integer.widen(unsigned<64>.of(18446744073709551615))"),2**64-1,False)
        self.check(program("[255,0,17]","list<unsigned<8>>"),"[255, 0, 17]",False)
        self.check(program("signed<8>.wrap(2^300 - 257)","signed<8>"),-1,False)
        self.check(program("unsigned<8>.saturate(-(2^300))","unsigned<8>"),0,False)
        self.check(program("signed<64>.checked(2^300)","result<signed<64>,text>"),'실패("E_RANGE")',False)

    def test_six_views(self):
        pkg=self.tmp/"표기.ons"
        self.cli("pack",pkg,ROOT/"examples/numbers/한칸.omni")
        hashes=[]
        for lang in ("ko","en","both"):
            for style in ("--compact","--explicit"):
                view=self.cli("show",pkg,"--lang",lang,style)
                if style=="--compact":
                    self.assertNotIn(".of(",view)
                    self.assertNotIn(".만들기",view)
                edit=self.tmp/(lang+style+".omni")
                back=edit.with_suffix(".ons")
                self.cli("unpack",pkg,edit,"--lang",lang,style)
                self.cli("pack",back,edit)
                self.assertEqual(back.read_bytes(),pkg.read_bytes())
                stats=self.check(view,'실패("E_RANGE")')
                hashes.append((stats["obc"],stats["code"]))
        self.assertEqual(len(set(hashes)),1)

    def test_mixed_width_cache(self):
        files=[]
        for t in ("signed<8>","unsigned<8>","signed<9>","signed<9>"):
            path=self.tmp/f"v{len(files)}.omni"
            path.write_text(program(f"{t}.wrap(255)",t),encoding="utf8")
            files.append(path)
        data=[json.loads(x) for x in self.cli("run-revisions","main",*files).splitlines()]
        self.assertEqual([x["value"] for x in data],["-1","255","255","255"])
        self.assertEqual([x["reused"] for x in data],[0,0,0,1])

    def test_modules_and_offline_link(self):
        code="1 function light module:M visibility:public\n1-1 output unsigned<8>\n1-2 return 255"
        self.check(code,255,entry="M::light")
        self.assertEqual((self.tmp/"계산.obc").read_bytes()[8],5)
        pkg,lock,image=(self.tmp/n for n in ("light.ons","m.lock","linked.obc"))
        self.cli("pack",pkg,self.src)
        self.cli("lock",lock,pkg,"M","A")
        self.src.write_text(program("A::light() + 1","result<unsigned<8>,text>"),encoding="utf8")
        self.cli("link",image,lock,self.src,pkg)
        self.cli("verify-link",image,lock,self.src,pkg)
        self.assertEqual(image.read_bytes()[8],6)
        self.assertEqual(self.cli("run",image),'실패("E_RANGE")')

    def test_bad_wire_width_and_profile(self):
        self.check(program("255","unsigned<8>"),255)
        saved=self.tmp/"계산.obc"
        data=saved.read_bytes()[:-64]
        self.assertEqual(data[8],4)
        # Type count 7, scalar family 0, width code 2*(8-1).
        at=data.index(bytes([7,0,14]))+2
        for body in (data[:8]+bytes([1])+data[9:],data[:at]+bytes([128,1])+data[at+1:]):
            saved.write_bytes(body+digest(body).encode())
            self.cli("check",saved,error="E_OBC")
        # The literal no longer fits a malicious but valid 1-bit width.
        body=data[:at]+bytes([0])+data[at+1:]
        saved.write_bytes(body+digest(body).encode())
        self.cli("run",saved,error="E_RANGE")

    def test_native_widen_refuses_truncation(self):
        self.src.write_text(program("integer.widen(unsigned<64>.of(18446744073709551615))"),encoding="utf8")
        out=self.tmp/"native.elf"
        self.cli("build-rv64",self.src,out)
        self.assertEqual(independent(segment(out))[0],"E_RV_RANGE")
        self.assertIn("1-2",self.cli("verify-rv64",out,self.src,error="E_RV_RANGE"))

    def test_old_user_names(self):
        self.check("1 function unsigned\n1-1 output integer\n1-2 return 2\n"
                   "2 function main\n2-1 output integer\n2-2 const wrap value:unsigned()\n2-3 return wrap",2)

if __name__=="__main__":
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Machine))
    report=dict(passed=result.wasSuccessful(),methods=result.testsRun,executable_sha256=digest(EXE.read_bytes()),
                stress=stress,comparisons=comparisons,checks=sum(x["checks"] for x in comparisons))
    (ROOT/"build"/(EXE.stem+"-fixed.json")).write_text(json.dumps(report,indent=2),encoding="utf8")
    print("matrix",len(comparisons),report["checks"])
    raise SystemExit(not result.wasSuccessful())
