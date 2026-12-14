"""Negative controls, optional status, linked module and exercise of the scan bound."""
from test_build_duty import (ROOT,OUT,STAGE,TOOL,EXE,FRESH,FILES,TaskAudit,deepcopy,previous,tools,digest,read,save,
                             get,ok,execute,packed,parsed,capture,wire,refuse,GIVE,READ,io,sys,Path,json,tempfile)
from test_build_audit import MAIN
from task_sites import wait_sites

def invalid():
    results=[]
    for name,op,field,bad in [
            ("give","pass","path",[True]),("give","pass","path",[-2]),("give","pass","event","other"),
            ("give","pass","slot",0),("give","pass","kind","body"),("take","pass","actor",10),
            ("give","pass","ticket",5),("give","pass","peer",1),("give","pass","site",100),
            ("nested","receive","peer",2),("foreignFalse","spawn","peer",7),
            ("slots","call","slot",16),("slots","call","slot",-3),
            ("root","automatic","actor",1),("root","automatic","origin","explicit"),
            ("screen","automatic","actor",0),("screen","automatic","ticket",2),
            ("explicit","request","accepted",False),("explicit","result","byCause",{}),
            ("explicit","result","unreadByCause",{}),("give","result","allTicketErrorsRead",True),
            ("give","result","passes",0),("give","result","passesComplete",1),
            ("give","capture","format","omnis-task-audit/1"),("root","result","requireRead",1)]:
        data=list(map(json.loads,capture(name).read_bytes().splitlines()))
        row=next(v for v in data if v["event"]==op or v.get("kind")==op)
        row[field]=bad
        raw=b"".join(wire(r).encode()+b"\n" for r in data)
        refuse(TaskAudit,io.BytesIO(raw),artifact_sha256=data[0]["artifactSha256"])
        results.append([name,op,field,bad])
    return results

def clients(w,*,verify=False):
    data=read("duty")["programs"]
    for name in data:
        audit=get(name,data);first=audit.review()
        a={r["ticket"] for r in audit.view()["records"]};b={r["ticket"] for r in audit.view("unsettled")["records"]}
        assert (len(a),len(b),len(a&b),len(a|b))==tuple(first[k] for k in ("unread","unsettled","both","distinct"))
        first["unreadByCause"].clear()
        assert audit.review()==data[name]["review"]
    legacy=OUT/"audit/captures/foreignFalse.jsonl"
    info=read("audit/audit")["programs"]["foreignFalse"]
    with legacy.open("rb") as f:log=TaskAudit(f,artifact_sha256=info["image"],expected_digest=info["captures"][".obc"])
    assert log.review()["unsettled"]==1 and "unreadByCause" not in log.review()
    lock=OUT/"audit/작업.lock";lib=OUT/"audit/작업분기.ons";image=OUT/"audit/작업연결.obc"
    raw=ok(TOOL,"audit-tasks",image,"--events","--require-read");path=capture("linked")
    if verify:assert path.read_bytes()==raw
    else:path.write_bytes(raw)
    log=parsed(raw,image)
    views=wait_sites(TOOL,MAIN,path,stamp=digest(path),lock=lock,libraries=[lib],contexts=("current","scope"))
    assert views[0]["possible"]==2 and views[0]["observed"]==1 and not views[1]["observed"]
    transfer,=[r for r in log.tickets[1]["activity"] if r["event"]=="pass"]
    assert log.sites[transfer["site"]]["unit"]==0 and transfer["slot"]==0
    read_event,=[r for r in log.tickets[1]["activity"] if r["event"]=="read"]
    assert log.sites[read_event["site"]]["unit"]==1
    refuse(wait_sites,TOOL,MAIN,path,stamp=digest(legacy),lock=lock,libraries=[lib],contexts=["current"])
    cli=ROOT/"experiments/ai_view/task_audit.py"
    cmd=[sys.executable,"-X","utf8",cli,path,"--sha256",log.digest,"--artifact",image,"--review"]
    assert json.loads(ok(*cmd))==log.review()
    for extra in [["--count"],["--detail"],["--view","denials"],["--ticket","1"],["--sha256","0"*64]]:
        result=execute(*cmd,*extra);assert result.returncode and not result.stdout
    for flag in ("--responsibility","--events","--require-read"):
        result=execute(TOOL,"audit-tasks",image,flag,flag)
        assert result.returncode==2 and result.stdout.startswith(b"Omnis seed") and b'"event"' not in result.stdout
    return dict(transfers=log.view("ticket",ticket=1,detail=True),waits=views)

def profiles(w):
    folder=w/"partial";folder.mkdir()
    for k in FILES:
        if k!="generator.obc":(folder/k).write_bytes((STAGE/k).read_bytes())
    image=w/"watch.obc";ok(TOOL,"build",GIVE,image)
    exe=folder/FILES[0];profile=folder/"contracts.obc"
    for flags in ([],["--events"],["--responsibility"],["--events","--responsibility"]):
        assert ok(exe,"audit-tasks",image,*flags)==ok(TOOL,"audit-tasks",image,*flags)
    old=previous(w)
    profile.write_bytes((old.parent/profile.name).read_bytes())
    p=execute(exe,"audit-tasks",image,"--responsibility")
    assert p.returncode and not p.stdout and b"E_NAME" in p.stderr
    dest=w/"custom.obc";ok(TOOL,"build",GIVE,dest,"--checker",profile)
    assert digest(image)==digest(dest)
    body=(STAGE/"contracts.omni").read_text(encoding="utf8")
    results={}
    for name,needle,target in (("missing","640 함수 종료분류","640 함수 다른분류"),
            ("user",'640-4-1-1-1-1 반환 "explicitCancel"','640-4-1-1-1-1 반환 "rootCancel"'),
            ("scope",'640-4-1-2-1-1 반환 "scopeCancel"','640-4-1-2-1-1 반환 "explicitCancel"'),
            ("root",'640-4-1-3-1-1 반환 "rootCancel"','640-4-1-3-1-1 반환 "scopeCancel"'),
            ("unknown",'640-5-1-1 반환 "invalid"','640-5-1-1 반환 "done"'),
            ("child",'640-7-1-1 반환 "childFailed"','640-7-1-1 반환 "failed"')):
        assert body.count(needle)==1
        f=w/f"{name}.omni";f.write_bytes(body.replace(needle,target).encode());b=f.with_suffix(".obc")
        ok(FRESH,"build",f,b);profile.write_bytes(b.read_bytes())
        p=execute(exe,"audit-tasks",image,"--require-read","--events")
        code="E_NAME" if name=="missing" else "E_BIND_PROFILE"
        assert p.returncode not in (0,3) and not p.stdout and code.encode() in p.stderr,(name,p.stderr)
        results[name]=code
    return dict(mutations=results,withoutGenerator=True,previousOverride=digest(dest))

def bound(w):
    # Over one million scalar visits from an aliased list. No giant event file.
    source="""1 function inspect
1-1 input xs type:list<integer>
1-2 output integer
1-3 return 1
2 function main
2-1 output integer
2-2 const data value:["""+",".join(["0"]*128)+"""]
2-3 var total type:integer value:0
2-4 loop mode:times count:10000
2-4-1 set target:total value:total+inspect(xs:data)
2-5 return total
"""
    f=w/"bound.omni";f.write_bytes(source.encode())
    b=w/"bound.obc";ok(TOOL,"build",f,b)
    raw=ok(TOOL,"audit-tasks",b,"--events","--responsibility")
    a=parsed(raw,b)
    assert a.end["value"]==ok(TOOL,"run",b).decode().strip()=="10000"
    assert a.review()["passesComplete"] is a.view()["passesComplete"] is False
    return dict(image=digest(b),capture=a.digest,summary=a.end)
def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        results=dict(toolSha256=tools(),negative=invalid(),link=clients(w),profile=profiles(w),bound=bound(w))
        save("clients",results)
        print("PASS",len(results["negative"]),"negative checks and capture limit")
if __name__=="__main__":main()
