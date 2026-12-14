"""Trace reconstruction and compatibility, including explicit scope error accounting."""
from pathlib import Path
from zipfile import ZipFile
import json,tempfile,io
from copy import deepcopy
from itertools import product
from test_build_stages import (ROOT,OUT as LAST,TOOL,EXE,STAGE,FILES,uid,pin,packed,ok,execute,rejected,digest,wire,revision,tools)
from test_wait_sites import cases as old_cases,scaled
from test_tasks import entry,COMBINED,BAD,WORK
from test_task_scopes import func,handle_wait
from task_audit import TaskAudit
OUT=ROOT/"output/build-audit-0.23"
FRESH=ROOT/"build/omnis-audit-seed.exe"
STRESS=ROOT/"build/omnis-audit-stress.exe"
PRIOR=LAST/"OMNIS_배송비와입력검사_Windows-x64.zip"
RULES=ROOT/"src/bootstrap/bind/작업검사.omni"
MISS=ROOT/"tests/작업누락.omni"
FOUND=ROOT/"tests/작업확인.omni"
LIB=ROOT/"tests/작업분기.omni"
MAIN=ROOT/"tests/작업연결.omni"
def previous(w):
    stage=w/"prior";stage.mkdir()
    with ZipFile(PRIOR) as z:
        for n in FILES:(stage/n).write_bytes(z.read(n))
    return stage/FILES[0]
def save(key,value):
    (OUT/(key+".json")).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf8")
def matrix(w,old):
    src=w/"rules.omni"
    body=RULES.read_text(encoding="utf8")+"""
40 함수 대조표 모듈:작업검사 범위:공개
40-1 출력 목록<글자>
40-2 변수 답 종류:목록<글자> 값:[]
"""
    rows=[]
    for key in product((False,True),repeat=4):
        a,b,c,d=key
        choice="again" if b else "first"
        if c and d:choice+="-settle"
        if not a:choice="park"
        parts=[k+":"+("참" if v else "거짓") for k,v in zip(["ready","seen","owes","member"],key)]
        rows.append(("읽기판정("+",".join(parts)+")",choice))
    for ctx,op in product(("current","child","scope","cleanup","bad"),("call","task.start","task.scope","task.cleanup","what")):
        target={"call":ctx,"task.start":"child","task.scope":"scope","task.cleanup":"cleanup"}.get(op,"invalid")
        rows.append((f'효과맥락(outer:"{ctx}",action:"{op}")',"invalid" if ctx=="bad" else target))
    for i,(expr,_) in enumerate(rows,3):body+=f"40-{i} 바꾸기 대상:답 값:목록.추가(답,{expr})\n"
    src.write_bytes((body+f"40-{len(rows)+3} 반환 답\n").encode())
    hashes=[]
    for i,t in enumerate((old,EXE,FRESH,TOOL)):
        image=w/f"rules{i}.obc";ok(t,"build",src,image);hashes.append(digest(image))
        assert json.loads(ok(t,"run",image,"작업검사::대조표"))==[r[1] for r in rows]
    assert len(set(hashes))==1
    return dict(rows=rows,image=hashes[0],source=digest(src))

def programs():
    tests=old_cases()
    for k,f in (("missing",MISS),("found",FOUND),("screen",ROOT/"examples/tasks/화면닫기.omni"),("clean",ROOT/"examples/tasks/정리순서.omni")):
        tests[k]=f.read_text(encoding="utf8")
    result="result<integer,task.start_error>"
    for guard in (-1,0,4294967295,4294967296):
        tests["fuel"+str(guard)]=WORK+entry(COMBINED,[f"const h value:propagate(task.start(work(n:2),{guard}))","return ok(task.wait(h))"])
    tests["doubleCancel"]=WORK+entry(COMBINED,["const h value:propagate(task.start(work(n:300)))",
          "const a value:task.cancel(h)","const b value:task.cancel(h)","return ok(task.wait(h))"])
    tests["lateCancel"]=WORK+entry("result<boolean,task.start_error>",["const h value:propagate(task.start(work(n:1)))",
          "대조 값:task.wait(h)\n3-3-1 경우 패턴:실패(e)\n3-3-1-1 return ok(true)\n3-3-2 경우 패턴:성공(v)\n3-3-2-1 return ok(task.cancel(h))"])
    tests["full"]=WORK+entry(result,[f"const h{i} value:propagate(task.start(work(n:1000000)))" for i in range(65)]+["return ok(1)"])
    tests["noScope"]=WORK+entry("result<boolean,task.start_error>",["return task.cleanup(work(n:1))"])
    tests["handled"]=BAD+func(1,"branch",result,["const x value:propagate(task.start(bad()))",handle_wait("x","ok(8)","ok(7)")])+entry(
        "result<result<integer,task_reason<task.start_error>>,task.start_error>",["const g value:propagate(task.scope(branch()))","return ok(task.wait(g))"])
    tests["readTwice"]=BAD+entry(result,["const h value:propagate(task.start(bad()))",
        "대조 값:task.wait(h)\n3-3-1 경우 패턴:성공(i)\n3-3-1-1 return ok(i)\n3-3-2 경우 패턴:실패(e)",
        "대조 값:task.wait(h)\n3-4-1 경우 패턴:성공(j)\n3-4-1-1 return ok(j)\n3-4-2 경우 패턴:실패(z)\n3-4-2-1 return ok(1)"])
    # Another scope reads first. Only the later wait in the owning scope settles the failure.
    outer="""1 function bad
1-1 output result<integer,text>
1-2 return err("fault")
2 function inspector
2-1 input h type:task<integer,text>
2-2 output result<integer,text>
2-3 대조 값:task.wait(h)
2-3-1 경우 패턴:성공(v)
2-3-1-1 return ok(v)
2-3-2 경우 패턴:실패(e)
2-3-2-1 return ok(0)
"""
    for later in (True,False):
        steps=["const x value:propagate(task.start(bad()))","const y value:propagate(task.scope(inspector(x)))",
              "대조 값:task.wait(y)\n4-4-1 경우 패턴:성공(a)\n4-4-2 경우 패턴:실패(b)\n4-4-2-1 return ok(1)"]
        steps.append(handle_wait("x","ok(8)","ok(7)") if later else "return ok(9)")
        tests["foreign"+str(later)]=outer+func(4,"branch",result,steps)+entry(
            "result<result<integer,task_reason<task.start_error>>,task.start_error>",["const g value:propagate(task.scope(branch()))","return ok(task.wait(g))"])
    return tests

def parsed(raw,artifact,stamp=None):
    return TaskAudit(io.BytesIO(raw),artifact_sha256=digest(artifact),expected_digest=stamp)
def inspect_image(image,*args):
    summary=json.loads(ok(TOOL,"audit-tasks",image,*args))
    raw=ok(TOOL,"audit-tasks",image,"--events",*args)
    log=parsed(raw,image)
    assert summary=={**log.header,**log.end}
    assert raw==ok(FRESH,"audit-tasks",image,"--events",*args)
    assert raw==ok(STRESS,"audit-tasks",image,"--events",*args)
    return summary,raw,log
def stable(log):
    # Source and package may sort the same declarations differently.
    data=deepcopy((log.tickets,log.denials))
    for row in [*data[0].values(),*data[1]]:
        for part in [row,*row.get("activity",[])]:
            for k in ("site","target"):
                if k in part:part[k]=log.sites[part[k]]["id"]
    return data
def check_case(w,old,key,text):
    d=w/key;d.mkdir()
    p=packed(d,key,text);s=p.with_suffix(".omni")
    b=d/"program.obc";hashes=[]
    for k,t in enumerate((EXE,FRESH,old,TOOL)):
        target=d/f"{k}.obc" if k!=3 else b
        ok(t,"build",p,target);hashes.append(digest(target))
    assert len(set(hashes))==1
    ok(TOOL,"check",b)
    report,raw,log=inspect_image(b)
    original=ok(EXE,"trace-tasks",b)
    reference=[json.loads(row) for row in original.splitlines()]
    assert all(log.end[k]==v for k,v in reference[-1].items()),key
    assert ok(old,"run",b)==ok(TOOL,"run",b)
    ends=[(r["ticket"],r["event"]) for r in reference if r["event"] in ("done","failed","resource","cancelled","child-failed")]
    assert ends==[(r["ticket"],r["outcome"]) for r in map(json.loads,raw.splitlines()) if r["event"]=="finish"]
    captures={}
    for path in (s,p,b):
        assert ok(FRESH,"trace-tasks",path)==original
        assert ok(EXE,"trace-waits",path)==ok(FRESH,"trace-waits",path)
        data=ok(FRESH,"audit-tasks",path,"--events")
        other=parsed(data,path)
        assert other.end==log.end and stable(other)==stable(log),key
        if path==p:assert other.header["packageRevision"]==revision(p)
        assert {r["id"] for r in other.sites.values()}=={r["id"] for r in log.sites.values()}
        captures[path.suffix]=other.digest
    (OUT/"captures"/(key+".jsonl")).write_bytes(raw)
    return dict(source=digest(s),package=digest(p),image=digest(b),captures=captures,summary=report)

def expectations(data):
    def row(k):return data[k]["summary"]
    assert row("missing")["value"]=="성공(7)" and row("missing")["unreadRootFailures"]==1
    assert row("found")["unreadFailures"]==0 and "저장 공간 부족" in row("found")["value"]
    for key in ("fuel-1","fuel4294967296"):assert row(key)["refusals"]["budget"]==1 and row(key)["started"]==0
    assert row("fuel0")["outcomes"]["resource"]==1 and row("fuel4294967295")["outcomes"]["done"]==1
    assert row("noScope")["refusals"]["noScope"]==1
    assert row("full")["refusals"]["capacity"]==1 and row("full")["outcomes"]["cancelled"]==64
    assert row("doubleCancel")["requests"]==2 and row("doubleCancel")["accepted"]==1
    assert row("lateCancel")["accepted"]==0 and row("lateCancel")["requests"]==1
    assert row("clean")["cleanupFailures"]==2 and row("clean")["unread"]==0
    assert row("handled")["settledMembers"]==1 and row("handled")["value"]=="성공(성공(8))"
    assert row("readTwice")["reads"]==2 and row("readTwice")["distinctRead"]==1
    assert row("interrupted")["parks"]>0 and row("interrupted")["unread"]==2
    assert row("foreignFalse")["unsettledMemberFailures"]==1 and row("foreignFalse")["unreadFailures"]==0
    assert row("foreignTrue")["settledMembers"]==1 and row("foreignTrue")["value"]=="성공(성공(8))"
    assert row("size-96")["distinctRead"]==96 and row("size-96")["peak"]==1
    assert row("child-failed")["outcomes"]["childFailed"]==1
    assert row("screen")["outcomes"]["cancelled"]==1 and row("screen")["requests"]==0

def main():
    (OUT/"captures").mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=previous(w)
        rules=matrix(w,old);data={}
        for name,text in programs().items():
            data[name]=check_case(w,old,name,text)
            print("PASS",name,flush=True)
        expectations(data)
        save("audit",dict(toolSha256=tools(),prior=digest(PRIOR),seed=digest(EXE),fresh=digest(FRESH),stress=digest(STRESS),
                          matrix=rules,programs=data))
if __name__=="__main__":main()
