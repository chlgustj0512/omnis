"""Deterministic queries. No model calls. Expose warm, cold and native execution separately."""
from pathlib import Path
import json,tempfile,io
from time import perf_counter
from statistics import median
from test_build_audit import (ROOT,OUT,TOOL,EXE,FRESH,PRIOR,previous,tools,ok,digest,wire,packed,scaled,BAD,uid,
                              parsed,save,FOUND,MISS,TaskAudit)
from review_build_paths import Counts,sample,SIZES,compare_builds
from task_sites import wait_sites

def source(n):
    text=scaled(n).replace("3 function main",BAD+"3 function main").replace("3-4 return ok(s)",
        "3-4 const overlooked value:propagate(task.start(bad()))\n3-5 return ok(s)")
    return text+"".join(f"{i} function f{i}\n{i}-1 output integer\n{i}-2 return {i}\n" for i in range(4,n+1))

def old_unread(raw):
    errors=set();seen=set()
    for line in raw.splitlines():
        row=json.loads(line);event=row["event"]
        if event in ("cancelled","resource","failed","child-failed"):errors.add(row["ticket"])
        if event=="read":seen.add(row["ticket"])
    return sorted(errors-seen)

def query(log,n):
    rows=[log.view(),log.view("denials"),log.view("ticket",ticket=n,detail=True)]
    assert len(rows[0]["records"])==1 and rows[0]["records"][0]["ticket"]==n+1
    assert rows[1]["records"]==[]
    assert rows[2]["records"][0]["reads"]==1
    return rows

def elapsed(start):return round(1000*(perf_counter()-start),4)
def run_one(w,old,n,count):
    tag="batch"+str(n)
    p=packed(w,tag,source(n))
    image=w/(tag+".obc")
    for exe,b in ((old,w/"old.obc"),(TOOL,image)):ok(exe,"build",p,b)
    assert digest(image)==digest(w/"old.obc")
    paths={"runPrior":[old,"run",image],"run":[TOOL,"run",image],
           "tasks":[EXE,"trace-tasks",image],"waits":[EXE,"trace-waits",image],
           "summary":[TOOL,"audit-tasks",image],"events":[TOOL,"audit-tasks",image,"--events"]}
    data={};raws={}
    for i in range(6):
        for key in list(paths)[i:]+list(paths)[:i]:
            status,raw,err,stats=sample(paths[key]);assert not status and not err,(key,err)
            assert raw==raws.setdefault(key,raw)
            data.setdefault(key,dict(tokens=count(raw.decode().strip()),bytes=len(raw),samples=[]))["samples"].append(stats)
    for row in data.values():
        row.update({k:round(median(x[k] for x in row["samples"]),3) for k in ("ms","peakWorkingSet")})
    summary=json.loads(raws["summary"])
    assert summary["unreadRootFailures"]==summary["unreadFailures"]==1 and summary["distinctRead"]==n
    assert raws["runPrior"]==raws["run"] and summary["value"]==raws["run"].decode().strip()==f"성공({3*n})"
    assert old_unread(raws["tasks"])==[n+1]
    # Cold includes JSON parsing and validation with a known hash. Warm
    # reuses the same parsed snapshot, retaining all site and ticket records.
    raw=raws["events"];audit=parsed(raw,image)
    output=OUT/"captures"/f"batch{n}.jsonl";output.write_bytes(raw)
    assert digest(output)==audit.digest
    rows=query(audit,n)
    assert rows[0]["records"][0]["outcome"]=="failed"
    assert any(v.get("id")==uid("3-4",tag) for v in rows[0]["sites"])
    views=wait_sites(TOOL,p,output,stamp=audit.digest,contexts=["current","child"])
    assert views[0]["sites"][0]["reads"]==n and views[0]["possible"]==1 and views[1]["possible"]==0
    timings={"cold":[],"warm":[]};artifact=digest(image)
    for pass_no in range(20):
        for k in list(timings)[::(-1 if pass_no%2 else 1)]:
            start=perf_counter()
            if k=="cold":
                result=[TaskAudit(io.BytesIO(raw),artifact_sha256=artifact,expected_digest=audit.digest).view(kind,**opts)
                        for kind,opts in [("unread-errors",{}),("denials",{}),("ticket",dict(ticket=n,detail=True))]]
            else:result=query(audit,n)
            text=wire(result);timings[k].append(elapsed(start))
            assert result==rows and json.loads(text)==rows
    calls=[dict(args=["task_audit.py","capture.jsonl","--artifact",image.name,"--sha256",audit.digest,*cmd],reply=answer)
           for cmd,answer in zip([[],["--view","denials"],["--ticket",str(n),"--detail"]],rows,strict=True)]
    return dict(source=digest(p.with_suffix(".omni")),package=digest(p),image=digest(image),capture=audit.digest,
                native=data,summary=summary,queries=calls,queryTokens=count(wire(calls)),issueTokens=count(wire(rows[0])),
                possible=views,offlineMs=timings,medians={k:median(v) for k,v in timings.items()})

def main():
    count=Counts();(OUT/"captures").mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);old=previous(w)
        data=dict(toolSha256=tools(),prior=digest(PRIOR),modelCalls=0,cases={})
        for n in SIZES:
            folder=w/str(n);folder.mkdir()
            info=run_one(folder,old,n,count);data["cases"][str(n)]=info
            print(n,[row["tokens"]["o200k_base"] for row in info["native"].values()],info["medians"],flush=True)
        data["builds"]=compare_builds(w,old,MISS,[FOUND])
        save("cost",data)
if __name__=="__main__":main()
