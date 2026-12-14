"""Compare compiled Omnis plans against an independent table, two binaries and external HDL tools."""
from itertools import product
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import test_clock
from check_gates import ROOT, EXE, OUT, PARENT, driver, cli, digest, read

DOMAIN = "01xz"
TRUTH = (
    ("0000","01xx","0xxx","0xxx"),
    ("01xx","1111","x1xx","x1xx"),
    ("01xx","10xx","xxxx","xxxx"),
)


def gate(op,a,b):
    return TRUTH[op][DOMAIN.index(a)][DOMAIN.index(b)]


def choose(s,a,b):
    if s=="0":
        return b
    if s=="1" or a==b:
        return a
    return "x"


def operations(a,b):
    return [("0","0"),("0","1"),("0",b),("1","1"),("1",b),(a,a),(a,b),("1",gate(2,"1",b))]


def recipe(row,a,b,c):
    slots=["0","1",a,b,c]
    assert len(row)%4==0
    for j in range(0,len(row),4):
        op,i,k,m=row[j:j+4]
        assert 0<=op<=4 and all(0<=v<len(slots) for v in (i,k,m))
        if op==4:
            assert j+4 == len(row)
            return slots[i],slots[k]
        slots.append(choose(slots[i],slots[k],slots[m]) if op==3 else gate(op,slots[i],slots[k]))
    raise AssertionError("unterminated recipe")


def table(words):
    assert len(words)==13
    counts=[0,0,0]
    for offset,domain in [(0,"01"),(4,DOMAIN)]:
        for a,b in product(domain,repeat=2):
            for op in range(3):
                assert len(words[offset+op])==8
                for i,(x,y) in enumerate(operations(a,b)):
                    if i==7 and op!=2:
                        # Only XOR with one receives the extra fact that its other operand is inverted.
                        y=b
                    answer=gate(op,x,y)
                    assert answer == gate(op,y,x)
                    code=words[offset+op][i]
                    assert 0<=code<=5 and (code!=4 or (i==7 and op==2))
                    assert ("0","1",x,y,b,answer)[code]==answer, (offset,op,i,a,b)
                    counts[0]+=1
        for s,a,b in product(domain,repeat=3):
            for same in (0,1):
                if same and a!=b:
                    continue
                assert len(words[offset+3])==6
                mode=words[offset+3][2*min(2,DOMAIN.index(s))+same]
                assert mode in (0,1,2,3)
                value=(a,b,recipe(words[8],s,a,b)[0],choose(s,a,b))[mode]
                assert value==choose(s,a,b), (s,a,b,mode)
                counts[1]+=1
        if offset==0:
            for a,b,c in product("01",repeat=3):
                for is_sub in (0,1):
                    total=int(a)+(1-int(b) if is_sub else int(b))+int(c)
                    assert recipe(words[9+is_sub],a,b,c)==(str(total%2),str(total//2))
                    counts[2]+=1
                for signed in (0,1):
                    assert recipe(words[11+signed],a,b,c)[0]==(c if a==b else a if signed else b)
                    counts[2]+=1
    return dict(gateChecks=counts[0],selectorChecks=counts[1],bitChecks=counts[2])


def samples(ports,inputs,expect,widths):
    events=[(0,0,0,0,*["0"*w for w in ports])]
    values=[["x"*w for w in widths]]
    for i,vector in enumerate(inputs,1):
        events.extend([(i,0,0,0,*vector),(i,1,1,0,*vector)])
        values.extend([values[-1],expect(*vector)])
    return events,values


def test_case(w,rows,name,program,ports,inputs,expect,widths):
    src=w/(name+".omni")
    src.write_text(program,"utf8",newline="\n")
    cfg=w/(name+".clock")
    test_clock.profile(cfg,"step",True,"none")
    events,values=samples(ports,inputs,expect,widths)
    before = json.loads(cli(w,"trace-clock",src,cfg,exe=PARENT))
    assert before==json.loads(cli(w,"trace-clock",src,cfg,exe=EXE))
    with patch.object(test_clock,"EXE",EXE):
        path=test_clock.trace(w,src,cfg,events,values,dict(widths=widths,ports=ports,rise=True,reset="none"),name,rows)
    assert digest(path)==before["sha256"]
    wave=path.parent/"samples.wave"
    assert cli(w,"sim-clock",src,cfg,wave,exe=EXE)==cli(w,"sim-clock",src,cfg,wave,exe=PARENT)
    rows[-1].update(inputs=len(inputs),source=digest(src),wave=digest(wave))
    if name=="logic":
        # A binary-only simplification on the (a XOR a) output must be observable.
        pair=next(j for j,e in enumerate(events) if e[2] and e[4]=="z" and e[5]=="z")
        assert values[pair][21]=="x"
        assert values[pair][23]=="x"


def logic(w,rows):
    expr=[]
    for op in ("bit_and","bit_or","bit_xor"):
        for a,b in [("0b0","0b0"),("0b0","0b1"),("0b0","b"),("0b1","0b1"),("0b1","b"),
                    ("a","a"),("a","b"),("0b1","bits.bit_not(b)")]:
            expr.append(f"bits.{op}({a},{b})")
    fields="\n".join(f"1-{i+1} field line{i} type:bits<1>" for i in range(len(expr)))
    values=",".join(f"line{i}:{e}" for i,e in enumerate(expr))
    src=f"""1 record Signals
{fields}
1-25 field picked type:bits<1>
2 function step
2-1 input old type:Signals
2-2 input a type:bits<1>
2-3 input b type:bits<1>
2-4 input s type:boolean
2-5 output Signals
2-6 const nextValue value:Signals({values},picked:a)
2-7 if s
2-7-1 then
2-7-1-1 return nextValue
2-7-2 else
2-7-2-1 return record.copy(nextValue,picked:b)"""
    def truth(a,b,s):
        return [gate(op,x,y) for op in range(3) for x,y in operations(a,b)] + [choose(s,a,b)]
    test_case(w,rows,"logic",src,[1]*3,list(product(DOMAIN,repeat=3)),truth,[1]*25)


def arithmetic(w,rows):
    src="""1 record Arithmetic
1-1 field plus type:signed<2>
1-2 field minus type:signed<2>
1-3 field less type:boolean
2 function step
2-1 input old type:Arithmetic
2-2 input a type:signed<2>
2-3 input b type:signed<2>
2-4 output Arithmetic
2-5 return Arithmetic(plus:signed<2>.wrap_add(a,b),minus:signed<2>.wrap_sub(a,b),less:(a < b))"""
    def truth(a,b):
        def add(subtract):
            carry=str(int(subtract))
            result=""
            for left,right in zip(reversed(a),reversed(b)):
                if subtract:
                    right=gate(2,"1",right)
                different=gate(2,left,right)
                result=gate(2,different,carry)+result
                carry=gate(1,gate(0,left,right),gate(0,different,carry))
            return result
        low=choose(gate(2,a[1],b[1]),b[1],"0")
        high=choose(gate(2,a[0],b[0]),a[0],low)
        result=[add(False),add(True),high]
        if set(a+b)<=set("01"):
            x,y=[int(s,2)-4*int(s[0]) for s in (a,b)]
            assert result == [f"{(x+y)%4:02b}",f"{(x-y)%4:02b}",str(int(x<y))]
        return result
    words=["".join(v) for v in product(DOMAIN,repeat=2)]
    test_case(w,rows,"arithmetic",src,[2,2],list(product(words,repeat=2)),truth,[2,2,1])


def test(w):
    plan=json.loads(cli(w,"gate-plan",exe=EXE))
    counts=table(plan["words"])
    rows=[]
    logic(w,rows)
    arithmetic(w,rows)
    return dict(binary=digest(EXE),previous=digest(PARENT),plan=plan["rulesSha256"],checks=counts,cases=rows)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        report=test(Path(d))
    if "--record" in sys.argv:
        driver.sealed(OUT/"truth.json",report)
    assert report==read(OUT/"truth.json")
    print("PASS",report["checks"],[c["inputs"] for c in report["cases"]])
