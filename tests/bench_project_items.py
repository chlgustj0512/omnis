"""Controlled known-address workload. No model. Rotate order; compile and run exact
same inputs both ways. Include even the unabridged native CLI receipts."""
from project_market import (ENTRY,VALUES,DEMO,EXE,BEFORE,ROOT,OUT,Path,save,get,sys,key,
        digest,wire,read,json,tempfile,inputs,label,expected)
from project_history import stable
from review_fold_file import sample
from review_value_pairs import small,Counts
from time import perf_counter
from statistics import median
import shutil
def workload(w,plan,old):
    cmds=[];steps=[];logs=[]
    base=inputs();prior=get("market")["query"]
    def tool(*args):
        exe=BEFORE if old else EXE
        rc,out,err,t=sample([exe,*args])
        assert not rc and not err,(rc,err)
        steps.append(t)
        cmds.append(args[0])
        raw=out.decode().strip()
        logs.extend([[exe.name,*small(args)],raw])
        return json.loads(raw)
    pkgs={read(p)["packageId"]:p for p in (base[4],base[6])}
    entry=w/"program.omni";lock=w/"omnis.lock";compiled=w/"program.obc"
    edits=plan["changes"]
    wanted={k:list(v)for k,v in VALUES.items()}
    for change in edits:wanted[label(change)][change["position"]-1]=int(change["new"])
    start=perf_counter()
    if old:
        w.mkdir()
        shutil.copyfile(base[0],entry)
        libs=pkgs.copy()
        for i,change in enumerate(edits):
            unit=change["packageId"];src=libs[unit];uid=change["statement"]["id"]
            rev=read(src)["revision"];out=w.parent/(str(i)+".ons")
            args=[uid,change["old"],change["new"]]
            if change["explicit"]:args+=["--at",str(change["position"])]
            view=tool("preview-item",src,rev,*args)
            assert view["position"]==change["position"]
            committed=tool("replace-item",src,rev,out,*args,"--expect",view["revision"])
            assert committed==view
            libs[unit]=out
        for unit,p in libs.items():shutil.copyfile(p,w/(unit+".ons"))
        links=[];switches=[]
        for ref in read(base[2])["imports"]:
            links.extend([w/(ref["packageId"]+".ons"),ref["module"],ref["alias"]])
        for unit in libs:switches.extend(["--library",w/(unit+".ons")])
        tool("lock",lock,*links)
        tool("build",entry,compiled,"--lock",lock,*switches)
    else:
        args=[*base,"--session",prior["session"]]
        for change in edits:
            args+=["--set",str(change["site"]),change["old"],change["new"]]
            if change["explicit"]:args+=["--at",str(change["position"])]
        reviewed=tool("preview-items",*args)
        assert reviewed==plan
        assert tool("save-items",*args,"--expect",reviewed["ticket"],"--out",w)==plan
    output=tool("run",compiled,ENTRY);assert output==expected(wanted)
    elapsed=round((perf_counter()-start)*1000,3)
    return dict(ms=elapsed,commands=cmds,steps=steps,transcript=logs,
        files={p.name:digest(p)for p in w.iterdir()},output=key(wire(output)))
def summary(samples):
    out={}
    for mode in ("previous","current"):
        rows=[v for v in samples if v["mode"]==mode]
        assert len(rows)==6 and sum(v["first"]for v in rows)==3
        out[mode]=dict(ms=round(median(v["ms"]for v in rows),3),peakWorkingSet=max(t["peakWorkingSet"]for v in rows for t in v["steps"]),
                 processes=len(rows[0]["steps"]),tokens=rows[0]["tokens"])
    return out
def run(w):
    count=Counts()
    info=get("transactions");cases={}
    for name in ("plan","both"):
        data=info[name];samples=[];trace={};ref=None
        for i in range(6):
            for idx,mode in enumerate((["previous","current"]if i%2==0 else ["current","previous"])):
                folder=w/(name+str(i)+mode);folder.mkdir()
                result=workload(folder/"copy",data,mode=="previous")
                transcript=result.pop("transcript")
                assert trace.setdefault(mode,transcript)==transcript
                if not ref:ref=result["files"]
                assert ref==result["files"],[(k,v,h)for k,v in ref.items()if (h:=result["files"][k])!=v]
                assert ref["program.obc"]==data["imageSha256"]
                samples.append(dict(mode=mode,first=idx==0,round=i,tokens=count(wire(transcript)),**result))
        cases[name]=dict(summary=summary(samples),rows=samples,trace=trace)
    return dict(binary=digest(EXE),prior=digest(BEFORE),cases=cases)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    if "--record"in sys.argv:save("batch",r)
    assert stable(get("batch"))==stable(r)
    for k,v in r["cases"].items():print(k,v["summary"])
