"""Alternate old/new compilers, then count successful known-ID value change exchanges."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tempfile

from review_fold_file import sample
from review_source_layout import Counts
from source_fixture import fixed_id
from test_build_fields import OUT,PRIOR,previous,EXAMPLE,STAGE,TOOL,EXE,FILES,ROOT,ok,pin,digest

def wire(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"))

def builds(work):
    old=previous(work)
    repeated=work/"반복97.omni"
    repeated.write_bytes("".join(f"{i} function f{i}\n{i}-1 input a type:integer\n{i}-2 output integer\n{i}-3 return a\n"
                                 for i in range(1,98)).encode())
    baseline=OUT/"before-reuse"
    folder=work/"rescan"
    folder.mkdir()
    for name in FILES:
        (folder/name).write_bytes(((baseline if name=="generator.obc" else STAGE)/name).read_bytes())
    check=work/"baseline.obc"
    ok(EXE,"build",baseline/"generator.omni",check)
    assert check.read_bytes()==(folder/"generator.obc").read_bytes()
    binaries={"previous":old,"rescan":folder/FILES[0],"current":TOOL}
    result={}
    for src in (EXAMPLE,repeated,STAGE/"contracts.omni",STAGE/"generator.omni"):
        ref=work/(src.stem+"-seed.obc")
        ok(EXE,"build",src,ref)
        stats=json.loads(ok(TOOL,"build",src,work/(src.stem+"-stats.obc"),"--stats"))
        runs={k:[] for k in binaries}
        order=list(runs)
        for i in range(6):
            if i==3:
                order.reverse()
            for key in order[i%3:]+order[:i%3]:
                dst=work/f"{src.stem}-{key}-{i}.obc"
                rc,reply,err,measurement=sample([binaries[key],"build",src,dst])
                assert rc==0 and not err and json.loads(reply)["bytes"]==ref.stat().st_size,(key,src,err[-260:])
                assert dst.read_bytes()==ref.read_bytes()
                runs[key].append(measurement)
        info={"sourceSha256":digest(src),"sourceBytes":src.stat().st_size,"obcSha256":digest(ref),"stats":stats,
              "samples":runs,"medians":{k:{field:round(median(v[field] for v in series),3)
                    for field in ("ms","peakWorkingSet")} for k,series in runs.items()}}
        result[src.name]=info
        print(src.name,info["medians"],stats,flush=True)
    return result

def session(stage,base,uid,mode,counts):
    # The selected ID and expected literal are supplied by the task. No
    # uncharged lookup to discover an ID inside the transaction.
    stage.mkdir()
    source=stage/"source.ons"
    source.write_bytes(base)
    messages=[]
    times=[]
    def invoke(*args):
        code,stdout,stderr,cost=sample([TOOL,*args])
        assert not code and not stderr,(args,stderr)
        raw=stdout.decode().rstrip("\r\n")
        logical=[a.name if isinstance(a,Path) else a for a in args]
        messages.extend([wire({"tool":"omnis-build","args":logical}),raw])
        times.append(cost)
        return raw
    request="정규 패키지에서 고정 ID "+uid+"의 상숫값이 정수 리터럴 40이면 41로 변경하고 주함수의 결과가 43인지 확인한다."
    messages.append(request)
    flags={"tokens":["--tokens"],"source":[],"fields":["--fields"],"value":["--field","value"]}[mode]
    receipt=json.loads(invoke("locate",source,*flags,uid))
    row,=receipt["statements"]
    assert row["id"]==uid and row["kind"]=="const"
    # This fixed client recognizes just the canonical integer fixture. It
    # must not use a substring in a string or a call argument as evidence.
    if mode=="source":
        assert row["text"]==f'{row["path"]} const @id:"{uid}" name:"기본점수" type:integer value:40'
    elif mode=="tokens":
        t=row["tokens"]
        assert [(x["kind"],x["value"]) for x in t[-3:]]==[("name","value"),("punct",":"),("number","40")]
    else:
        field,=[f for f in row["fields"] if f["key"]=="value"]
        assert field["text"]=="40"
    candidate=stage/"candidate.ons"
    revision=invoke("patch",source,receipt["revision"],candidate,row["id"],"value","41")
    exe=stage/"candidate.obc"
    invoke("build",candidate,exe)
    invoke("check",exe)
    answer=invoke("run",exe)
    assert answer=="43" and source.read_bytes()==base
    first,last=json.loads(base),json.loads(candidate.read_bytes())
    before,after=({n["id"]:n for n in obj["nodes"]} for obj in (first,last))
    assert first["packageId"]==last["packageId"] and first["revision"]==receipt["revision"]
    assert revision==last["revision"] and before.keys()==after.keys()
    assert [k for k in before if before[k]!=after[k]]==[row["id"]]
    assert before[uid]["attributes"]["value"]==["integer","40"]
    assert after[uid]["attributes"]["value"]==["integer","41"]
    before[uid]["attributes"]["value"]=["integer","41"]
    assert before==after
    totals={}
    for body in messages:
        for k,v in counts(body).items():totals[k]=totals.get(k,0)+v
    return {"messages":messages,"tokens":totals,"ms":round(sum(v["ms"] for v in times),3),
            "maxChildPeakWorkingSet":max(v["peakWorkingSet"] for v in times),"candidate":digest(candidate),
            "obc":digest(exe),"revision":revision,"id":row["id"],"outputHex":answer.encode().hex()}

def exchanges(work):
    counts=Counts()
    result={}
    for size in (2,24,97):
        src=work/f"{size}.omni"
        text=EXAMPLE.read_text(encoding="utf8")+"\n"+"".join(
            f"{n} function f{n}\n{n}-1 output integer\n{n}-2 return {n}\n" for n in range(3,size+1))
        src.write_bytes(pin(text,f"field-review-{size}",0,True).encode())
        pkg=src.with_suffix(".ons")
        ok(TOOL,"pack",pkg,src)
        base=pkg.read_bytes()
        assert len([n for n in json.loads(base)["nodes"] if n["kind"]=="function"])==size
        uid=fixed_id(f"field-review-{size}/0/1-2")
        records={"source":[],"tokens":[],"fields":[],"value":[]}
        for k in range(4):
            order=list(records)
            for mode in order[k:]+order[:k]:
                run=session(work/f"{size}-{mode}-{k}",base,uid,mode,counts)
                if records[mode]:
                    assert run.pop("messages")==records[mode][0]["messages"]
                records[mode].append(run)
        flat=[row for group in records.values() for row in group]
        for field in ("candidate","obc","id","revision","outputHex"):
            assert len({row[field] for row in flat})==1
        full,brief=[json.loads(records[m][0]["messages"][2]) for m in ("fields","value")]
        f=full["statements"][0]
        f["fields"]=[v for v in f["fields"] if v["key"]=="value"]
        assert full==brief
        result[size]={"runs":records,"sourceSha256":sha256(base).hexdigest(),
            "packageTokens":counts(base.decode()),"omniTokens":counts(text),
            "summary":{k:{"tokens":runs[0]["tokens"],
                      "lookupResponse":counts(runs[0]["messages"][2]),"patchRequest":counts(runs[0]["messages"][3]),
                      "completed":len(runs),"retries":0,"calls":5,
                      "medianMs":round(median(r["ms"] for r in runs),3),
                      "medianMaxChildWorkingSet":median(r["maxChildPeakWorkingSet"] for r in runs)}
                      for k,runs in records.items()}}
        print(size,result[size]["summary"],flush=True)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=OUT)
    p.add_argument("--edits-only",action="store_true")
    args=p.parse_args()
    out=args.out
    out.mkdir(exist_ok=True,parents=True)
    result={"toolSha256":{n:digest(STAGE/n) for n in FILES},"priorArchive":digest(PRIOR),"rescanImage":digest(OUT/"before-reuse/generator.obc")}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        if not args.edits_only:
            result["builds"]=builds(work)
            (out/"build-cost.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        tasks={"toolSha256":result["toolSha256"],"modelCalls":0,
               "scope":"Provided stable ID; fixed client. Task text, five logical JSON calls with relative filenames and actual stdout bodies. No schema, model or discovery.",
               "cases":exchanges(work)}
        (out/"value-cost.json").write_text(json.dumps(tasks,ensure_ascii=False,indent=2),encoding="utf8")
