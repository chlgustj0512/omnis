"""Same three reviewed edits, including every read through to the return.
Both tools can batch all known statements in one call per frontier.
The optional ID table is a reversible rendering of the native route, not a third timing run.
"""
from pathlib import Path
import json,tempfile
from statistics import median
from time import perf_counter
from test_build_record_results import (ROOT,OUT,LAST,STAGE,FILES,TOOL,SAFE,PRIOR,previous,packed,revision,uid,
                                      digest,wire,wide,programs)
from test_copy_uses import table,expand
from test_write_uses import LABELS,QUERY,FILTER,result
from review_build_paths import Counts,sample,compare_builds,SIZES

DEPTH={3:0,24:2,97:8}
MODES=("steps","copies","table")
def fixture(w,n):
    order=[(i+SIZES.index(n))%3 for i in range(3)]
    depth=DEPTH[n]
    tag=f"chain{n}"
    statements=["출력 목록<정수>","상수 기본시간 값:10","변수 분 종류:정수 값:0"]
    roots={}
    for i in order:
        roots[LABELS[i]]=uid(f"1-{len(statements)+1}",tag)
        statements.append("바꾸기 대상:분 값:준비(기본시간)")
        name="분"
        for j in range(depth):
            temp=f"임시{i}_{j}"
            statements.append(f"상수 {temp} 값:{name}")
            name=temp
        statements.append(f"상수 {LABELS[i]} 값:{name}")
    statements.append("반환 [포장,배달,매장]")
    src="1 함수 주함수\n"+"".join(f"1-{i} {s}\n" for i,s in enumerate(statements,1))
    src+="2 함수 준비\n2-1 입력 시간 종류:정수\n2-2 출력 정수\n2-3 반환 시간\n"
    src+="".join(f"\n{i} 함수 예비{i}\n{i}-1 출력 정수\n{i}-2 반환 {i}\n" for i in range(3,n+1))
    p=packed(w,tag,src)
    return p,src,tag,order,roots

def record(events,calls,count):
    queries=len(events)-6
    return dict(events=events,queries=queries,query=count(wire(events[:queries])),
                edit=count(wire(events[queries+1]["args"])),tokens=count(wire(events)),
                calls=calls,ms=round(sum(r["ms"] for r in calls),3),peak=max(r["peakWorkingSet"] for r in calls))

def one(w,p,n,expected,exe,route,pos,count):
    w.mkdir()
    events=[];calls=[]
    rev=revision(p)
    def invoke(*args):
        rc,raw,err,stats=sample([exe,*args])
        assert not rc and not err,(args,err)
        answer=raw.decode().strip()
        events.append({"args":[exe.name,*[s.name if isinstance(s,Path) else s for s in args]],"reply":answer})
        calls.append(stats)
        return answer
    sequential=route=="steps"
    info=json.loads(invoke("find-reads",p,rev,*QUERY,*FILTER,"--uses" if sequential else "--writes"))
    assert info["revision"]==rev and info["count"]==3
    roots=[r["statement"] for r in info["matches"]]
    assert roots==list(expected.values())
    if sequential:
        keys=("statement","binding","onPath","uses")
        graph=[{k:r[k] for k in keys} for r in info["matches"]]
        batch=graph.copy()
        while batch:
            ids=[u["statement"] for row in batch for u in row["uses"] if u["direct"] and "destination" in u]
            if not ids:break
            reply=json.loads(invoke("uses-of",p,rev,*ids))
            assert reply["revision"]==rev and reply["analysis"]=="possible"
            batch=reply["writes"];graph.extend(batch)
            assert len(graph)<=3*(DEPTH[n]+2)
    else:
        reply=json.loads(invoke("uses-of",p,rev,"--copies",*roots))
        graph=reply["writes"]+reply["copies"]
    # This benchmark requires a unique straight chain and exact read ordinals.
    # A real write still requires the independently approved original ID.
    byid={r["statement"]:r for r in graph}
    assert len(graph)==len(byid)==3*(DEPTH[n]+2)
    choices={}
    for root in roots:
        sid=root
        for _ in range(DEPTH[n]+1):
            edge,=byid[sid]["uses"]
            assert edge["direct"] and edge["kind"]=="const" and edge["statement"]==edge["destination"]
            label=edge["into"];sid=edge["statement"]
        terminal,=byid[sid]["uses"]
        assert terminal["kind"]=="return" and terminal["indices"]==[LABELS.index(label)]
        assert label not in choices
        choices[label]=root
    assert choices==expected
    sid=choices[LABELS[pos]]
    events.append({"reviewed":sid,"revision":rev,"scope":"statement","value":25})
    dest=w/"change.ons";image=w/"change.obc"
    args=[p,rev,dest,*QUERY,"기본시간","int","25","--write","set","--site-id",sid,"--into","분"]
    stamp=invoke("edit-members",*args)
    assert json.loads(invoke("verify-members",*args))=={"verified":True,"revision":stamp,"count":1}
    invoke("build",dest,image);invoke("check",image)
    assert json.loads(invoke("run",image))==result(pos)
    report={route:record(events,calls,count)}
    if not sequential:
        start=perf_counter()
        view=table(reply,rev)
        payload=wire(view)
        assert expand(json.loads(payload),rev)==reply
        roundtrip=round((perf_counter()-start)*1000,4)
        changed=[events[0],dict(args=["copy_table.py",p.name,rev,*roots],reply=payload),*events[2:]]
        projection=record(changed,calls,count)
        for k in ("ms","calls","peak"): del projection[k]
        report["table"]=dict(**projection,pythonRoundTripMs=roundtrip)
    return graph,[digest(dest),digest(image)],report

def main():
    count=Counts()
    report=dict(toolSha256={k:digest(STAGE/k) for k in FILES},prior=digest(PRIOR),cases={},modelCalls=0)
    OUT.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d);old=previous(w)
        for n in SIZES:
            sub=w/str(n);sub.mkdir()
            p,src,tag,order,roots=fixture(sub,n)
            data=dict(sha256=digest(p),revision=revision(p),package=count(p.read_text(encoding="utf8")),
                      source=count(src),order=order,options=roots,depth=DEPTH[n])
            for j in range(6):
                seq=[("steps",old),("copies",TOOL)]
                if j%2:seq.reverse()
                rows={}
                for mode,exe in seq:
                    graph,images,result_rows=one(sub/(mode+str(j)),p,n,roots,exe,mode,j%3,count)
                    if rows: assert graph==rows["graph"] and images==rows["images"]
                    rows.update(result_rows,graph=graph,images=images)
                for k in MODES:
                    assert rows[k]["events"][rows[k]["queries"]:]==rows["copies"]["events"][2:]
                    if j>=3:assert rows[k]["events"]==data[str(j-3)][k]["events"]
                data[str(j)]=rows
            data["medians"]={m:{k:median(data[str(j)][m][k] for j in range(6)) for k in ("ms","peak")} for m in MODES[:2]}
            assert digest(p)==data["sha256"]
            report["cases"][str(n)]=data
            print(n,[data["1"][m]["tokens"] for m in MODES],data["medians"],flush=True)
        report["builds"]=compare_builds(w,old,SAFE,[ROOT/"tests/주문시간.omni"])
        report["wide"]={}
        for n in (129,255,256):
            src=w/f"wide{n}.omni";src.write_bytes(wide(n).encode())
            series={"previous":[],"current":[]}
            for i in range(4):
                for key in list(series)[::1 if i%2==0 else -1]:
                    dst=w/f"{key}{n}-{i}.obc"
                    rc,raw,err,stats=sample([old if key=="previous" else TOOL,"build",src,dst])
                    if key=="previous" and n>129:
                        assert rc==3 and b"E_RESOURCE" in err and not dst.exists()
                        stats["error"]=err.decode().strip()
                    else:
                        assert not rc and not err and dst.exists()
                        stats["image"]=digest(dst)
                    series[key].append(stats)
            report["wide"][str(n)]={"sha256":digest(src),"samples":series}
    (OUT/"cost.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")

if __name__=="__main__":main()
