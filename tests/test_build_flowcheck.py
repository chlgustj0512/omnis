"""Cross-check conditional ticket paths against the prior release and shared execution traces."""
from pathlib import Path
from zipfile import ZipFile
import json,sys,tempfile
from collections import Counter
import test_build_duty as prior
from test_build_duty import (ROOT,OUT as LAST,STAGE,TOOL,FILES,EXE,GIVE,READ,ok,execute,parsed,packed,digest,
                             tools,wire,BAD,entry,COMBINED,cases,sha)
from test_build_audit import MAIN
OUT=ROOT/"output/build-flowcheck-0.23"
PRIOR=LAST/"OMNIS_작업표와취소사유_Windows-x64.zip"
FRESH=ROOT/"build/omnis-flowcheck-seed.exe"
STRESS=ROOT/"build/omnis-flowcheck-stress.exe"
MIX=ROOT/"tests/선택확인.omni"
RULES=ROOT/"src/bootstrap/bind/표흐름.omni"
LABELS="wait drop returned handoff mixed review refused".split()

def read(key):return json.loads((OUT/(key+".json")).read_bytes())
def save(key,value):
    (OUT/(key+".json")).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf8")
def previous(w):
    stage=w/"previous";stage.mkdir()
    with ZipFile(PRIOR) as z:
        for f in FILES:(stage/f).write_bytes(z.read(f))
    assert {f:digest(stage/f) for f in FILES}==prior.read("verification")["toolSha256"]
    return stage/FILES[0]

def matrix(w,old):
    rows=[]
    s=w/"pred.omni"
    text=RULES.read_text(encoding="utf8")+"""
42 함수 검사 모듈:표흐름 범위:공개
42-1 출력 목록<글자>
42-2 변수 답 종류:목록<글자> 값:[]
"""
    for mask in range(64):
        labels=[label for j,label in enumerate(LABELS[:4]) if mask&(1<<j)]
        expected="refused" if mask&32 else "review" if mask&16 or not labels else "mixed" if len(labels)>1 else labels[0]
        parts=[key+":"+("참" if mask&(1<<j) else "거짓") for j,key in enumerate("waited dropped returned shared uncertain refused".split())]
        text+=f'42-{mask+3} 바꾸기 대상:답 값:목록.추가(답,경로판정({",".join(parts)}))\n'
        rows.append(expected)
    s.write_bytes((text+"42-67 반환 답\n").encode())
    images=[]
    for j,exe in enumerate((EXE,old,TOOL,FRESH,STRESS)):
        b=w/f"pred{j}.obc";ok(exe,"build",s,b);images.append(digest(b))
        assert json.loads(ok(exe,"run",b,"표흐름::검사"))==rows
    assert len(set(images))==1
    return dict(source=digest(s),image=images[0],rows=rows)

def checked(w,p,name,old,*,flags=(),start=None,expect=None):
    a,b,d,e=[w/f"{name}{n}.obc" for n in ("-prior","","-checked","-strict")]
    extra=[] if start is None else ["--task-entry",start]
    plain=ok(old,"build",p,a,*flags)
    assert plain==ok(TOOL,"build",p,b,*flags)
    q=json.loads(ok(TOOL,"build",p,d,"--review-tasks",*flags,*extra))
    flow=q.pop("taskFlow")
    assert q==json.loads(plain) and digest(a)==digest(b)==digest(d)==flow["artifactSha256"]
    args=["check-tasks",b]+([] if start is None else [start])
    out=ok(TOOL,*args)
    assert out==ok(FRESH,*args)==ok(STRESS,*args) and json.loads(out)==flow
    rows=flow["sites"];labels=[x["status"] for x in rows]
    if expect is not None:assert labels==expect,(name,labels,expect)
    assert flow["count"]==len(rows) and Counter(labels)==Counter(flow["counts"]) and list(flow["counts"])==LABELS
    result=execute(TOOL,"build",p,e,*flags,"--reject-dropped",*extra)
    if "drop" in labels:
        node=rows[labels.index("drop")]["start"]
        assert result.returncode==2 and not e.exists() and not result.stdout
        assert b"E_TASK_DROPPED" in result.stderr and node["path"].encode() in result.stderr
    else:
        assert result.returncode==0 and json.loads(result.stdout)["taskFlow"]==flow and digest(e)==digest(b)
    return dict(source=digest(p),bytes=b.stat().st_size,flow=flow,rejected=result.returncode==2)

def custom():
    base=MIX.read_text(encoding="utf8")
    start="const h value:propagate(task.start(bad()))"
    done="return ok(task.wait(h))"
    simple="result<integer,task.start_error>"
    pick="""4 function pick
4-1 input x type:task<integer,text>
4-2 output task<integer,text>
4-3 return x
"""
    record=cases()["record"].split("\n4 묶음")[1]
    return {
        "mixed":(base,["mixed"]),
        "true":(base.replace("값:확인","값:참"),["wait"]),
        "false":(base.replace("값:확인","값:거짓"),["drop"]),
        "dead":(base.replace("2-3 상수 저장표 값:전파(작업.시작(저장()))\n2-4 조건 값:확인","2-3 조건 값:거짓")
                 .replace("2-4-","2-3-").replace("작업.기다림(저장표)","작업.기다림(전파(작업.시작(저장())))"),[]),
        "never":(BAD+entry(simple,[start,"loop mode:while test:true\n3-3-1 const local value:1"]),["review"]),
        "alias":(BAD+pick+entry(COMBINED,[start,"const a value:pick(h)","return ok(task.wait(pick(a)))"]),["wait"]),
        "recursive":(BAD+pick.replace("return x","return pick(x)")+entry(COMBINED,[start,"return ok(task.wait(pick(h)))"]),["review"]),
        "recordRead":(BAD+entry(COMBINED,[start,"const box value:묶음표(왼쪽:h,오른쪽:[h])","return ok(task.wait(box.왼쪽))"])+"\n4 묶음"+record,["wait"]),
        "iteration":(BAD+entry(simple,[start,"loop mode:each items:[h] name:item\n3-3-1 대조 값:task.wait(item)\n3-3-1-1 경우 패턴:성공(v)\n3-3-1-2 경우 패턴:실패(e)","return ok(3)"]),["review"]),
        "loopWait":(BAD+entry(COMBINED,[start,"loop mode:times count:2\n3-3-1 대조 값:task.wait(h)\n3-3-1-1 경우 패턴:성공(v)\n3-3-1-2 경우 패턴:실패(e)",done]),["wait"]),
        "large":(BAD+entry(COMBINED,[start,"loop mode:while test:true\n3-3-1 대조 값:task.wait(h)\n3-3-1-1 경우 패턴:성공(v)\n3-3-1-2 경우 패턴:실패(e)"]),["wait"]),
        "invalidBefore":(BAD+entry(COMBINED,[start,"const a value:propagate(task.start(bad(),-1))",done]),["drop","refused"]),
        "overwrite":(BAD+entry(COMBINED,["var h type:task<integer,text> value:propagate(task.start(bad()))",
                 "set target:h value:propagate(task.start(bad()))",done]),["drop","wait"]),
    }

def invalid(w,old):
    p=w/"give.obc";out=w/"forbidden.obc"
    tests=[["--review-tasks","--reject-dropped"],["--task-entry","접수"],["--review-tasks","--rv64"],
           ["--review-tasks","--circuit","주함수"],["--review-tasks","--task-entry","없음"],
           ["--review-tasks","--checker",old.parent/"contracts.obc"]]
    errors=[]
    for flags in tests:
        r=execute(TOOL,"build",GIVE,out,*flags)
        assert r.returncode and not out.exists() and not r.stdout,(flags,r.stdout)
        errors.append(next(s for s in r.stderr.decode().split() if s.startswith("E_")).rstrip(":"))
    ok(TOOL,"build",GIVE,out,"--checker",old.parent/"contracts.obc")
    assert digest(out)==sha((w/"alternate.obc").read_bytes())
    r=execute(TOOL,"build",GIVE,out,"--reject-dropped")
    assert r.returncode and b"E_TASK_DROPPED" in r.stderr and digest(out)==digest(w/"alternate.obc")
    truncated=w/"invalid.obc";truncated.write_bytes(p.read_bytes()[:-1])
    for arg in ([p,"미정"],[truncated]):
        r=execute(TOOL,"check-tasks",*arg);assert r.returncode and not r.stdout
    stage=w/"incomplete";stage.mkdir()
    for f in FILES:
        if f!="generator.obc":(stage/f).write_bytes((STAGE/f).read_bytes())
    exe=stage/FILES[0]
    assert ok(exe,"check-tasks",p)==ok(TOOL,"check-tasks",p)
    body=(STAGE/"contracts.omni").read_text(encoding="utf8")
    bad={}
    for label in LABELS:
        needle=f'반환 "{label}"';assert needle in body[body.index("641 함수 경로판정"):]
        a,tail=body.split("641 함수 경로판정")
        src=w/f"{label}.omni";src.write_bytes((a+"641 함수 경로판정"+tail.replace(needle,'반환 "bad"',1)).encode())
        image=w/f"profile-{label}.obc";ok(FRESH,"build",src,image)
        (stage/"contracts.obc").write_bytes(image.read_bytes())
        r=execute(exe,"check-tasks",p)
        assert r.returncode and not r.stdout and b"E_BIND_PROFILE" in r.stderr,(label,r.stderr)
        bad[label]=digest(image)
    return dict(denials=errors,mutants=bad,withoutGenerator=True,corruptRejected=True,priorIntact=True)

def expectations(data):
    def statuses(k):return [r["status"] for r in data[k]["flow"]["sites"]]
    for key,want in {"give":"drop","take":"wait","explicit":"drop","rootTicket":"returned","nested":"wait handoff",
            "list":"returned","record":"returned","slots":"mixed drop","fuel-1":"refused","fuel4294967296":"refused",
            "fuel4294967295":"wait","fuel0":"wait","dinner":"mixed mixed","linked":"wait","alternate":"returned"}.items():
        assert statuses(key)==want.split(),key
    def site(name):return data[name]["flow"]["sites"][0]
    assert "cancel" in site("explicit")["evidence"] and "wait" not in site("explicit")["evidence"]
    assert {"call","forward","wait"}<=site("take")["evidence"].keys()
    assert site("linked")["evidence"]["wait"]["unit"]==1
    assert site("iteration")["reason"]=="iteration" and site("never")["reason"]=="no-exit"
    assert site("recursive")["reason"] in {"call-depth","analysis-limit"}

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=previous(w);rows={};table=matrix(w,old)
        for name,(txt,want) in custom().items():
            rows[name]=checked(w,packed(w,name,txt),name,old,expect=want)
        print("PASS new cases",flush=True)
        rows["alternate"]=checked(w,GIVE,"alternate",old,start="접수")
        rows["linked"]=checked(w,MAIN,"linked",old,flags=["--lock",LAST/"audit/작업.lock","--library",LAST/"audit/작업분기.ons"])
        for key,txt in cases().items():
            record=checked(w,packed(w,key,txt),key,old)
            b=w/f"{key}.obc";raw=ok(TOOL,"audit-tasks",b,"--events","--responsibility")
            assert raw==prior.capture(key).read_bytes()==ok(old,"audit-tasks",b,"--events","--responsibility")
            assert ok(old,"run",b)==ok(TOOL,"run",b)
            rows[key]=dict(record,capture=parsed(raw,b).digest)
        expectations(rows)
        save("flow",dict(toolSha256=tools(),seed=digest(EXE),fresh=digest(FRESH),stress=digest(STRESS),
             prior=digest(PRIOR),matrix=table,programs=rows,invalid=invalid(w,old)))
        print("PASS",len(rows),"programs",len(cases()),"prior traces",len(table["rows"]),"masks")
if __name__=="__main__":main()
