"""Compare identical reviewed edits. Separate source identity, selection and command costs."""
from pathlib import Path
from statistics import median
import json
import tempfile
from test_build_paths import (ROOT,OUT,TOOL,STAGE,FILES,EXAMPLE,QUERY,DEST,PRIOR,START,NAMES,POSITIONS,
                              revision,previous,digest,ident,packed)
from review_build_types import Counts,wire,sample,compare_builds
from write_selection import review,menu,_rows

SIZES=(3,24,97)
MODES=("prior","writes","pinned")
def fixture(work,n):
    tag="turn"+str(n)
    source=EXAMPLE.read_text(encoding="utf8")
    if n==24:
        source=source.replace("참일때","tmp").replace("거짓일때","참일때").replace("tmp","거짓일때")
        source=source.replace("설정(피격값)","temp").replace("설정(통과값)","설정(피격값)").replace("temp","설정(통과값)")
    source+="".join(f"\n{i} 함수 예비{i}\n{i}-1 출력 정수\n{i}-2 반환 {i}\n" for i in range(4,n+1))
    p=packed(work,tag,source)
    assert sum(x["kind"]=="function" for x in json.loads(p.read_bytes())["nodes"])==n
    return p,tag

def health(pos):
    values=[row.copy() for row in START]
    if pos==0: values[0][0]=values[1][0]=25
    if pos==1: values[0][1]=25
    if pos==2: values[1][1]=25
    if pos==3: values[0][2:]=values[1][2:]=[25,25]
    return values

def one(folder,src,tag,mode,old,pos,counts):
    folder.mkdir()
    rev=revision(src)
    exe=old if mode=="prior" else TOOL
    events=[];calls=[]
    def invoke(*args):
        rc,raw,err,stats=sample([exe,*args])
        assert not rc and not err,(args,err)
        answer=raw.decode().strip()
        events.append({"args":[exe.name,*[s.name if isinstance(s,Path) else s for s in args]],"reply":answer})
        calls.append(stats)
        return answer
    full=mode!="prior"
    info=json.loads(invoke("find-reads",src,rev,*QUERY,*DEST,"--writes" if full else "--list"))
    assert info["revision"]==rev and info["count"]==4
    rows=info["matches"]
    assert sorted(x["from"] for x in rows)==sorted(NAMES)
    idx=next(i for i,x in enumerate(rows) if x["from"]==NAMES[pos])
    sid=ident(POSITIONS[idx],tag)
    if full:
        assert rows[idx]["statement"]==sid and rows[idx]["inLoop"]==(pos==3)
        op="members"
        fields=[*QUERY,NAMES[pos],"int","25","--write","set" if pos else "init","--site-id",sid,*DEST]
        if mode=="pinned":
            # Same menu and review as writes. Reuse the known statement ID
            # but request its read ordinal explicitly. No guesses by spelling.
            op="reads"
            q=json.loads(invoke("find-reads",src,rev,*QUERY,*DEST,"--site-id",sid))
            assert q["statement"]==sid and q["from"]==NAMES[pos] and q["status"]=="unique"
            fields=[sid,str(q["index"]),q["old"],"int","25"]
    else:
        op="reads"
        q=json.loads(invoke("find-reads",src,rev,*QUERY,*DEST,"--choice",str(idx)))
        assert q["statement"]==sid and q["from"]==NAMES[pos] and q["status"]=="selected"
        fields=[sid,str(q["index"]),q["old"],"int","25"]
    dest=folder/"change.ons";image=folder/"change.obc"
    args=[src,rev,dest,*fields]
    stamp=invoke("edit-"+op,*args)
    proof=json.loads(invoke("verify-"+op,*args))
    assert proof=={"verified":True,"revision":stamp,"count":1}
    invoke("build",dest,image);invoke("check",image)
    assert json.loads(invoke("run",image))==health(pos)
    events.insert(1,{"reviewed":sid,"revision":rev,"scope":"statement","value":25})
    return {"events":events,"images":[digest(dest),digest(image)],"choice":idx,"calls":calls,
            "tokens":counts(wire(events)),"ms":round(sum(x["ms"] for x in calls),3),
            "peak":max(x["peakWorkingSet"] for x in calls)}

def summarize(rows):
    return {key:{"tokens":items[0]["tokens"],"calls":len(items[0]["calls"]),
                 "medianMs":median(r["ms"] for r in items),"medianPeak":median(r["peak"] for r in items)}
            for key,items in rows.items()}

def guards(src,tag,case):
    rev=revision(src)
    seen=[]
    for pos in range(4):
        run=case[str(pos)]["writes"]
        def ask(items,schema):
            assert schema["properties"]["move"]["enum"]==["0","1","2","3","보류"]
            assert items==menu(_rows(json.loads(run["events"][0]["reply"]),rev,"체력"))
            items[0]["번호"]="2"
            return wire({"move":str(run["choice"])})
        test=review(TOOL,src,rev,*QUERY,into="체력",value=25,scope="statement",ask=ask)
        sid=ident(POSITIONS[run["choice"]],tag)
        assert test.selected.identity==sid and test.selected.in_loop==(pos==3)
        for k,r,s,scope in (("stale","0"*64,sid,"statement"),("wrong",rev,ident("2-1",tag),"statement"),
                            ("iteration",rev,sid,"iteration"),("unknown",rev,sid,"unknown")):
            try: test.confirmed(revision=r,statement=s,scope=scope)
            except ValueError: seen.append(k)
            else: raise AssertionError(k)
        proposal=test.confirmed(revision=rev,statement=sid,scope="statement")
        args=proposal.arguments(src.parent/"change.ons")
        assert [a.name if isinstance(a,Path) else a for a in args]==run["events"][2]["args"][2:]
    assert review(TOOL,src,rev,*QUERY,into="체력",value=25,scope="statement",ask=lambda *_:'{"move":"보류"}') is None
    return seen

def main():
    counts=Counts()
    report={"toolSha256":{k:digest(STAGE/k) for k in FILES},"prior":digest(PRIOR),"cases":{},"modelCalls":0}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        folder=Path(d);old=previous(folder)
        for n in SIZES:
            sub=folder/str(n);sub.mkdir()
            src,tag=fixture(sub,n)
            data={"sha256":digest(src),"revision":revision(src),"raw":counts(src.read_text(encoding="utf8"))}
            groups={k:[] for k in MODES}
            for i in range(4):
                rows={}
                for mode in MODES[i%3:]+MODES[:i%3]:
                    rows[mode]=one(sub/(mode+str(i)),src,tag,mode,old,i,counts)
                assert rows["prior"]["images"]==rows["writes"]["images"]==rows["pinned"]["images"]
                data[str(i)]=rows
            data["guards"]=guards(src,tag,data)
            for j in range(6):
                for mode in MODES[j%3:]+MODES[:j%3]:
                    r=one(sub/(mode+"-sample"+str(j)),src,tag,mode,old,1,counts)
                    assert r.pop("events")==data["1"][mode]["events"] and r["images"]==data["1"][mode]["images"]
                    groups[mode].append(r)
            assert data["sha256"]==digest(src)
            data["samples"]=groups
            data["summary"]=summarize(groups)
            report["cases"][str(n)]=data
            print(n,data["summary"],flush=True)
        report["builds"]=compare_builds(folder,old,EXAMPLE)
    (OUT/"cost.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
