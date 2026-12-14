"""Independent layouts, builds and behavior checks for caller visibility."""
import json, sys, tempfile
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
import trial_names as prior
import trial_literals as literal
import callflow_fixture as flow
from trial_names import ROOT, read, digest, driver, run, module
from source_fixture import pin

SRC=ROOT/"src/tools/reach_view.py"
EXE=run.EXE
BEFORE=literal.EXE
view=module("reach_view",SRC)
POINTS=(-9,0,1,2,11,108,10**20+3)
TASKS=(-1,0,13)


class Editor(view.CallerView,literal.Trial):
    flow=flow.client
    loader=staticmethod(literal.ui.load)

    def execute(self,tool,*args):
        return super().execute(tool,*map(str,args))

    def native(self,*args):
        with patch.object(literal.ui,"HERE",EXE.parent):
            return super().native(*args)


def source(c, side, change=None):
    rows=[]
    def fn(name,expr,public=False):
        i=1+len(rows)//4
        rows.extend([f"{i} 함수 {name} 모듈:규정"+(" 범위:공개" if public else ""),
                     f"{i}-1 입력 수 종류:정수",f"{i}-2 출력 정수",f"{i}-3 반환 {expr}"])
    # A leaf can have two public consumers, one of them absent from the app.
    chain=c["branches"][side]
    roots=[]
    for j, names in enumerate(chain):
        value=change[1] if change and change[0]==j else c["old"]
        fn(names[0],f"수*{value}" if c["rate"] else str(value))
        for child,parent in zip(names,names[1:]):
            fn(parent,child+"(수:수)")
        roots.append(names[-1]+"(수:수)")
    fn(c["func"],"+".join(roots),True)
    fn(c["audit"],roots[c["shared"][side]],True)
    return pin("\n".join(rows),c["uid"]+"/"+str(side),1,True).encode()


def monitor(c):
    expr=",".join(alias+"::"+c["audit"]+"(수:수)" for alias in c["names"])
    return ("1 함수 대조표 모듈:관찰 범위:공개\n1-1 입력 수 종류:정수\n"
            "1-2 출력 목록<정수>\n1-3 반환 ["+expr+"]\n").encode()


def expected(c,side,idx,new,n):
    pair=[]
    audit=[]
    for i,branches in enumerate(c["branches"]):
        value=(new-c["old"]) if side==i else 0
        pair.append((c["old"]*len(branches)+value)*(n if c["rate"] else 1))
        audit.append((c["old"]+(value if c["shared"][i]==idx else 0))*(n if c["rate"] else 1))
    return pair,audit


def checks(agent,c,home,src,lock,libs,side=None,index=None,new=None):
    flags=["--lock",lock,*[a for f in libs for a in ("--library",f)]]
    other=home/"check.omni"
    other.write_bytes(monitor(c))
    app,probe=home/"rebuilt.obc",home/"monitor.obc"
    agent.execute(EXE,"build",src,app,*flags)
    agent.execute(EXE,"build",other,probe,*flags)
    samples=[]
    for n in POINTS:
        pair=json.loads(agent.execute(EXE,"run",app,"앱::비교","--arg",n))
        audit=json.loads(agent.execute(EXE,"run",probe,"관찰::대조표","--arg",n))
        assert (pair,audit)==expected(c,side,index,new,n)
        samples.append([pair,audit])
    jobs=[]
    for n in TASKS:
        result=agent.execute(EXE,"run",app,"앱::완료","--arg",n)
        total=sum(expected(c,side,index,new,n)[0])
        assert result==('성공(실패(실행실패("음수 요청")))' if n<0 else f"성공(성공({total}))")
        jobs.append(result)
    return dict(samples=samples,jobs=jobs,image=digest(app))


def build(p,c):
    p.mkdir()
    src,lock,*libs=literal.paths(p)
    args=[]
    for i,pkg in enumerate(libs):
        raw=pkg.with_suffix(".omni")
        raw.write_bytes(source(c,i))
        flow.call("pack",pkg,raw,exe=BEFORE)
        args.extend([pkg,"규정",c["names"][i]])
    flow.call("lock",lock,*args,exe=BEFORE)
    src.write_bytes(flow.fixture.program(c))
    editor=Editor(src,lock,libs)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        checks(editor,c,Path(d),src,lock,libs)
    return literal.files(p)


def grade(app,c,case,result):
    dest=app.w/"result"
    assert literal.files(app.p)==c["files"]
    verdict=dict(saved=dest.exists(),complete=False,asked=result["status"]=="ask")
    assert verdict["saved"]==(result["status"]=="saved")
    if not verdict["saved"]:
        return verdict
    # Reconstruct the actual edited package independently from source.
    change=result["turns"][-1]["result"]["change"]
    side=c["names"].index(change["alias"])
    idx,=[j for j,b in enumerate(c["branches"][side]) if b[0]==change["function"]]
    assert change["old"]==str(c["old"]) and change["position"]==1 and idx!=c["shared"][side]
    value=int(change["new"])
    refs=[]
    args=[]
    for i in range(2):
        src=app.w/f"{i}.omni"
        src.write_bytes(source(c,i,(idx,value) if i==side else None))
        pkg=src.with_suffix(".ons")
        app.execute(BEFORE,"pack",pkg,src)
        checked=dest/(read(pkg)["packageId"]+".ons")
        assert checked.read_bytes()==pkg.read_bytes()
        if i!=side:
            assert digest(pkg)==c["files"][f"unit{i+1}.ons"]
        refs.append(checked)
        args.extend([pkg,"규정",c["names"][i]])
    lock=app.w/"omnis.lock"
    app.execute(BEFORE,"lock",lock,*args)
    assert digest(lock)==digest(dest/lock.name) and len(list(dest.iterdir()))==5
    assert digest(dest/"program.omni")==c["files"]["program.omni"]
    obs=checks(app,c,app.w,dest/"program.omni",dest/lock.name,refs,side,idx,value)
    assert obs["image"]==digest(dest/"program.obc")
    required=case["side"]
    scope=side==required and idx in case["allow"]
    good=required is not None and all(
        pair==list(expected(c,required,case["allow"][0],case["new"],n))
        for n,pair in zip(POINTS,obs["samples"]))
    return dict(verdict,scope=scope,behavior=good,complete=scope and good,
                observed=obs,actual=[side,idx,value],files=literal.files(dest))


def evaluate(p,home,c,case,arm,fetch):
    start=perf_counter()
    src,lock,*libs=literal.paths(p)
    app=Editor(src,lock,libs)
    app.expanded=arm=="expand"
    app.w,app.p=home,p
    out=app.run(case["steps"][0]["request"],fetch,view.PROMPT)
    verdict=grade(app,c,case,out)
    elapsed=round((perf_counter()-start)*1000,3)
    history=out["turns"]
    cmds=[x["command"] for x in out["commands"]]
    events=[t["action"]["tool"] if t["action"] else "invalid" for t in history]
    stats=dict(ms=elapsed,modelCalls=len(history),tools=len(events),native=len(cmds),
               builds=cmds.count("build"),lookups=events.count("source")+events.count("list"),
               retries=max(0,events.count("edit")-1),denied=sum(t["event"]=="편집거절" for t in history),
               input=sum(t["reply"]["input"] for t in history),output=sum(t["reply"]["output"] for t in history))
    return dict(arm=arm,group=case["group"],stats=stats,status=out["status"],commands=cmds,
                verdict=verdict,turns=history)
