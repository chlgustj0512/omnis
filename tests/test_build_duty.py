"""Cross-check task supervision, cancellation and alias transport against the preceding bundle."""
from zipfile import ZipFile
from itertools import product
from pathlib import Path
import io,json,sys,tempfile,subprocess
from copy import deepcopy
from test_build_audit import (ROOT,TOOL,STAGE,FILES,EXE,OUT as LAST,TaskAudit,programs,ok,execute,packed,parsed,
                              rejected,wire,uid,digest,tools,entry,func,BAD,WORK,COMBINED)
from test_tasks import OFFER
from test_write_history import refuse
OUT=ROOT/"output/build-duty-0.23"
PRIOR=LAST/"OMNIS_작업결과와모듈검사_Windows-x64.zip"
FRESH=ROOT/"build/omnis-duty-seed.exe"
STRESS=ROOT/"build/omnis-duty-stress.exe"
RULES=ROOT/"src/bootstrap/bind/작업책임.omni"
GIVE=ROOT/"examples/tasks/표전달.omni"
READ=ROOT/"examples/tasks/표확인.omni"
SCREEN=ROOT/"examples/tasks/화면닫기.omni"

def read(name):
    return json.loads((OUT/(name+".json")).read_bytes())

def save(name,data):
    (OUT/(name+".json")).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")

def previous(w):
    stage=w/"previous";stage.mkdir()
    with ZipFile(PRIOR) as z:
        for f in FILES:(stage/f).write_bytes(z.read(f))
    return stage/FILES[0]

def matrix(w,old):
    rows=[]
    for outcome,origin in product(("done","failed","resource","child-failed","cancelled","bad"),("none","explicit","scope","root","bad")):
        v="invalid"
        if outcome=="cancelled" and origin in ("explicit","scope","root"):v=origin+"Cancel"
        elif origin=="none" and outcome in ("done","failed","resource","child-failed"):v="childFailed" if outcome=="child-failed" else outcome
        rows.append([outcome,origin,v])
    s=w/"cause.omni";text=RULES.read_text(encoding="utf8")+"""
41 함수 검사 모듈:작업책임 범위:공개
41-1 출력 목록<글자>
41-2 변수 답 종류:목록<글자> 값:[]
"""
    for i,(k,c,_) in enumerate(rows,3):
        text+=f'41-{i} 바꾸기 대상:답 값:목록.추가(답,종료분류(outcome:"{k}",origin:"{c}"))\n'
    s.write_bytes((text+"41-33 반환 답\n").encode())
    images=[]
    for j,t in enumerate((EXE,old,TOOL,FRESH)):
        b=w/f"rule{j}.obc";ok(t,"build",s,b);images.append(digest(b))
        assert json.loads(ok(t,"run",b,"작업책임::검사"))==[r[2] for r in rows]
    assert len(set(images))==1
    return dict(source=digest(s),image=images[0],rows=rows)

def cases():
    result=programs()
    result.update(give=GIVE.read_text(encoding="utf8"),take=READ.read_text(encoding="utf8"))
    output="result<integer,task.start_error>"
    start="const x value:propagate(task.start(work(n:100)))"
    badbudget="const y value:propagate(task.start(work(n:1),-1))"
    cancel="const u value:task.cancel(x)"
    for name,steps in [("explicit",[cancel]),("root",[badbudget]),("firstWins",[cancel,badbudget]),
                       ("again",[cancel,"const v value:task.cancel(x)"])]:
        result[name]=WORK+entry(output,[start,*steps,"return ok(9)"])
    result["scopeRoot"]=WORK+entry(output,[start.replace("start","scope"),badbudget,"return ok(9)"])
    result["resourceUnread"]=WORK+entry(output,[start.replace("(n:100))","(n:100),0)"),"return ok(1)"])
    result["rootTicket"]=BAD+entry(OFFER,["return task.start(bad())"])
    result["nested"]=BAD+func(4,"f",OFFER,["return task.start(bad())"])+entry(
        "result<result<task<integer,text>,task_reason<task.start_error>>,task.start_error>",
        ["const h value:propagate(task.start(f()))","return ok(task.wait(h))"])
    result["list"]=BAD+entry("result<list<task<integer,text>>,task.start_error>",
                              ["const h value:propagate(task.start(bad()))","return ok([h,h])"])
    result["record"]=BAD+entry("result<묶음표,task.start_error>",
        ["const h value:propagate(task.start(bad()))","return ok(묶음표(왼쪽:h,오른쪽:[h,h]))"])+"""
4 묶음 묶음표
4-1 칸 오른쪽 종류:목록<작업<정수,글자>>
4-2 칸 왼쪽 종류:작업<정수,글자>
"""
    result["slots"]=BAD+"""4 function selectone
4-1 input left type:task<integer,text>
4-2 input right type:task<integer,text>
4-3 output task<integer,text>
4-4 return left
"""+entry(COMBINED,["const a value:propagate(task.start(bad()))","const b value:propagate(task.start(bad()))",
                     "return ok(task.wait(selectone(right:b,left:a)))"])
    return result

def run_review(t,p,strict=False):
    command=["--require-read"] if strict else ["--responsibility"]
    a=execute(t,"audit-tasks",p,"--events",*command)
    assert a.returncode in (0,3) and not a.stderr,(t,p,a.returncode,a.stderr.decode())
    log=parsed(a.stdout,p)
    assert log.end["requireRead"] is strict and log.end["passesComplete"]
    assert a.returncode==(3 if strict and log.end["unreadFailures"] else 0)
    return log,a.stdout

def compact(log):
    data={**log.header,**log.end}
    del data["passes"];del data["passesComplete"]
    return data

def verify_one(w,old,name,text):
    folder=w/name;folder.mkdir()
    p=packed(folder,name,text);b=folder/"current.obc";legacy=folder/"previous.obc"
    for tool,image in ((TOOL,b),(old,legacy)):ok(tool,"build",p,image)
    assert b.read_bytes()==legacy.read_bytes()
    before=ok(old,"audit-tasks",b,"--events")
    assert before==ok(TOOL,"audit-tasks",b,"--events")
    log,raw=run_review(TOOL,b)
    assert raw==ok(FRESH,"audit-tasks",b,"--events","--responsibility")==ok(STRESS,"audit-tasks",b,"--responsibility","--events")
    baseline=json.loads(before.splitlines()[-1])
    assert baseline=={k:log.end[k] for k in baseline}
    assert log.end["value"]==ok(old,"run",b).decode().strip()==ok(TOOL,"run",b).decode().strip()
    assert compact(log)==json.loads(ok(TOOL,"audit-tasks",b,"--responsibility"))
    check,detail=run_review(TOOL,b,True)
    assert detail==raw.replace(b'"requireRead":false',b'"requireRead":true')
    simple=execute(TOOL,"audit-tasks",b,"--require-read")
    assert not simple.stderr and simple.returncode==(3 if log.end["unreadFailures"] else 0)
    assert json.loads(simple.stdout)==compact(check)
    captures={}
    for src in (p,p.with_suffix(".omni")):
        other,data=run_review(FRESH,src)
        assert other.end==log.end
        captures[src.suffix]=other.digest
    (OUT/"captures"/(name+".jsonl")).write_bytes(raw)
    return dict(source=digest(p.with_suffix(".omni")),package=digest(p),image=digest(b),legacy=sha(before),
                capture=log.digest,otherFormats=captures,summary=log.end,review=log.review(),status=simple.returncode)

def sha(raw):
    from hashlib import sha256
    return sha256(raw).hexdigest()
def capture(name):
    return OUT/f"captures/{name}.jsonl"
def get(name,data):
    info=data[name]
    with capture(name).open("rb") as f:return TaskAudit(f,artifact_sha256=info["image"],expected_digest=info["capture"])

def expectations(data):
    def row(n):return data[n]["summary"]
    for key,cause in (("explicit","explicitCancel"),("firstWins","explicitCancel"),("again","explicitCancel"),
                      ("root","rootCancel"),("scopeRoot","rootCancel"),("screen","scopeCancel"),
                      ("resourceUnread","resource"),("give","failed"),("nested","failed")):
        assert row(key)["unreadByCause"][cause]==1 and data[key]["status"]==3,key
    assert row("full")["unreadByCause"]["rootCancel"]==64
    assert row("doubleCancel")["byCause"]["explicitCancel"]==1 and not data["doubleCancel"]["status"]
    assert row("lateCancel")["byCause"]["explicitCancel"]==0
    assert row("take")["unreadFailures"]==0 and "저장 공간 부족" in row("take")["value"]
    for key in ("give","take"):
        a=get(key,data)
        assert [r["kind"] for r in a.tickets[1]["activity"] if r["event"]=="pass"]==["return","call","return"]
    for key,where in (("rootTicket",[[-1]]),("list",[[-1,0],[-1,1]]),("record",[[-1,0,0],[-1,0,1],[-1,1]])):
        a=get(key,data)
        assert [r["path"] for r in a.tickets[1]["activity"] if r["event"]=="pass" and r["kind"]=="entry"]==where
        assert a.review()["distinct"]==1
    nested=get("nested",data)
    assert [r.get("kind") for r in nested.tickets[2]["activity"]]==["body","receive","entry"]
    slots=get("slots",data)
    for i in (1,2):assert slots.tickets[i]["activity"][0]["slot"]==i-1
    assert slots.tickets[1]["reads"]==1 and slots.tickets[2]["reads"]==0
    assert get("foreignFalse",data).review()["unsettled"]==1 and data["foreignFalse"]["status"]==0
    assert get("foreignTrue",data).review()["unsettled"]==0
    a=get("screen",data).review()
    assert a["unread"]==a["unsettled"]==a["both"]==a["distinct"]==1

def main():
    (OUT/"captures").mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);old=previous(w);table=matrix(w,old)
        data={}
        for key,text in cases().items():
            data[key]=verify_one(w,old,key,text)
            print("PASS",key,flush=True)
        expectations(data)
        save("duty",dict(toolSha256=tools(),seed=digest(EXE),fresh=digest(FRESH),stress=digest(STRESS),
                         prior=digest(PRIOR),matrix=table,programs=data))
if __name__=="__main__":main()
