"""Exercise the public explanation on the real tools and preserve a complete offline example."""
import json
from itertools import product
from pathlib import Path
import sys
import tempfile

from check_gates import ROOT, OUT, BUILD, EXE, RULES, SECOND, PARENT, cli, driver, digest, read
from check_logic import BOARD, LINK, PROFILE, prepare
from test_circuits import fn
from truth_gates import table, gate

DEMO=ROOT/"examples/gates"
SOURCE="같은계산.omni"
CLOCK="같은계산.clock"
WAVE="같은계산.wave"


def explain(w,kind,source,entry,link=()):
    args=[source,entry,*link]
    text=cli(w,"explain-"+kind,*args,exe=EXE)
    assert text==cli(w,"explain-"+kind,*args,exe=EXE)
    report=json.loads(text)
    assert report["format"]=="omnis-gates/1"
    assert report["rulesSha256"]==digest(BUILD/"rules.obc")
    assert report["states"]==(4 if kind=="clock" else 2)
    old=cli(w,"trace-"+kind,*args,exe=PARENT)
    assert old==cli(w,"trace-"+kind,*args,exe=EXE)
    trace=json.loads(old)
    assert report["sha256"]==trace["sha256"]
    assert report["live"]==sum(row["form"] in ("and","or","xor","mux") for row in trace["lines"])
    count=0
    for item in report["groups"]:
        assert item["count"]>0
        ex=item["first"]
        assert len(ex["inputs"])==(3 if item["op"]=="mux" else 2)
        if ex["origin"]:
            at=ex["origin"]
            src=(w/source if at["unit"]==0 else w/"득점규칙.omni")
            line=src.read_text("utf8").splitlines()[at["line"]-1]
            assert line.split()[0]==at["path"]
            if at["unit"]==1:
                assert at["id"] in line
        if item["action"]=="create":
            count+=item["count"]
    assert count>=report["live"]
    return report


def collision(w):
    # Two distinct ANDs deliberately collide in the old 14-bit bucket.
    # Reverse the first pair and require reuse behind the newer entry.
    program="""1 function calc
1-1 input a type:bits<1>
1-2 input pad1 type:bits<58>
1-3 input c type:bits<1>
1-4 input pad2 type:bits<4>
1-5 input b type:bits<1>
1-6 input pad3 type:bits<24>
1-7 input d type:bits<1>
1-8 output bits<3>
1-9 const ab value:bits.bit_and(a,b)
1-10 const cd value:bits.bit_and(c,d)
1-11 const ba value:bits.bit_and(b,a)
1-12 return bits.concat(ab,bits.concat(cd,ba))"""
    (w/"collision.omni").write_text(program,"utf8")
    exp=explain(w,"circuit","collision.omni","calc")
    graph=json.loads(cli(w,"netlist","collision.omni","calc",exe=EXE))
    assert [(g["a"],g["b"]) for g in graph["logic"]]==[(2,66),(61,91)]
    assert len({(g["a"]*251+g["b"]*65599+38)%16384 for g in graph["logic"]})==1
    assert graph["out"][0]==graph["out"][2]!=graph["out"][1]
    shared,=[g for g in exp["groups"] if g["action"]=="reuse"]
    assert shared["count"]==1 and shared["first"]["origin"]["path"]=="1-11"
    for a,b,c,d in product(range(2),repeat=4):
        args=[str(a),"0"*58,str(c),"0"*4,str(b),"0"*24,str(d)]
        assert cli(w,"sim-circuit","collision.omni","calc",*["0b"+s for s in args],exe=EXE)==f"0b{a&b}{c&d}{a&b}"
    return exp


def test(w):
    prepare(w,EXE)
    plan=json.loads(cli(w,"gate-plan",exe=EXE))
    assert plan["format"]=="omnis-gate-plan/1"
    assert plan["rulesSha256"]==digest(BUILD/"rules.obc")==digest(SECOND/"rules.obc")
    assert (BUILD/"gate_words.h").read_bytes()==(SECOND/"gate_words.h").read_bytes()
    cli(w,"build",RULES,"self.obc",exe=EXE)
    assert digest(w/"self.obc")==plan["rulesSha256"]
    for tool in (EXE,PARENT):
        assert plan["words"]==json.loads(cli(w,"run","self.obc","주함수",exe=tool))
    assert plan["words"]==json.loads(cli(w,"go",RULES,exe=EXE))
    cli(w,"gate-plan","extra",exe=EXE,fail="E_ARGUMENT")
    boards={}
    for mode,entry in (("clock",PROFILE),("circuit","한쪽")):
        boards[mode]=explain(w,mode,BOARD,entry,LINK)
        cli(w,"explain-"+mode,BOARD,exe=EXE,fail="E_ARGUMENT")
        cli(w,"explain-"+mode,BOARD,entry,"--lock",exe=EXE,fail="E_ARGUMENT")
    (w/"inverse.omni").write_text(fn(["bits<8>"],"bits<8>","bits.bit_not(bits.bit_not(a))"),"utf8")
    inverse=explain(w,"circuit","inverse.omni","calc")
    assert inverse["live"]==0
    assert sum(g["count"] for g in inverse["groups"] if g["action"]=="cancelInversion")==8
    reports={}
    for kind,entry in (("circuit","겹친값"),("clock",DEMO/CLOCK)):
        result=explain(w,kind,DEMO/SOURCE,entry)
        assert result["live"]==(0 if kind=="circuit" else 2)
        groups={(g["op"],g["action"]):g for g in result["groups"]}
        made=groups["and","create"]["first"]
        used=groups["and","reuse"]["first"]
        assert made["pin"]==used["pin"] and used["used"]==(kind=="clock")
        assert (made["origin"]["path"],used["origin"]["path"])==("1-4","1-5")
        assert groups["xor","constant" if kind=="circuit" else "create"]["first"]["inputs"]==[made["pin"]]*2
        reports[kind]=result
    vectors=list(product("01XZ",repeat=2))
    events=["0 0 0 0b0 0b0"]
    for i,(a,b) in enumerate(vectors,1):
        events.extend([f"{i} 0 0 0b{a} 0b{b}",f"{i} 1 1 0b{a} 0b{b}"])
    (w/"all.wave").write_text("\n".join(events),"ascii")
    args=["sim-clock",DEMO/SOURCE,DEMO/CLOCK,"all.wave"]
    raw=cli(w,*args,exe=EXE)
    assert raw==cli(w,*args,exe=PARENT)
    results=[v["after"][0][2:] for v in map(json.loads,raw.splitlines()) if v["edge"]]
    truth={}
    for (a,b),value in zip(vectors,results,strict=True):
        ab=gate(0,a.lower(),b.lower())
        assert value==gate(2,ab,ab).upper()
        two=None
        if a+b in ("00","01","10","11"):
            two=cli(w,"sim-circuit",DEMO/SOURCE,"겹친값","0b"+a,"0b"+b,exe=EXE)[2:]
            assert two==value=="0"
        truth[a+b]=dict(two=two,shared=ab.upper(),four=value)
    return dict(plan=plan,checks=table(plan["words"]),reports=reports,truth=truth,
                collision=collision(w),inverse=inverse,boards=boards,binary=digest(EXE))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result=test(Path(d))
    if "--record" in sys.argv:
        driver.sealed(OUT/"explain.json",result)
    assert read(OUT/"explain.json")==result
    print("PASS",result["checks"],len(result["truth"]))
