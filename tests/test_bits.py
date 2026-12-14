"""Exact bit strings, gate composition and all five execution paths."""
import itertools
import json
import unittest
from random import Random
import test_fixed as fixed
from test_rv64 import ROOT,EXE,digest,program

stress=fixed.stress
rows=[]
adder=[]
def bits(x,w): return "0b"+format(x%2**w,f"0{w}b")

def matrix(w):
    limit=(1<<w)-1
    rng=Random(729+w)
    partners=[(0,limit),(limit,1),(1<<(w-1),1),(rng.getrandbits(w),rng.getrandbits(w))]
    checks=[]
    for x,y in partners:
        a,b=bits(x,w),bits(y,w)
        for op,value in [("bit_and",x&y),("bit_or",x|y),("bit_xor",x^y)]:
            checks.append((f"bits.{op}({a},{b}) = {bits(value,w)}",))
        checks.append((f"bits.bit_not({a}) = {bits(~x,w)}",))
        for signed in (False,True):
            number=x-(1<<w) if signed and x>>(w-1) else x
            typ=fixed.ty(w,signed)
            checks.append((f"{typ}.reinterpret({a}) = ({number})",))
            checks.append((f"bits<{w}>.reinterpret({typ}.of({number})) = {a}",))
        for k in (0,w-1,w,-1,rng.randrange(w)):
            for op in ("shift_left","shift_right"):
                result=None if not 0<=k<w else bits((x<<k) if op=="shift_left" else (x>>k),w)
                checks.append((f"bits.{op}({a},{k})",result))
        cut=(w+1)//2
        for k in (0,w-cut,w-cut+1,-1):
            checks.append((f"bits<{cut}>.slice({a},{k})",bits(x>>k,cut) if 0<=k<=w-cut else None))
        if w>1:
            checks.append((f"bits.concat({bits(x>>cut,w-cut)},{bits(x,cut)}) = {a}",))
        else:
            checks.append((f"bits.concat({a},{b}) = {bits((x<<1)|y,2)}",))
    funcs=[]
    for j,c in enumerate(checks,1):
        funcs.append(f"{j} function test{j}\n{j}-1 output boolean")
        if len(c)==1:
            funcs.append(f"{j}-2 return ({c[0]})")
        else:
            expr,want=c
            funcs.append(f"""{j}-2 대조 값:{expr}
{j}-2-1 경우 패턴:성공(v)
{j}-2-1-1 return {"(v="+want+")" if want else "false"}
{j}-2-2 경우 패턴:실패(e)
{j}-2-2-1 return {"false" if want else "true"}""")
    n=len(checks)+1
    funcs.append(f"{n} function main\n{n}-1 output integer")
    for j in range(1,n):
        k=f"{n}-{j+1}"
        funcs.append(f"{k} if (not test{j}())\n{k}-1 then\n{k}-1-1 return {j}\n{k}-2 else")
    funcs.append(f"{n}-{n+1} return 0")
    return "\n".join(funcs),len(checks)

class BitStrings(unittest.TestCase):
    setUp=fixed.Machine.setUp
    check=fixed.Machine.check
    cli=fixed.Machine.cli

    def test_widths(self):
        for w in ([1,7,8,63,64] if stress else range(1,65)):
            source,n=matrix(w)
            try: stats=self.check(source,0)
            except AssertionError as e: raise AssertionError(f"{w} bits: {e}") from e
            rows.append(dict(width=w,checks=n,**stats))

    def test_full_adder(self):
        source=(ROOT/"examples/circuits/한자리덧셈.omni").read_text(encoding="utf8")
        for a,b,c in itertools.product((0,1),repeat=3):
            src=source.replace("가:0b1,나:0b1,이전올림:0b0",f"가:0b{a},나:0b{b},이전올림:0b{c}")
            adder.append(dict(inputs=[a,b,c],**self.check(src,bits(a+b+c,2))))

    def test_long_count_rejection(self):
        for count in ("64","65","128","-1","unsigned<64>.of(18446744073709551615)","signed<1>.of(-1)","2^400"):
            expr=f"bits.shift_left({bits(1,64)},{count})"
            self.check(program(expr,"result<bits<64>,text>"),'실패("E_RANGE")',count!="2^400")

    def test_checked_result_propagation(self):
        source="""1 function addOneBit
1-1 input x type:result<bits<4>,text>
1-2 output result<bits<5>,text>
1-3 return ok(bits.concat(propagate(x),0b1))
2 function main
2-1 output result<bits<5>,text>
2-2 return addOneBit(bits.shift_left(0b1111,COUNT))"""
        self.check(source.replace("COUNT","1"),"성공(0b11101)")
        self.check(source.replace("COUNT","4"),'실패("E_RANGE")')

    def test_invalid_inputs_and_failures(self):
        for inp in ("0b","0b12","0b_1","0b1_","0b1__0"):
            self.src.write_text(program(inp,"bits<1>"),encoding="utf8")
            self.cli("check",self.src,error="E_BITS")
        for expr,err in [(bits(1,65),"E_WIDTH"),("bits.concat("+bits(0,64)+",0b0)","E_WIDTH"),
                         ("bits.slice(0b01,1)","E_WIDTH"),("0b1+0b1","E_TYPE"),
                         ("0b01 = 0b1","E_TYPE"),("bits.bit_xor(0b01,0b1)","E_TYPE"),
                         ("bits.bit_not(true)","E_TYPE"),("bits<1>.reinterpret(1)","E_TYPE"),
                         ("bits<7>.reinterpret(signed<8>.of(1))","E_TYPE"),
                         ("unsigned<2>.reinterpret(0b1)","E_TYPE"),("bits<3>.slice(0b10,1)","E_TYPE"),
                         ("bits.shift_left(0b10,0b1)","E_TYPE"),("bits<2>.bit_or(0b0,0b1)","E_TYPE"),
                         ("0b00<0b01","E_TYPE"),("0b0 and 0b1","E_TYPE"),("1","E_TYPE")]:
            self.src.write_text(program(expr,"bits<1>"),encoding="utf8")
            self.cli("check",self.src,error=err)
        self.src.write_text("1 function main\n1-1 output integer\n1-2 const lost value:bits.shift_left(0b1,1)\n1-3 return 1",encoding="utf8")
        self.cli("check",self.src,error="E_UNHANDLED")

    def test_wire_padding_and_profile(self):
        self.check(program("0b1_1010_0101","bits<9>"),"0b110100101")
        saved=self.tmp/"계산.obc"
        data=saved.read_bytes()[:-64]
        self.assertEqual(data[8:11],bytes([7,1,2]))
        self.assertEqual(data.count(b"\xa5\x01"),1)
        for pos,value in [(8,8),(9,0),(10,1),(10,3),(10,128),(data.index(b"\xa5\x01")+1,3)]:
            body=data[:pos]+bytes([value])+data[pos+1:]
            saved.write_bytes(body+digest(body).encode())
            self.cli("check",saved,error="E_OBC")
        # Reframe as an older header, including the removal of both fields.
        body=data[:8]+bytes([4])+data[11:]
        saved.write_bytes(body+digest(body).encode())
        self.cli("check",saved,error="E_OBC")

    def test_six_views(self):
        for name,want in [("불빛","성공(0b0110)"),("한자리덧셈","0b10")]:
            pkg=self.tmp/(name+".ons")
            self.cli("pack",pkg,ROOT/("examples/circuits/"+name+".omni"))
            hashes=[]
            for lang,style in itertools.product(("ko","en","both"),("--compact","--explicit")):
                view=self.cli("show",pkg,"--lang",lang,style)
                edit=self.tmp/(name+lang+style+".omni")
                back=edit.with_suffix(".ons")
                self.cli("unpack",pkg,edit,"--lang",lang,style)
                self.cli("pack",back,edit)
                self.assertEqual(back.read_bytes(),pkg.read_bytes())
                stats=self.check(view,want)
                hashes.append((stats["obc"],stats["code"]))
            self.assertEqual(len(set(hashes)),1)

    def test_nested_values_and_gc(self):
        source="""1 record Pixel
1-1 field rgb type:bits<6>
2 function main
2-1 output option<Pixel>
2-2 const xs value:[Pixel(rgb:bits.concat(0b101,0b001))]
2-3 return xs[1]"""
        self.check(source,"있음(Pixel(rgb: 0b101001))",False)
        self.check(program("[0b01,0b11]","list<bits<2>>"),"[0b01, 0b11]",False)

    def test_aliases_and_revisions(self):
        self.check("1 function bits\n1-1 output integer\n1-2 return 2\n"
                   "2 function main\n2-1 output integer\n2-2 const slice value:bits()\n2-3 return slice",2)
        files=[]
        for typ,expr in (("unsigned<1>","0"),("bits<1>","0b0"),("bits<2>","0b00"),("bits<2>","0b00")):
            path=self.tmp/f"v{len(files)}.omni"
            path.write_text(program(expr,typ),encoding="utf8")
            files.append(path)
        data=[json.loads(x) for x in self.cli("run-revisions","main",*files).splitlines()]
        self.assertEqual([r["value"] for r in data],["0","0b0","0b00","0b00"])
        self.assertEqual([r["reused"] for r in data],[0,0,0,1])

    def test_link(self):
        src="1 function pair module:A visibility:public\n1-1 output bits<2>\n1-2 return 0b01"
        self.check(src,"0b01",entry="A::pair")
        self.assertEqual((self.tmp/"계산.obc").read_bytes()[8:11],bytes([7,2,2]))
        pkg,lock,image=(self.tmp/n for n in ("a.ons","m.lock","linked.obc"))
        self.cli("pack",pkg,self.src)
        self.cli("lock",lock,pkg,"A","B")
        self.src.write_text(program("unsigned<2>.reinterpret(B::pair())","unsigned<2>"),encoding="utf8")
        self.cli("link",image,lock,self.src,pkg)
        self.cli("verify-link",image,lock,self.src,pkg)
        self.assertEqual(image.read_bytes()[8:11],bytes([7,3,3]))
        self.assertEqual(self.cli("run",image),"1")

if __name__=="__main__":
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(BitStrings))
    report=dict(passed=result.wasSuccessful(),methods=result.testsRun,executable_sha256=digest(EXE.read_bytes()),
                stress=stress,comparisons=rows,checks=sum(x["checks"] for x in rows),adder=adder)
    (ROOT/"build"/(EXE.stem+"-bits.json")).write_text(json.dumps(report,indent=2),encoding="utf8")
    print("widths",len(rows),"checks",report["checks"],"adder",len(adder))
    raise SystemExit(not result.wasSuccessful())
