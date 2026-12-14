"""Same reads and edits in both modes: task, commands, replies, outcome and verification."""
import json
from pathlib import Path
import shutil
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from review_build_types import sample, Counts, wire
from test_build_impact import OUT, STAGE, ROOT, TOOL, FILES, EXAMPLE, digest, fixed_id, packed, ok
from test_build_annotations import EXE

def logical_files(args):
    return [p.name if isinstance(p,Path) else p for p in args]

def task(pkg,work,size,mode,choice,counts):
    work.mkdir()
    source=pkg.read_bytes()
    base=json.loads(source)
    revision=base["revision"]
    label=lambda pos:fixed_id(f"scope{size}/0/{pos}")
    expected=label("3-2")
    request={"statement":label("3-5"),"index":1,"old":expected,"exactReadCount":4 if choice=="stop" else 3,
             "mode":"all" if choice=="price" else "one","new":"8000" if choice=="price" else label("3-3")}
    events=[request]
    timings=[]
    def invoke(*args):
        code,reply,err,stats=sample([TOOL,*args])
        assert code==0 and not err,(args,err)
        timings.append(stats)
        actual=reply.decode().strip()
        events.append({"args":logical_files([TOOL,*args]),"reply":actual})
        return actual
    start=perf_counter()
    info=json.loads(invoke("impact",pkg,revision,request["statement"],"--read","1",*(["--summary"] if mode=="brief" else [])))
    value=info["read"]
    decl=value["declaration"]
    direct=decl["directCount"] if mode=="brief" else len(decl["directUses"])
    roots=decl["rootCount"] if mode=="brief" else len(decl["affectedRoots"])
    assert (value["readsHere"],value["readsTotal"],direct,roots)==(2,3,2,size)
    assert info["revision"]==revision and decl["selected"]["id"]==expected
    assert value["index"]==request["index"] and info["selected"]["id"]==request["statement"]
    receipt={"direct":direct,"roots":roots,"reads":value["readsTotal"],"here":value["readsHere"]}
    dest=work/"candidate.ons"
    img=work/"candidate.obc"
    if value["readsTotal"]!=request["exactReadCount"]:
        assert choice=="stop" and not dest.exists() and not img.exists()
        receipt["verified"]="stopped"
    else:
        records={n["id"]:n for n in base["nodes"]}
        if request["mode"]=="one":
            new=invoke("replace-ref",pkg,revision,dest,request["statement"],"1",expected,request["new"])
            records[request["statement"]]["attributes"]["value"][2][1]=["ref",label("3-3")]
            wanted=[10000,8000,10000]
        else:
            new=invoke("patch",pkg,revision,dest,expected,"value",request["new"])
            records[expected]["attributes"]["value"]=["integer","8000"]
            wanted=[8000]*3
        base["revision"]=new
        assert revision!=new and json.loads(dest.read_bytes())==base
        invoke("build",dest,img)
        invoke("check",img)
        assert json.loads(invoke("run",img))==wanted
        receipt["verified"]="edited"
    assert pkg.read_bytes()==source
    elapsed=(perf_counter()-start)*1000
    events.append(receipt)
    return {"events":events,"tokens":counts(wire(events)),"lookup":counts(wire(events[1])),
            "change":counts(wire(events[2]["args"])) if dest.exists() else None,
            "candidate":digest(dest) if dest.exists() else None,"obc":digest(img) if img.exists() else None,
            "ms":round(elapsed,3),"calls":timings}

def totals(rows):
    return {"attempts":len(rows),"edited":sum(bool(r["obc"]) for r in rows),"retries":0,
            "tokens":{key:round(sum(r["tokens"][key] for r in rows)/len(rows),2) for key in rows[0]["tokens"]},
            "medianMs":round(median(r["ms"] for r in rows),3),
            "maxChildPeak":max(item["peakWorkingSet"] for r in rows for item in r["calls"])}

def benchmark(root,counts):
    data={}
    text=EXAMPLE.read_text(encoding="utf8").split("\n4 함수")[0]
    for size in (3,24,97):
        fixture=text+"".join(f"\n{i} 함수 판매{i}\n{i}-1 출력 목록<정수>\n{i}-2 반환 입장권()\n" for i in range(4,size+1))
        parent=root/str(size)
        parent.mkdir()
        pkg=packed(parent,f"scope{size}",fixture)
        cases={}
        for i,choice in enumerate(("one","price","stop")):
            variants={"full":[],"brief":[]}
            for j in range(3):
                for mode in (variants if (i+j)%2==0 else reversed(variants)):
                    row=task(pkg,parent/f"{choice}-{mode}-{j}",size,mode,choice,counts)
                    samples=variants[mode]
                    if samples:
                        assert row.pop("events")==samples[0]["events"]
                    samples.append(row)
            for k in ("candidate","obc","change"):
                assert len({wire(r[k]) for v in variants.values() for r in v})==1
            first,second=(v[0]["events"] for v in variants.values())
            assert first[0]==second[0] and first[2:]==second[2:]
            cases[choice]=variants
        rows={m:totals([r for v in cases.values() for r in v[m]]) for m in ("full","brief")}
        print(size,rows,flush=True)
        data[str(size)]={"source":digest(pkg),"packageTokens":counts(pkg.read_text(encoding="utf8")),
                         "summary":rows,"cases":cases}
    return data

def scale(work):
    before=work/"before"
    before.mkdir()
    for name in FILES:
        shutil.copyfile((OUT/"before-pages" if name=="contracts.obc" else STAGE)/name,before/name)
    result={}
    for size in (97,512,1365):
        text="".join(f"{i} function f{i}\n{i}-1 output integer\n{i}-2 return "+(f"f{i-1}()" if i>1 else "1")+"\n" for i in range(1,size+1))
        p=packed(work,"chain"+str(size),text)
        u=fixed_id(f"chain{size}/0/1")
        rev=json.loads(p.read_bytes())["revision"]
        oracle=json.loads(ok(EXE,"impact",p,u))
        assert len(oracle["affectedRoots"])==size
        runs={"before":[],"pages":[]}
        for i in range(4):
            for key in (runs if i%2==0 else reversed(runs)):
                code,stdout,stderr,cost=sample([before/FILES[0] if key=="before" else TOOL,"impact",p,rev,u,"--summary"])
                if code:
                    assert key=="before" and b"E_RESOURCE" in stderr and not stdout,stderr
                    cost["error"]=stderr.decode().strip()
                else:
                    answer=json.loads(stdout)
                    assert not stderr and answer["rootCount"]==size and answer["directCount"]==1
                cost["returncode"]=code
                runs[key].append(cost)
        for key,items in runs.items():
            assert len({r["returncode"] for r in items})==1
        summary={k:{"completed":sum(not x["returncode"] for x in items),
                    "medianMs":round(median(x["ms"] for x in items),3),
                    "peak":max(x["peakWorkingSet"] for x in items)} for k,items in runs.items()}
        result[str(size)]={"source":digest(p),"runs":runs,"summary":summary}
        print("chain",size,summary,flush=True)
    return result

if __name__=="__main__":
    with TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        compared=benchmark(work,Counts())
        chain=scale(work)
        result={"toolSha256":{n:digest(STAGE/n) for n in FILES},"before":digest(OUT/"before-pages/contracts.obc"),
                "beforeSource":digest(OUT/"before-pages/contracts.omni"),"modelCalls":0,"scopes":compared,"chains":chain}
        (OUT/"cost.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
