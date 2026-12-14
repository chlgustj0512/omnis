"""Replay task budgets across source, ONS, OBC and cached IR, including the old divergence."""
import argparse
import json
from pathlib import Path
import tempfile
import zipfile
from source_fixture import pin
from test_files import ROOT, digest, fn, proc


def source(kind,cap):
    fields="1 record pair\n1-1 field x type:integer\n1-2 field y type:integer\n"
    if kind=="option":
        fields=""
        work=["const opt value:option<integer>.some(4)","return ok(7)"]
    else:
        work=["const original value:pair(y:4,x:3)","const changed value:record.copy(original,y:7)",
              "const items value:list<integer>.of(original.x,changed.y)",
              "return ok(changed.y)"]
    outer=fn(9,"main",[],"result<result<integer,task_reason<text>>,task.start_error>",[
        f"const g value:propagate(task.scope(body(),{cap}))","return ok(task.wait(g))"])
    return pin(fields+fn(2,"body",[],"result<integer,text>",work)+outer,"task-fuel/"+kind,0,True)


def run(exe,reference):
    cases={}
    good="성공(성공(7))"; stopped="성공(실패(작업중단(자원중단)))"
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        tmp=Path(folder)
        if reference:
            old=tmp/"old.exe"
            with zipfile.ZipFile(ROOT/"output/seed-0.23-dev-files/development.zip") as z:
                old.write_bytes(z.read("build/omnis.exe"))
        for kind,upper in (("option",16),("collection",37)):
            samples=[]
            for cap in range(upper+1):
                stem=tmp/(kind+str(cap))
                raw,pkg,img=[stem.with_suffix(s) for s in (".omni",".ons",".obc")]
                raw.write_text(source(kind,cap),encoding="utf8",newline="\n")
                proc(exe,"pack",pkg,raw)
                proc(exe,"build",pkg,img)
                traces=[[json.loads(s) for s in proc(exe,"trace-tasks",f).stdout.splitlines()] for f in (raw,pkg,img)]
                assert traces[0]==traces[1]==traces[2],(kind,cap,traces)
                result=traces[0][-1]["value"]
                assert result in (good,stopped) and proc(exe,"run-ir",raw).stdout.strip()==result
                row={"budget":cap,"value":result,"turns":traces[0][-1]["turns"]}
                if reference and kind=="option" and cap in (11,12,13,14):
                    older=tmp/(stem.name+"-old.obc")
                    proc(old,"build",pkg,older)
                    assert older.read_bytes()==img.read_bytes()
                    ls=proc(old,"run",raw).stdout.strip()
                    ob=proc(old,"run",older).stdout.strip()
                    assert ob==result and (ls!=ob)==(cap in (12,13))
                    row["previous_source"]=ls;row["previous_obc"]=ob
                samples.append(row)
            boundary=next(r["budget"] for r in samples if r["value"]==good)
            assert boundary>0 and all(r["value"]==(good if r["budget"]>=boundary else stopped) for r in samples)
            ir=json.loads(proc(exe,"ir",raw).stdout)
            ops=[i for f in ir["functions"] for i in f["code"]]
            assert any(i["op"]=="make.variant" and i["tag"]=="ok" for i in ops)
            if kind=="collection":
                for op,values in (("make.record",[1,0]),("make.copy",[1])):
                    assert any(i["op"]==op and i["fieldSlots"]==values for i in ops)
                assert any(i["op"]=="make.list" and i["length"]==2 for i in ops)
            rows=[json.loads(s) for s in proc(exe,"run-revisions","main",pkg,pkg).stdout.splitlines()]
            assert len(rows)==2 and all(r["value"]==good for r in rows) and rows[1]["reused"]==2
            cases[kind]={"first_success":boundary,"budgets":samples,"reused_functions":rows[-1]["reused"]}
    return {"executable_sha256":digest(exe),"cases":cases,"passed":True}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("exe",type=Path,default=ROOT/"build/omnis.exe",nargs="?")
    p.add_argument("--previous",action="store_true")
    a=p.parse_args()
    result=run(a.exe.resolve(),a.previous)
    (ROOT/"build"/(a.exe.stem+"-fuel.json")).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print({k:v["first_success"] for k,v in result["cases"].items()})
