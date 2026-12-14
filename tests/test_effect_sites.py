"""Check all matching static sites against labelled call paths and the exact linked runtime."""
from pathlib import Path
import json,tempfile,io
from test_build_audit import (ROOT,OUT,STAGE,FILES,EXE,FRESH,STRESS,TOOL,LIB,MAIN,FOUND,RULES,tools,previous,
                              ok,rejected,execute,uid,pin,packed,revision,digest,inspect_image,save,wire,TaskAudit)
from test_effects import function
from test_tasks import WORK,COMBINED,entry
from test_wait_sites import cases
from copy import deepcopy

def query(command,op,where):
    a=[*command,"--sites",op,where]
    native=ok(TOOL,*a);assert native==ok(FRESH,*a)
    data=json.loads(native)
    assert data["analysis"]=="possible" and data["filter"]==dict(operation=op,context=where)
    assert data["view"]=="sites" and data["statements"]==len(data["sites"])
    assert data["occurrences"]==sum(s["occurrences"] for s in data["sites"])
    witness=json.loads(ok(EXE,*command,"--route",op,where))
    assert bool(data["sites"])==bool(witness["effects"])
    if data["sites"]:
        step=witness["effects"][0]["route"][-1]
        assert step["statement"] in [s["statement"] for s in data["sites"]]
    return data

def static_tests(w):
    ticket="task<integer,text>";args=[("t",ticket)]
    base=("1 function first\n1-1 input t type:task<integer,text>\n1-2 output boolean\n"
          "1-3 return second(t)\n2 function second\n2-1 input t type:task<integer,text>\n2-2 output boolean\n"
          "2-3 if false\n2-3-1 then\n2-3-1-1 return first(t)\n2-3-2 else\n2-3-2-1 return task.cancel(t)\n")
    base+=function(3,"worker",[("v","boolean")],"result<boolean,text>",["return ok(v)"])
    base+=function(4,"budget",args,"integer",["const q value:task.issues(t)","return 500"])
    base+=function(5,"launch",args,"result<task<boolean,text>,task.start_error>",
                   ["return task.start(worker(first(t)),budget(t))"])
    base+=function(6,"observer",args,"result<boolean,text>",["return ok(first(t))"])
    base+=function(7,"other",args,"result<integer,task_reason<text>>",["return task.wait(t)"])
    base+=function(8,"parent",args,"result<boolean,task.start_error>",[
        "const a value:propagate(task.start(observer(t)))","const b value:propagate(task.scope(observer(t)))",
        "const c value:propagate(task.cleanup(observer(t)))","return ok(first(t))"])
    base+=function(9,"outer",args,"result<task<boolean,task.start_error>,task.start_error>",["return task.start(parent(t))"])
    p=packed(w,"loops",base)
    res={}
    for root in ("5","8","9"):
        for cmd in (["effects",p,uid(root,"loops")],["effects",p.with_suffix(".omni"),root]):
            for flags in ([],["--summary"]):
                assert ok(TOOL,*cmd,*flags)==ok(EXE,*cmd,*flags)
            for ctx in ("current","child","scope","cleanup"):
                report=query(cmd,"task.cancel",ctx)
                expected=(ctx=="current" if root=="5" else ctx!="current" if root=="9" else True)
                assert report["statements"]==int(expected)
                if expected:assert report["sites"][0]["statement"]["id"]==uid("2-3-2-1","loops")
                if cmd[1]==p:res[root+"/"+ctx]=report
            assert query(cmd,"task.wait","current")["statements"]==0
    assert query(["effects",p,uid("5","loops")],"task.issues","current")["occurrences"]==1
    assert query(["effects",p,uid("5","loops")],"task.issues","child")["occurrences"]==0
    p=packed(w,"twice",cases()["two-pcs"])
    both=query(["effects",p,uid("3","twice")],"task.wait","current")
    assert (both["statements"],both["occurrences"])==(1,2)
    res["both"]=both
    for flags in (["--sites"],["--sites","task.void","current"],["--sites","task.wait","outer"],
                  ["--sites","task.wait","scope","--summary"]):
        rejected("E_VIEW",TOOL,"effects",p,uid("3","twice"),*flags)
    rejected("E_VIEW",TOOL,"effects",p,uid("3-1","twice"),"--sites","task.wait","current")
    return res

def linked(w,old):
    name="작업분기"
    p=packed(w,name,LIB.read_text(encoding="utf8"))
    lock=w/"작업.lock";ok(EXE,"lock",lock,p,"저장소","기록")
    data={}
    for flag,where in (("참","1-4-1-1"),("거짓","1-4-2-1")):
        src=MAIN
        if flag=="거짓":
            src=w/"다른선택.omni"
            src.write_bytes(MAIN.read_bytes().replace("일반:참".encode(),"일반:거짓".encode()))
        command=["effects-linked","2",lock,src,p]
        sites=query(command,"task.wait","current")
        assert sites["lockSha256"]==digest(lock) and sites["units"][1]["revision"]==revision(p)
        assert sites["occurrences"]==sites["statements"]==2
        ids=[u["statement"]["id"] for u in sites["sites"]]
        assert ids==[uid(k,name) for k in ("1-4-1-1","1-4-2-1")]
        assert all(r["packageId"]==sites["units"][1]["packageId"] and r["statement"]["unit"]==1 for r in sites["sites"])
        assert query(command,"task.wait","scope")["sites"]==[]
        assert query(["effects-linked",uid("1",name),lock,src,p],"task.wait","current")["sites"]==sites["sites"]
        image=w/f"{src.stem}.obc";baseline=w/(flag+".obc")
        for t,b in ((old,baseline),(TOOL,image)):ok(t,"build",src,b,"--lock",lock,"--library",p)
        assert digest(image)==digest(baseline)
        summary,events,log=inspect_image(image)
        assert summary["value"]=="성공(성공(7))"
        reads=[r for r in log.tickets[1]["activity"] if r["event"]=="read"]
        assert len(reads)==1 and log.sites[reads[0]["site"]]["unit"]==1
        observed=log.sites[reads[0]["site"]]["id"]
        assert observed==uid(where,name) and observed in ids
        (OUT/"captures"/f"linked-{flag}.jsonl").write_bytes(events)
        data[flag]=dict(static=sites,observed=observed,summary=summary,capture=log.digest)
        if flag=="참":(OUT/image.name).write_bytes(image.read_bytes())
    for f in (p,lock):(OUT/f.name).write_bytes(f.read_bytes())
    badlock=w/"stale.lock";badlock.write_bytes(lock.read_bytes().replace(revision(p).encode(),b"0"*64))
    err=execute(TOOL,"effects-linked","2",badlock,MAIN,p,"--sites","task.wait","current")
    assert err.returncode and not err.stdout and b"E_" in err.stderr
    return data

def files(w):
    d=ROOT/"examples/effects";p=d/"후보.ons";source=d/"안내판.omni";lock=d/"후보.lock"
    src=query(["effects-linked","2",lock,source,p],"file.open_read","scope")
    assert src["statements"]==1
    b=w/"read.obc";ok(TOOL,"build",source,b,"--lock",lock,"--library",p)
    inp=w/"input";inp.write_bytes(b"A")
    summary,raw,log=inspect_image(b,"--read-file",inp)
    assert summary["fileGrants"] and summary["fileClosers"]==2 and summary["unread"]==0
    assert [log.sites[r["site"]]["id"] for r in log.tickets.values() if r["operation"]=="file.close"]==[src["sites"][0]["statement"]["id"]]*2
    assert b"input" not in raw
    (OUT/"captures/files.jsonl").write_bytes(raw)
    return dict(static=src,summary=summary,capture=log.digest,grant=digest(inp))

def mutants(w,old):
    d=w/"broken";d.mkdir()
    for f in FILES:(d/f).write_bytes((STAGE/f).read_bytes())
    exe=d/FILES[0];profile=d/"contracts.obc";src=w/"altered.omni"
    body=(STAGE/"contracts.omni").read_text(encoding="utf8")
    image=w/"exact.obc";ok(TOOL,"build",FOUND,image)
    profile.write_bytes((old.parent/"contracts.obc").read_bytes())
    rejected("E_NAME",exe,"audit-tasks",image)
    compat=w/"compat.obc";ok(TOOL,"build",FOUND,compat,"--checker",profile)
    assert digest(image)==digest(compat)
    results={}
    for key,needle,replacement in (
        ("admit",'638-6-1-1 반환 "park"','638-6-1-1 반환 "first"'),
        ("again",'638-8-1-1 반환 "again"','638-8-1-1 반환 "first"'),
        ("fail",'638-7-1-1-2-1 반환 "first-settle"','638-7-1-1-2-1 반환 "first"'),
        ("scope",'639-7-1-1 반환 "scope"','639-7-1-1 반환 "child"'),
        ("outer",'639-5-1-1 반환 outer','639-5-1-1 반환 "current"'),
        ("missing-rule","638 함수 읽기판정","638 함수 다른판정"),
        ("missing-scope","639 함수 효과맥락","639 함수 다른판정")):
        assert body.count(needle)==1
        src.write_bytes(body.replace(needle,replacement).encode())
        temp=w/(key+".obc");ok(FRESH,"build",src,temp);profile.write_bytes(temp.read_bytes())
        code="E_NAME" if key.startswith("missing") else "E_BIND_PROFILE"
        if key in ("scope","outer","missing-scope"):
            rejected(code,exe,"effects",FOUND,"2","--sites","task.wait","current")
        else:rejected(code,exe,"audit-tasks",image,"--events")
        results[key]=code
    return results

def main():
    OUT.mkdir(exist_ok=True,parents=True);(OUT/"captures").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=previous(w)
        data=dict(toolSha256=tools(),static=static_tests(w),linked=linked(w,old),files=files(w),mutants=mutants(w,old))
        save("sites",data);print("PASS sites, linkage, leases and injected faults")
if __name__=="__main__":main()
