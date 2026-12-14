"""Independent signed integer controls, integer/rational transitions and size boundaries."""
import test_build_opt as t
from test_build_opt import (ROOT,TOOL,FRESH,STRESS,ok,read,save,json,Path,tempfile,tools,digest,independent,
                            failed,match,program,SMALL,OPT,patch)
import test_small_edges as old
from random import Random
from fractions import Fraction
import operator

def loop(n):
    return f"""1 function main
1-1 output integer
1-2 var x type:integer value:0
1-3 loop mode:times count:{n}
1-3-1 set target:x value:(x+1)
1-4 return x
"""

def signed(w):
    rng=Random(230052)
    result={}
    def run(tag,body,want):
        src=w/"check.omni";src.write_bytes(body.encode())
        want=("참" if want else "거짓") if type(want) is bool else str(want)
        row={}
        for mode in (SMALL,OPT):
            raw=w/f"{tag}{mode}.bin"
            ok(TOOL,"build",src,raw,"--rv64",mode)
            value,pc,tick=independent(raw.read_bytes())
            assert value==want,(body,value,want)
            stats=json.loads(ok(TOOL,"verify-rv64",raw,src,mode,"--stats"))
            assert stats.pop("value")==want
            row[mode]=dict(sha256=digest(raw),bytes=raw.stat().st_size,ticks=tick,**stats)
        assert row[SMALL]["ticks"]==row[OPT]["ticks"]
        result[tag]=dict(source=digest(src),value=want,images=row)
    values=(0,1,-1,10**9,-(10**18+1),10**39+7,-10**96+3)
    for i,a in enumerate(values):
        for j,b in enumerate(values):
            x,y=f"({a})",f"({b})"
            expr=f"(({x}+{y})*({x}-{y}))"
            want=(a+b)*(a-b)
            if b:
                expr+=f"%{y}"
                want=(abs(want)%abs(b))*(-1 if want<0 else 1)
            run(f"sign{i}-{j}",program(expr,"integer"),want)
    ops=[("=",operator.eq),("!=",operator.ne),(">",operator.gt),("<",operator.lt),(">=",operator.ge),("<=",operator.le)]
    for i,(op,calc) in enumerate(ops):
        for j,(a,b) in enumerate([(0,0),(0,1),(-1,0),(-1,1),(1,-1),(-2,-3),(-3,-2),(1,1),(10**28,10**28-1)]):
            run(f"cmp{i}-{j}",program(f"({a}){op}({b})","boolean"),calc(a,b))
    for j in range(16):
        a,b,c=[rng.randint(-10**50,10**50) for k in range(3)]
        run(f"mixed{j}",program(f"(({a})+({b}))/({c})+(({a})-({c}))^2","rational"),
            Fraction(a+b,c)+(a-c)**2)
    for e in (-3,-2,-1,0,1,2,3):
        run(f"dynamic{e}",f"""1 function power
1-1 input e type:integer
1-2 output rational
1-3 return (-7)^e
2 function main
2-1 output rational
2-2 return power({e})
""",Fraction(-7)**e)
    run("loop",loop(10000),10000)
    return result

def collect(w):
    # Reuse the previous boundary oracle, substituting just the tested flag.
    with patch.object(old,"SMALL",OPT):
        limits=old.limits(w)
        errors=old.errors(w)
    assert limits==read("small-edges")["limits"]
    for exe in (TOOL,FRESH):
        for args in [(SMALL,OPT),(OPT,SMALL)]:
            failed("E_ARGUMENT",exe,"map-rv64",w/"p.omni",*args)
            errors+=1
    rows=signed(w)
    assert len(rows)==127
    return dict(toolSha256=tools(),limits=limits,rejections=errors,cases=rows)
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        data=collect(Path(d));save("opt-edges",data)
        print("PASS",len(data["cases"]),data["cases"]["loop"])
