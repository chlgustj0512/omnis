"""Compare discovery plus the same two edits, independent replay, and settings probe."""
from itertools import chain
import json
from pathlib import Path
from statistics import median
from time import perf_counter
import tempfile
from test_build_members import (OUT,ROOT,STAGE,TOOL,FILES,EXAMPLE,POINTS,BONUS,FINAL,PRIOR,
                                ok,previous,change,uid,digest,revision)
from review_build_types import Counts,wire,sample,compare_builds
from trial_member_choices import fixture,ORDERS

def wide(parent,n):
    # No giant expression or copied record. Many declarations, sparse updates.
    p=parent/f"fields{n}.omni"
    text=("1 function main\n1-1 output integer\n1-2 const x value:3\n"+
          "".join(f"1-{i+3} const r{i} value:R(k{n}:x)\n" for i in range(96))+
          f"1-99 return r95.k{n}\n2 record R\n"+
          "".join(f"2-{i} field k{i} type:option<integer>\n" for i in range(1,n))+
          f"2-{n} field k{n} type:integer\n")
    p.write_bytes(text.encode())
    return p

def baseline(path,stamp,invoke):
    # Trusted *fixture-only* client. Resolves from canonical edges in memory,
    # never forwards the file. One shared checked read-refs suffices.
    doc=json.loads(path.read_bytes())
    assert doc["revision"]==stamp
    by_id={n["id"]:n for n in doc["nodes"]}
    def attr(node): return node["attributes"]
    caller,=[v for v in by_id.values() if v["kind"]=="function" and attr(v)["name"]=="주함수"]
    site,=[by_id[r["id"]] for r in caller["children"] if by_id[r["id"]]["kind"]=="return"]
    record=[]; slots={}
    def collect(expr):
        tag=expr[0]
        if tag=="list":
            for elem in expr[2]: collect(elem)
        elif tag in ("record","call"):
            owner=attr(by_id[expr[1]])
            for key,value in expr[2]:
                part=attr(by_id[key])
                if value[0]=="ref" and owner["module"]=="결승":
                    k=(owner["name"],part["name"])
                    assert k not in slots
                    slots[k]=len(record)
                collect(value)
        else:
            assert tag=="ref"
            record.append(expr[1])
    collect(attr(site)["value"])
    report=json.loads(invoke("read-refs",path,site["id"]))
    assert report["revision"]==stamp and record==[x["target"]["id"] for x in report["reads"]]
    answers=[]
    for key in (POINTS,BONUS):
        index=slots[key[2:]]
        item=report["reads"][index]
        answers.append({"status":"unique","count":1,"index":index,"statement":site["id"],"old":record[index],
                        "from":item["target"]["name"],"type":item["type"]})
    return answers

def trial(work,pkg,tag,n,style,exe,c):
    work.mkdir()
    stamp=revision(pkg);snapshot=digest(pkg)
    calls=[]
    events=[{"base":stamp,"caller":"주함수","targets":[["결승","field","기록","점수",90],["결승","input","집계","가산",7]],
             "probe":[[uid("1-2",tag),80],[uid("1-3",tag),3]]}]
    def invoke(*args):
        rc,out,err,stats=sample([exe,*args])
        assert not rc and not err,(args,err)
        reply=out.decode().strip()
        events.append({"args":[exe.name,*[a.name if isinstance(a,Path) else a for a in args]],"reply":reply})
        calls.append(stats)
        return reply
    t=perf_counter()
    if style=="prior":
        answers=baseline(pkg,stamp,invoke)
    elif style=="separate":
        answers=[json.loads(invoke("find-reads",pkg,stamp,*q,*FINAL)) for q in (POINTS,BONUS)]
        for ans in answers: assert ans.pop("revision")==stamp
    else:
        report=json.loads(invoke("find-reads",pkg,stamp,*POINTS,*FINAL,"--and",*BONUS,*FINAL))
        assert report["revision"]==stamp
        answers=report["queries"]
    end=len(events)
    query_ms=round(1000*(perf_counter()-t),3)
    assert [x["from"] for x in answers]==["기본","추가"]
    assert all(x["statement"]==uid("1-4",tag) and x["type"]=="integer" and x["count"]==1 for x in answers)
    dest=work/"edit.ons";later=work/"probe.ons"
    edits=list(chain(change(answers[0],90),change(answers[1],7)))
    edits[5]="="
    request=[pkg,stamp,dest,*edits]
    new=invoke("edit-reads",*request)
    assert json.loads(invoke("verify-reads",*request))=={"revision":new,"count":2,"verified":True}
    invoke("patch",dest,new,later,uid("1-2",tag),"value","80",uid("1-3",tag),"value","3")
    outputs=[]
    for path,x in ((dest,100),(later,80)):
        image=path.with_suffix(".obc")
        invoke("build",path,image);invoke("check",image)
        actual=json.loads(invoke("run",image))
        assert actual==[97 if k==2 else x for k in ORDERS[n]]
        outputs.append([digest(path),digest(image)])
    total=round(1000*(perf_counter()-t),3)
    assert digest(pkg)==snapshot
    events.append({"verified":True,"revision":new})
    return {"events":events,"answers":answers,"calls":calls,"ms":total,"queryMs":query_ms,
            "peak":max(x["peakWorkingSet"] for x in calls),"tokens":c(wire(events)),
            "discovery":c(wire(events[1:end])),"outputs":outputs}

def summarize(rows):
    return {k:{**{key:round(median(x[key] for x in group),3) for key in ("ms","peak","queryMs")},
               "calls":len(group[0]["calls"]),"tokens":group[0]["tokens"],"discovery":group[0]["discovery"]}
            for k,group in rows.items()}

def main():
    c=Counts()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        work=Path(folder)
        old=previous(work)
        report={"toolSha256":{n:digest(STAGE/n) for n in FILES},"prior":digest(PRIOR),"modelCalls":0,"retries":0,"sizes":{}}
        wide_cases=[wide(work,i) for i in (16,128,512)]
        for source in wide_cases:
            img=source.with_suffix(".obc")
            ok(TOOL,"build",source,img)
            assert int(ok(TOOL,"run",img))==3
        report["builds"]=compare_builds(work,old,EXAMPLE,wide_cases)
        for n in ORDERS:
            group=work/str(n);group.mkdir()
            pkg,tag=fixture(group,n)
            rows={name:[] for name in ("prior","separate","batch")}
            for i in range(3):
                for style in list(rows)[i:]+list(rows)[:i]:
                    exe=old if style=="prior" else TOOL
                    r=trial(group/(style+str(i)),pkg,tag,n,style,exe,c)
                    if rows[style]: assert r.pop("events")==rows[style][0]["events"]
                    rows[style].append(r)
            for key in ("outputs","answers"):
                assert all(x[key]==rows["prior"][0][key] for group in rows.values() for x in group)
            data={"sha256":digest(pkg),"raw":c(pkg.read_text(encoding="utf8")),"runs":rows,"summary":summarize(rows)}
            print(n,data["summary"],flush=True)
            report["sizes"][n]=data
        (OUT/"cost.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__": main()
