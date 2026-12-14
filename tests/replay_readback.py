"""Compare the old compiler with normal reuse, pressure before lookup and pressure after one hit."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from check_board import prepare, prev, BOARD, LINK, PACKAGE, PROFILE, WAVE, cli
from check_readback import ROOT, BUILD, EXE, PARENT, OUT, digest, driver, read
from test_modules import fn, record

TOOLS={"previous":PARENT,"normal":EXE,"full":BUILD/"full/omnis.exe","partial":BUILD/"partial/omnis.exe"}
COUNTERS=("wordReads","wordReuses","directRows","linkedScanReuses","linkedScanDiscards","linkedScanPeakBytes")
BOTH=["--lock","both.lock","--library","a.ons","--library","b.ons"]


def compare(w, key, source, flags, expected):
    rows={}
    for name,tool in TOOLS.items():
        target=f"{key}-{name}.obc"
        doc=json.loads(cli(w,"build",source,target,*flags,"--stats",exe=tool))
        image=digest(w/target)
        assert cli(w,"run",target,exe=tool)==expected
        assert cli(w,"go",source,*flags,exe=tool)==expected
        rows[name]={k:doc[k] for k in COUNTERS if k in doc}
        if name=="previous":
            original=doc
            ref=image
            continue
        assert image==ref
        hits=doc.pop("linkedScanReuses")
        dropped=doc.pop("linkedScanDiscards")
        peak=doc.pop("linkedScanPeakBytes")
        if name=="normal":
            count=hits
            charge=peak
            assert count>1 and charge>0 and not dropped
        assert (hits,dropped,peak)=={"normal":(count,0,charge),"full":(0,count,charge),
                                     "partial":(1,count-1,charge)}[name]
        # Except for moving a scan from the fresh to the reused count, the
        # compiler's other observations must agree with the original.
        doc["wordReads"]+=hits
        doc["wordReuses"]-=hits
        doc["directRows"]+=hits
        assert doc==original,[(k,v,original.get(k)) for k,v in doc.items() if v!=original.get(k)]
    return dict(sha256=ref,output=expected,stats=rows)


def library(w, label, number, many=0):
    options="module:M visibility:public"
    body=record(1,"M","visibility:public","list<integer>")
    body+=fn(2,"answer",str(number),options)
    body+=fn(3,"items","R(v:[answer(),2])",options,"R")
    body+=fn(4,"이름",r'"한글 \"표시\""',options,"text")
    body+=fn(5,"local","42","module:M")
    for k in range(many):
        body+=fn(k+6,"번호"+str(k),f"answer() + {k}",options)
    (w/(label+".omni")).write_bytes(prev.last.pin(body,"linked-"+label,1,True).encode())
    cli(w,"pack",label+".ons",label+".omni")


def failure(w,src,flags):
    results=set()
    before={p.name:digest(p) for p in w.iterdir()}
    for tool in TOOLS.values():
        run=subprocess.run([tool,"build",src,"refused.obc",*flags],cwd=w,capture_output=True,
            stdin=subprocess.DEVNULL,env=dict(os.environ,PATH=""),timeout=60)
        assert run.returncode==2 and not run.stdout and not (w/"refused.obc").exists(),(src,flags,run.stderr)
        results.add(run.stderr)
        assert before=={p.name:digest(p) for p in w.iterdir()}
    assert len(results)==1,results
    result=results.pop()
    return dict(code=re.search(rb"\bE_[A-Z_]+\b",result)[0].decode(),stderr=sha256(result).hexdigest())


def test(w):
    prepare(w,EXE)
    answer="전광판(파랑점수: 1, 노랑점수: 1, 대기중: 참)"
    board=compare(w,"board",BOARD,LINK,answer)
    assert board["stats"]["normal"]["linkedScanReuses"]==15
    observed={}
    for cmd,args in [("run",[]),("trace-clock",[PROFILE]),("explain-circuit",["한쪽"]),
                     ("sim-clock",[PROFILE,WAVE]),("netlist",["한쪽"])]:
        variants={cli(w,cmd,BOARD,*args,*LINK,exe=e) for e in TOOLS.values()}
        assert len(variants)==1,cmd
        observed[cmd]=sha256(variants.pop().encode()).hexdigest()
    custom={}
    for opt,path in [("--using",BUILD),("--checker",BUILD/"contracts.obc"),("--generator",BUILD/"generator.obc")]:
        target=opt+".obc"
        info=json.loads(cli(w,"build",BOARD,target,*LINK,opt,path,"--stats"))
        assert all(info[k]==0 for k in COUNTERS[3:]) and info["wordReads"]==56
        assert digest(w/target)==board["sha256"]
        custom[opt]=info["wordReads"]
    simple=ROOT/"src/tools/첫계산.omni"
    plain=[cli(w,"build",simple,k+".obc","--stats",exe=t) for k,t in TOOLS.items()]
    assert len(set(plain))==1 and "linkedScan" not in plain[0]
    assert len({digest(w/(k+".obc")) for k in TOOLS})==1
    library(w,"a",13)
    library(w,"b",27)
    cli(w,"lock","both.lock","a.ons","M","A","b.ons","M","B")
    src="main.omni"
    (w/src).write_bytes(fn(1,"주함수","A::answer() * 100 + B::answer()").encode())
    both=compare(w,"both",src,BOTH,"1327")
    assert compare(w,"reverse",src,BOTH[:2]+BOTH[4:]+BOTH[2:4],"1327")==both
    (w/"list.omni").write_bytes(fn(1,"main","B::items().v",result="list<integer>").encode())
    lists=compare(w,"lists","list.omni",BOTH,"[27, 2]")
    (w/"words.omni").write_bytes(fn(1,"main","A::이름()",result="text").encode())
    words=compare(w,"words","words.omni",BOTH,cli(w,"go","words.omni",*BOTH,exe=PARENT))
    assert "한글" in words["output"] and "표시" in words["output"]
    source=(w/"득점규칙.omni").read_text("utf8")
    (w/"changed.omni").write_bytes(source.replace("기존,1","기존,2").encode())
    cli(w,"pack","changed.ons","changed.omni")
    assert read(w/"changed.ons")["packageId"]==read(w/PACKAGE)["packageId"]
    (w/"bad.ons").write_bytes((w/"b.ons").read_bytes()+b"\n")
    errors={
        "revision":failure(w,BOARD,[*LINK[:-1],"changed.ons"]),
        "missing":failure(w,src,BOTH[:4]),
        "duplicate":failure(w,src,[*BOTH[:-1],"a.ons"]),
        "corrupt":failure(w,src,[*BOTH[:-1],"bad.ons"]),
        "unknown":failure(w,src,[*BOTH[:-1],PACKAGE]),
    }
    for case,expr,result in [("nominal","B::items()","A::R"),("private","A::local()","integer"),
                             ("alias","C::answer()","integer"),("type","A::이름()","integer")]:
        (w/"error.omni").write_bytes(fn(1,"main",expr,result=result).encode())
        errors[case]=failure(w,"error.omni",BOTH)
    assert errors["revision"]["code"]=="E_REVISION"
    assert errors["nominal"]["code"]==errors["type"]["code"]=="E_TYPE"
    assert all(errors[k]["code"]=="E_IMPORT" for k in ("duplicate","missing","unknown"))
    library(w,"large",42,120)
    cli(w,"lock","large.lock","large.ons","M","M")
    (w/"wide.omni").write_bytes(fn(1,"main","M::번호119()").encode())
    wide=compare(w,"large","wide.omni",["--lock","large.lock","--library","large.ons"],"161")
    assert wide["stats"]["normal"]["linkedScanReuses"]>120
    return dict(tools={k:digest(v) for k,v in TOOLS.items()},board=board,commands=observed,
                errors=errors,custom=custom,single=digest(w/"normal.obc"),bothOrders=both,
                listResult=lists,textResult=words,large=wide)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result=test(Path(d))
    if "--record" in sys.argv:
        driver.sealed(OUT/"replay.json",result)
    assert read(OUT/"replay.json")==result
    print("PASS",len(result["errors"]),result["board"]["stats"],result["large"]["stats"])
