"""Paired compiler and verified edit benchmarks on local generated inputs."""
from itertools import permutations
import json
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter
from test_build_space import (ROOT,OUT,FILES,STAGE,TOOL,PRIOR,EXAMPLE,EXE,FIRST,
                              ok,digest,key,previous,packed,request,revision)
from review_build_types import Counts,sample,wire

def collisions(size):
    return (f"1 function main\n1-1 output integer\n1-2 return Z{size}::f()\n"+
            "".join(f"{i+1} function f module:Z{i} visibility:public\n{i+1}-1 output integer\n{i+1}-2 return {i}\n"
                    for i in range(1,size+1)))
def compilers(root,bins):
    order=list(permutations(bins))
    results={}
    files=[EXAMPLE,STAGE/"contracts.omni",STAGE/"generator.omni"]
    for n in (97,512,1364):
        p=root/f"scopes{n}.omni";p.write_bytes(collisions(n).encode());files.append(p)
    for src in files:
        reference=root/(src.name+".ref.obc")
        ok(EXE,"build",src,reference)
        if src.stem.startswith("scopes"):
            assert int(ok(EXE,"run",reference))==int(src.stem[6:])
        row={"sha256":digest(src),"image":digest(reference),"bytes":reference.stat().st_size,
             "samples":{k:[] for k in bins},"counters":{},"medians":{},"orders":order}
        for i,keys in enumerate(order):
            for label in keys:
                dest=root/(src.name+label+str(i)+".obc")
                rc,reply,err,stats=sample([bins[label],"build",src,dest,"--stats"])
                assert not rc and not err and digest(dest)==row["image"],(label,src,err)
                meta=json.loads(reply)
                assert row["counters"].setdefault(label,meta)==meta
                row["samples"][label].append(stats)
        for label,items in row["samples"].items():
            row["medians"][label]={k:round(median(x[k] for x in items),3) for k in ("ms","peakWorkingSet")}
        results[src.name]=row
        print(src.name,row["medians"],flush=True)
    return results

def fixture(root,size):
    src=EXAMPLE.read_text(encoding="utf8")
    src+="".join(f"\n{i+2} 함수 계산 모듈:예시{i} 범위:공개\n{i+2}-1 출력 정수\n{i+2}-2 반환 {i}\n" for i in range(4,size+1))
    tag="scores"+str(size)
    pkg=packed(root,tag,src)
    assert sum(n["kind"]=="function" for n in json.loads(pkg.read_bytes())["nodes"])==size
    return tag,pkg

def trial(root,tag,pkg,style,exe,c):
    root.mkdir()
    rev=revision(pkg); snapshot=digest(pkg)
    full=request(tag,False)
    site,_,old,_,_,_,_,_,_,new=full
    dest=root/"candidate.ons"
    events=[{"base":rev,"site":site,"from":old,"changes":[[0,"int","70"],[1,"ref",new]],"probe":[new,"50"]}]
    calls=[]
    def invoke(*args):
        rc,text,err,stats=sample([exe,*args])
        assert not rc and not err,(style,args,err)
        reply=text.decode().strip()
        events.append({"args":[exe.name,*[a.name if isinstance(a,Path) else a for a in args]],"reply":reply})
        calls.append(stats)
        return reply
    begin=perf_counter()
    if style=="prior":
        # Same starting ordinals: first redirect the higher read, then remove
        # the lower one. No expensive re-discovery is charged to the old tool.
        middle=root/"first.ons"
        r=invoke("replace-ref",pkg,rev,middle,site,"1",old,new)
        assert json.loads(invoke("verify-read",pkg,rev,middle,site,"1",old,"ref",new))=={"verified":"ref","revision":r}
        final=invoke("replace-read-int",middle,r,dest,site,"0",old,"70")
        assert json.loads(invoke("verify-read",middle,r,dest,site,"0",old,"int","70"))=={"verified":"int","revision":final}
    else:
        req=request(tag,style=="short")
        final=invoke("edit-reads",pkg,rev,dest,*req)
        assert json.loads(invoke("verify-reads",pkg,rev,dest,*req))=={"verified":True,"count":2,"revision":final}
    edit_ms=round((perf_counter()-begin)*1000,3)
    edit_end=len(events)
    after=root/"later.ons"
    invoke("patch",dest,final,after,new,"value","50")
    outputs=[]
    for source,value in [(dest,70),(after,50)]:
        img=source.with_suffix(".obc")
        invoke("build",source,img);invoke("check",img)
        actual=json.loads(invoke("run",img))
        assert actual==[70,value,105]
        outputs.append([digest(source),digest(img)])
    total=round((perf_counter()-begin)*1000,3)
    assert digest(pkg)==snapshot
    events.append({"verified":True,"revision":final})
    return {"events":events,"calls":calls,"ms":total,"editMs":edit_ms,"tokens":c(wire(events)),
            "editTokens":c(wire(events[1:edit_end])),"files":outputs,"peak":max(x["peakWorkingSet"] for x in calls)}

def single(root,pkg,tag,bins):
    base=revision(pkg); changed=root/"one.ons"
    stmt,index,old,mode,value,*_=request(tag)
    r=ok(TOOL,"replace-read-int",pkg,base,changed,stmt,index,old,value).decode().strip()
    results={k:[] for k in bins}
    for i in range(4):
        for k in (bins if not i%2 else reversed(bins)):
            rc,reply,err,cost=sample([bins[k],"verify-read",pkg,base,changed,stmt,index,old,mode,value])
            assert not rc and not err and json.loads(reply)=={"verified":"int","revision":r}
            results[k].append(cost)
    return results

def summarize(rows):
    return {key:{**{k:round(median(v[k] for v in runs),3) for k in ("ms","editMs","peak")},
                 "calls":len(runs[0]["calls"]),"tokens":runs[0]["tokens"],"editTokens":runs[0]["editTokens"]}
            for key,runs in rows.items()}
def main():
    c=Counts()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        root=Path(d)
        before=previous(root)
        result={"toolSha256":{n:digest(STAGE/n) for n in FILES},"firstSha256":{n:digest(FIRST/n) for n in FILES},
                "prior":digest(PRIOR),"modelCalls":0,"retries":0,"sizes":{}}
        result["compilers"]=compilers(root,{"prior":before,"initial":FIRST/FILES[0],"current":TOOL})
        for size in (3,24,97):
            folder=root/str(size);folder.mkdir()
            tag,pkg=fixture(folder,size)
            rows={k:[] for k in ("prior","full","short")}
            data={"package":digest(pkg),"raw":c(pkg.read_text(encoding="utf8")),
                  "single":single(folder,pkg,tag,{"prior":before,"current":TOOL})}
            for i in range(3):
                order=list(rows)[i:]+list(rows)[:i]
                for label in order:
                    row=trial(folder/(label+str(i)),tag,pkg,label,before if label=="prior" else TOOL,c)
                    if rows[label]: assert row.pop("events")==rows[label][0]["events"]
                    rows[label].append(row)
            assert len({wire(v["files"]) for runs in rows.values() for v in runs})==1
            assert rows["full"][0]["events"][3:]==rows["short"][0]["events"][3:]
            result["sizes"][size]={**data,"runs":rows,"summary":summarize(rows)}
            print(size,summarize(rows),flush=True)
        (OUT/"cost.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
