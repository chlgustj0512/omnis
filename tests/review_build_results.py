"""Cost the same approved edit on small, medium and large programs.
The caller function ID is known. Only the program used here has a straight
line between writes. General reaching-definition tests live elsewhere."""
import json
import tempfile
from pathlib import Path
from statistics import median
from test_build_results import (ROOT,OUT,STAGE,FILES,TOOL,EXAMPLE,PRIOR,QUERY,DEST,uid,revision,digest,
                                NAMES,packed,previous,wire,examples)
from test_write_history import fixture,values
from review_build_cases import Counts,SIZES,sample,compare_builds
from history_selection import select_previous,predecessors

MODES=("function","history","open")
def open_view(src,table):
    # Independent control for an already loaded ONS containing this straight
    # block. Invalid on nested writes, unrelated snapshot or ambiguous target.
    body=json.loads(src.read_bytes())
    assert body["revision"]==table["revision"]
    nodes={r["id"]:r for r in body["nodes"]}
    by_id={r["statement"]:r for r in table["matches"]}
    branch,=[n for n in nodes.values() if n["kind"]=="case" and n["attributes"]["pattern"]==["ok"]]
    current={};rows={}
    for child in branch["children"]:
        n=nodes[child["id"]]
        assert n["kind"] in ("const","var","set","return")
        if n["kind"]!="set":continue
        target=n["attributes"]["target"]
        if n["id"] in by_id:
            form,ref=current[target]
            assert form=="ref"
            name=nodes[ref]["attributes"]["name"]
            assert name not in rows
            rows[name]=n["id"]
        current[target]=n["attributes"]["value"]
    assert len(rows)==len(by_id)
    return rows

def one(folder,src,tag,order,mode,old,pos,count):
    folder.mkdir()
    rev=revision(src);exe=old if mode=="function" else TOOL
    events=[];calls=[]
    def invoke(*args):
        rc,raw,err,stats=sample([exe,*args])
        assert not rc and not err,(args,err)
        answer=raw.decode().strip()
        events.append({"args":[exe.name,*[s.name if isinstance(s,Path) else s for s in args]],"reply":answer})
        calls.append(stats)
        return answer
    data=json.loads(invoke("find-reads",src,rev,*QUERY,*DEST,"--history" if mode=="history" else "--writes"))
    assert data["revision"]==rev and len(data["matches"])==3
    if mode=="history":
        options={name:v[0][1].identity for name,v in predecessors(data,rev,"조명").items()}
        selected=select_previous(data,rev,"조명",after=NAMES[pos]).identity
    elif mode=="function":
        # Only for this frozen file, never a parser used for real edits.
        body=invoke("show",src,uid("2",tag),"--lang","ko")
        paths={r["path"]:r["statement"] for r in data["matches"]}
        options={};last=None
        for line in body.splitlines():
            if " 바꾸기 대상:조명 값:" not in line:continue
            path=line.split()[0]
            if path in paths:
                assert last in NAMES and last not in options
                options[last]=paths[path]
            last=line.rsplit("값:",1)[1]
        selected=options[NAMES[pos]]
    else:
        options=open_view(src,data)
        selected=options[NAMES[pos]]
    assert list(options)==[NAMES[p] for p in order]
    index=order.index(pos)
    sid=uid(f"2-3-2-{8+4*index}",tag)
    assert selected==sid==data["matches"][index]["statement"]
    queries=len(events)
    dest=folder/"change.ons";image=folder/"change.obc"
    events.append({"reviewed":sid,"revision":rev,"scope":"statement","value":25})
    args=[src,rev,dest,*QUERY,"기본밝기","int","25","--write","set","--site-id",sid,"--into","조명"]
    stamp=invoke("edit-members",*args)
    proof=json.loads(invoke("verify-members",*args))
    assert proof=={"verified":True,"revision":stamp,"count":1}
    invoke("build",dest,image);invoke("check",image)
    assert json.loads(invoke("run",image))==values(order,pos)
    return {"events":events,"images":[digest(dest),digest(image)],"options":options,"calls":calls,"queries":queries,
            "tokens":count(wire(events)),"query":count(wire(events[:queries])),"edit":count(wire(events[queries+1]["args"])),
            "ms":round(sum(x["ms"] for x in calls),3),"peak":max(x["peakWorkingSet"] for x in calls)}

def main():
    count=Counts()
    report={"toolSha256":{k:digest(STAGE/k) for k in FILES},"prior":digest(PRIOR),"cases":{},"modelCalls":0}
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);old=previous(w)
        for i,n in enumerate(SIZES):
            sub=w/str(n);sub.mkdir()
            order=[(i+j)%3 for j in range(3)]
            tag="show"+str(n)
            src,text=fixture(sub,order,tag,n)
            data={"sha256":digest(src),"revision":revision(src),"package":count(src.read_text(encoding="utf8")),
                  "source":count(text),"order":order}
            for j in range(6):
                modes=MODES[j%3:]+MODES[:j%3]
                if j>=3: modes=modes[::-1]
                rows={k:one(sub/(k+str(j)),src,tag,order,k,old,j%3,count) for k in modes}
                assert len({tuple(r["images"]) for r in rows.values()})==1
                assert len({wire(r["options"]) for r in rows.values()})==1
                for mode,r in rows.items():
                    assert r["events"][r["queries"]:]==rows["history"]["events"][1:]
                    if j>=3: assert r["events"]==data[str(j-3)][mode]["events"]
                data[str(j)]=rows
            data["medians"]={m:{k:median(data[str(j)][m][k] for j in range(6)) for k in ("ms","peak")} for m in MODES}
            assert data["sha256"]==digest(src)
            report["cases"][str(n)]=data
            print(n,data["medians"],flush=True)
        many=w/"clear255.omni";many.write_bytes(examples()["clear255"][0].encode())
        report["builds"]=compare_builds(w,old,EXAMPLE,[many])
    (OUT/"cost.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__":main()
