"""Measure the host work behind both serialized traces, including retries."""
from test_launch_slot import (source,open_case,ROOT,TOOL,Selection,tools,wire,Counts,save,sha,
                              tempfile,Path,select,patch,launch_edit,refuse)
from test_build_routes import read
from review_fold_file import sample
from time import perf_counter
from statistics import median

def run_one(p,log,trace,mode,count):
    calls=[]
    def profile(tool,*args):
        rc,out,err,usage=sample([tool,*map(str,args)])
        assert not rc and not err
        calls.append(dict(cmd=args[0],**usage))
        return out
    with patch.object(launch_edit,"run",side_effect=profile):
        start=perf_counter()
        opts=trace[0]["open"].copy()
        opts["selection"]=Selection(**opts["selection"])
        opts.pop("scope")
        v=select(TOOL,p,log,**opts)
        if mode.startswith("menu"):
            assert v.menu()==trace[1]
            assert v.pick(**trace[2]["pick"])==trace[3]["preview"]
        else:assert v.preview()==trace[1]["preview"]
        if mode.endswith("Retry"):
            refuse(v.confirm,**trace[-4]["approve"])
            assert len(calls)==1
        result=v.confirm(**trace[-2]["approve"])
        wall=round(1000*(perf_counter()-start),3)
    assert sha(result)==trace[-1]["candidate"]
    assert [r["cmd"] for r in calls]==["build","replace-task-int","build"]
    return dict(ms=wall,peakChild=max(c["peakWorkingSet"] for c in calls),calls=calls,
                tokens=count(wire(trace)),command=count(wire(trace[-2])))

def aggregate(rows):
    return {mode:{k:median(r[mode][k] for r in rows.values()) for k in ("ms","peakChild")}
            for mode in rows["3-1"]}

def measure(w):
    report=read("slots");rows={};count=Counts()
    for n,m,op in [(3,2,"task.start"),(24,3,"task.scope"),(97,4,"작업.시작")]:
        tag=f"list{n}"
        src=source(n,m,op)
        p,_,raw,_,_=open_case(w/tag,tag,src)
        for j in range(1,m+1):
            k=f"{n}-{j}"
            entry=report["cases"][k]
            modes=list(entry["traces"])
            pos=len(rows)%len(modes)
            order=modes[pos:]+modes[:pos]
            row=rows[k]={}
            for mode in order:
                row[mode]=run_one(p,raw,entry["traces"][mode],mode,count)
                assert row[mode]["tokens"]==entry["tokens"][mode]
    return dict(toolSha256=tools(),modelCalls=0,rows=rows,medians=aggregate(rows))
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        stats=measure(Path(folder));save("slot-cost",stats)
        print("PASS",stats["medians"])
