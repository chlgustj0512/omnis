"""Measure fixed correct edits and exact events, with a pinned-target control."""
import json
from pathlib import Path
from statistics import median
import tempfile
from test_build_collections import (ROOT,OUT,STAGE,FILES,TOOL,EXAMPLE,SAFE,PRIOR,previous,
                                    packed,uid,revision,wire,digest)
from test_write_uses import source,result,LABELS,QUERY,FILTER,destinations
from review_build_paths import Counts,sample,compare_builds,SIZES

MODES=("function","uses","pinned")
def fixture(w,n):
    order=[(SIZES.index(n)+i)%3 for i in range(3)]
    tag=f"orders{n}"
    text=source(order,n)
    return packed(w,tag,text),text,tag,order

def one(w,p,tag,order,mode,old,pos,count):
    w.mkdir()
    rev=revision(p)
    exe=old if mode=="function" else TOOL
    events=[];calls=[]
    def invoke(*args):
        rc,raw,err,stats=sample([exe,*args])
        assert not rc and not err,(args,err)
        answer=raw.decode().strip()
        events.append({"args":[exe.name,*[s.name if isinstance(s,Path) else s for s in args]],"reply":answer})
        calls.append(stats)
        return answer
    ix=order.index(pos)
    sid=uid(f"1-{4+ix*2}",tag)
    sink=uid(f"1-{5+ix*2}",tag)
    if mode=="pinned":
        # The caller already has a reviewed stable ID. Check its only reader.
        info=json.loads(invoke("uses-of",p,rev,sid))
        row,=info["writes"]
        use,=row["uses"]
        assert row["statement"]==sid and row["onPath"] and use["direct"] and use["destination"]==sink
        options={use["into"]:sid}
    else:
        info=json.loads(invoke("find-reads",p,rev,*QUERY,*FILTER,"--uses" if mode=="uses" else "--writes"))
        if mode=="function":
            text=invoke("show",p,uid("1",tag),"--lang","ko")
            # Only on this fixture. Independent oracle for immediate captures.
            rows={r["path"]:r["statement"] for r in info["matches"]}
            lines=text.splitlines()
            options={}
            for j,line in enumerate(lines):
                if line.split()[0] in rows:
                    words=lines[j+1].split()
                    assert words[1]=="상수" and words[-1]=="값:분",words
                    options[words[2].removeprefix('이름:').strip('"')]=rows[line.split()[0]]
        else:
            options={name:v[1].identity for name,v in destinations(info,rev,"분",p.read_bytes()).items()}
        assert list(options)==[LABELS[i] for i in order]
    assert info["revision"]==rev and options[LABELS[pos]]==sid
    queries=len(events)
    events.append({"reviewed":sid,"revision":rev,"scope":"statement","value":25})
    dest=w/"change.ons";image=w/"change.obc"
    args=[p,rev,dest,*QUERY,"기본시간","int","25","--write","set","--site-id",sid,"--into","분"]
    stamp=invoke("edit-members",*args)
    proof=json.loads(invoke("verify-members",*args))
    assert proof=={"verified":True,"revision":stamp,"count":1}
    invoke("build",dest,image);invoke("check",image)
    assert json.loads(invoke("run",image))==result(pos)
    return {"events":events,"images":[digest(dest),digest(image)],"options":options,"calls":calls,"queries":queries,
            "tokens":count(wire(events)),"query":count(wire(events[:queries])),"edit":count(wire(events[queries+1]["args"])),
            "ms":round(sum(x["ms"] for x in calls),3),"peak":max(x["peakWorkingSet"] for x in calls)}

def main():
    count=Counts()
    report={"toolSha256":{k:digest(STAGE/k) for k in FILES},"prior":digest(PRIOR),"cases":{},"modelCalls":0}
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);old=previous(w)
        for n in SIZES:
            sub=w/str(n);sub.mkdir()
            p,text,tag,order=fixture(sub,n)
            data={"sha256":digest(p),"revision":revision(p),"package":count(p.read_text(encoding="utf8")),
                  "source":count(text),"order":order}
            for j in range(6):
                modes=MODES[j%3:]+MODES[:j%3]
                if j>=3: modes=modes[::-1]
                rows={k:one(sub/(k+str(j)),p,tag,order,k,old,j%3,count) for k in modes}
                assert len({tuple(r["images"]) for r in rows.values()})==1
                assert rows["function"]["options"]==rows["uses"]["options"]
                for mode,r in rows.items():
                    assert r["events"][r["queries"]:]==rows["uses"]["events"][1:]
                    if j>=3: assert r["events"]==data[str(j-3)][mode]["events"]
                data[str(j)]=rows
            data["medians"]={m:{k:median(data[str(j)][m][k] for j in range(6)) for k in ("ms","peak")} for m in MODES}
            assert data["sha256"]==digest(p)
            report["cases"][str(n)]=data
            print(n,data["medians"],flush=True)
        report["builds"]=compare_builds(w,old,EXAMPLE,[SAFE])
    (OUT/"cost.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__":main()
