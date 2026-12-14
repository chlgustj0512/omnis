"""Selected statement vs initializer for two languages. Only generated local fixtures."""
import argparse
import ast
from contextlib import contextmanager
import json
import os
from pathlib import Path
import random
import re
import socket
from statistics import median
import subprocess
import sys
import tempfile
import time

from test_build_fields import EXAMPLE, ROOT, OUT, STAGE, FILES, TOOL, ok, pin, fixed_id, digest
from review_source_layout import Counts
from review_fold_file import sample
from benchmark import measure
from compare import wire
from omnis_view import parse_reply
import model_trials
from referrer_trials import infer

RULE=("Review the selected constant. The editor holds the target and revision. "
      "When the initializer is a single decimal integer literal, increase it by 1 and reply with the new number "
      "as a string in move. For any other expression, even if its result is an integer, reply with stop in move. "
      "Reply with one JSON object.")
SCHEMA={"type":"object","properties":{"move":{"type":"string"}},"required":["move"],"additionalProperties":False}
MODELS=("qwen2.5-coder:7b","llama3.1:8b")
SCORES={2:40,24:76,97:98}

@contextmanager
def server():
    # Private process and loopback port. No model pulls or shared service changes.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        host="127.0.0.1:"+str(sock.getsockname()[1])
    model_trials.SERVER="http://"+host
    proc=subprocess.Popen(["ollama","serve"],env={**os.environ,"OLLAMA_HOST":host,"OLLAMA_NO_CLOUD":"1"},
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for i in range(100):
            if proc.poll() is not None:
                raise RuntimeError("local Ollama server stopped")
            try:
                tags=model_trials.api("/api/tags")["models"]
                break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError(host)
        yield {m["name"]:m["digest"] for m in tags if m["name"] in MODELS}
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=20)

def fixture(folder,size,formula):
    folder.mkdir()
    n=SCORES[size]
    value=f"{n-1} + 1" if formula else str(n)
    src=folder/"source.omni"
    text=EXAMPLE.read_text(encoding="utf8").replace("value):40","value):"+value)
    text+="".join(f"\n{i} function f{i}\n{i}-1 output integer\n{i}-2 return {i}\n" for i in range(3,size+1))
    case=f"score-model-{size}-{formula}"
    src.write_bytes(pin(text,case,0,True).encode())
    pkg=folder/"source.ons"
    ok(TOOL,"pack",pkg,src)
    py=folder/"source.py"
    body=f"""def 주함수() -> int:
    기본점수: int = {value}
    return 더하기(값=기본점수, 이름=2)

def 더하기(값: int, 이름: int) -> int:
    return 값 + 이름
"""
    body+="".join(f"\ndef f{i}() -> int:\n    return {i}\n" for i in range(3,size+1))+"\nprint(주함수())\n"
    py.write_bytes(body.encode())
    assert len([t for t in ast.parse(body).body if isinstance(t,ast.FunctionDef)])==size
    assert sum(n["kind"]=="function" for n in json.loads(pkg.read_bytes())["nodes"])==size
    return pkg,py,fixed_id(case+"/0/1-2")

def trial(work,files,key,model,counts,prior):
    size,formula,lang,mode,seed=key
    pkg,py,uid=files
    path=pkg if lang=="omnis" else py
    original=digest(path)
    events=[]
    samples=[]
    def invoke(*args):
        rc,stdout,err,stats=sample(args)
        assert not rc and not err,(rc,err)
        samples.append(stats)
        reply=stdout.decode().strip()
        events.append({"args":[a.name if isinstance(a,Path) else a for a in args],"reply":reply})
        return reply
    def read():
        if lang=="omnis":
            flags=["--field","value"] if mode=="value" else []
            data=json.loads(invoke(TOOL,"locate",pkg,*flags,uid))
            row,=data["statements"]
            assert row["id"]==uid and row["kind"]=="const" and data["fileSha256"]==original
            if mode=="value":
                slot,=row["fields"]
                assert slot["key"]=="value"
                shown=slot["text"]
            else:
                # Hide the same session-owned address in both views.
                prefix=row["path"]+' const @id:"'+uid+'" '
                assert row["text"].startswith(prefix)
                shown="const "+row["text"][len(prefix):]
            return shown,data["revision"],None
        src=py.read_text(encoding="utf8")
        root=ast.parse(src)
        decl=root.body[0].body[0]
        assert isinstance(decl,ast.AnnAssign) and decl.target.id=="기본점수"
        shown=ast.get_source_segment(src,decl if mode=="source" else decl.value)
        events.append({"args":["ast",py.name,"주함수","기본점수",mode],"reply":{"digest":original,"text":shown}})
        return shown,original,decl.value
    start=time.perf_counter()
    (shown,rev,node),opening=measure(read)
    if model is None:
        # Same selected initializer, but a known operation, no inference.
        # Match the entire spelling. A number inside a formula is ineligible.
        assert mode=="value" and prior is None
        move=str(int(shown)+1) if re.fullmatch("[0-9]{1,5}",shown) else "stop"
        response=None
        events.append({"operation":"increment-decimal-literal","move":move})
    else:
        messages=[{"role":"system","content":RULE},{"role":"user","content":wire({"language":lang,mode:shown})}]
        response=prior["response"] if prior else infer(messages,seed,model,SCHEMA)
        assert 0<response["input"]<model_trials.OPTIONS["num_ctx"] and response["output"]>0
        events.append({"messages":messages,"schema":SCHEMA,"answer":response["answer"]})
        try:
            obj=parse_reply(response["answer"])
            move=obj["move"] if type(obj) is dict and set(obj)=={"move"} and type(obj["move"]) is str else ""
        except ValueError:
            move=""
    n=SCORES[size]
    def verify():
        assert original==digest(path)
        dest=work/("candidate"+path.suffix)
        status="refused"
        if move=="stop":
            status="stopped"
        elif re.fullmatch("[1-9][0-9]{0,5}",move):
            # Never execute model text. Only a bounded decimal is accepted.
            if lang=="omnis":
                base=json.loads(pkg.read_bytes())
                table={v["id"]:v for v in base["nodes"]}
                literal=table[uid]["attributes"]["value"]==["integer",str(n)]
            else:
                literal=isinstance(node,ast.Constant) and type(node.value) is int and node.value==n
            assert literal==bool(not formula)
            if literal:
                if lang=="omnis":
                    new=invoke(TOOL,"patch",pkg,rev,dest,uid,"value",move)
                    after=json.loads(dest.read_bytes())
                    assert base["packageId"]==after["packageId"] and new==after["revision"]
                    table[uid]["attributes"]["value"]=["integer",move]
                    assert table=={v["id"]:v for v in after["nodes"]}
                    image=work/"candidate.obc"
                    invoke(TOOL,"build",dest,image)
                    invoke(TOOL,"check",image)
                    result=invoke(TOOL,"run",image)
                else:
                    assert rev==digest(py) and node.lineno==node.end_lineno
                    lines=py.read_bytes().splitlines(keepends=True)
                    line=lines[node.lineno-1]
                    assert line[node.col_offset:node.end_col_offset]==str(n).encode()
                    lines[node.lineno-1]=line[:node.col_offset]+move.encode()+line[node.end_col_offset:]
                    dest.write_bytes(b"".join(lines))
                    expected=ast.parse(py.read_bytes())
                    expected.body[0].body[0].value.value=int(move)
                    assert ast.dump(expected)==ast.dump(ast.parse(dest.read_bytes()))
                    events.append({"args":["replace",rev,py.name,"주함수","기본점수",move],"reply":digest(dest)})
                    result=invoke(Path(sys.executable),"-I",dest)
                status="edited" if int(result)==n+3 and int(move)==n+1 else "incorrect"
        assert original==digest(path) and dest.exists()==(status in ("edited","incorrect"))
        return status
    status,closing=measure(verify)
    success=status==("stopped" if formula else "edited")
    events.append({"verified":status,"correct":success})
    record={"key":key,"response":response,"status":status,"success":success,"events":events,
            "wire":counts(wire(events)),"wallMs":round((time.perf_counter()-start)*1000,3),
            "host":[opening,closing],"processes":samples}
    if prior:
        assert all(record[k]==prior[k] for k in ("key","response","status","success","events","wire"))
    return record

def summarize(records):
    result={}
    for lang in ("omnis","python"):
        for mode in ("source","value"):
            rows=[r for r in records if r["key"][2:4]==[lang,mode]]
            ok_count=sum(r["success"] for r in rows)
            total=sum(r["response"]["input"]+r["response"]["output"] for r in rows)
            result[lang+"-"+mode]={"trials":len(rows),"success":ok_count,"modelTokens":total,
                "modelPerSuccess":round(total/ok_count,2) if ok_count else None,
                "wirePerSuccess":{k:round(sum(x["wire"][k] for x in rows)/ok_count,2) if ok_count else None
                                  for k in rows[0]["wire"]},
                "correctStops":sum(r["status"]=="stopped" and r["success"] for r in rows),
                "correctEdits":sum(r["status"]=="edited" and r["success"] for r in rows),
                "errors":sum(r["status"]=="refused" for r in rows),"wrongEdits":sum(r["status"]=="incorrect" for r in rows),
                "medianWallMs":median(r["wallMs"] for r in rows),
                "maxSampledHostRSS":max(sample["sampled_process_tree_rss_max"] for r in rows for sample in r["host"])}
    return result

def run(out,model,digest_id,replay):
    folder=out/model.replace(":","-")
    folder.mkdir(parents=True,exist_ok=True)
    log=folder/"trials.jsonl"
    cfg=folder/"config.json"
    keys=[[size,formula,lang,mode,seed] for size in SCORES for formula in (True,False)
          for lang in ("omnis","python") for mode in ("source","value") for seed in (17,29)]
    random.Random(4712).shuffle(keys)
    config={"model":model,"tools":{n:digest(STAGE/n) for n in FILES},"options":model_trials.OPTIONS,
            "schema":SCHEMA,"rule":RULE,"keys":keys,"retries":0}
    if replay:
        saved=json.loads(cfg.read_bytes())
        assert all(saved[k]==v for k,v in config.items())
        prior={tuple(r["key"]):r for r in map(json.loads,log.read_bytes().splitlines())}
        assert len(prior)==len(keys)
    else:
        assert not cfg.exists() and not log.exists()
        cfg.write_text(wire({**config,"digest":digest_id}),encoding="utf8")
    counts=Counts()
    records=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        root=Path(d)
        cases={(s,f):fixture(root/f"{s}-{f}",s,f) for s in SCORES for f in (False,True)}
        for i,k in enumerate(keys):
            work=root/str(i)
            work.mkdir()
            r=trial(work,cases[tuple(k[:2])],k,model,counts,prior[tuple(k)] if replay else None)
            records.append(r)
            if not replay:
                with log.open("ab") as stream:
                    stream.write(wire(r).encode()+b"\n")
    if not replay:
        (folder/"summary.json").write_text(json.dumps(summarize(records),indent=2),encoding="utf8")
    print("PASS replay" if replay else "Recorded",model,len(records),sum(r["success"] for r in records),flush=True)

def direct(out):
    counts=Counts()
    records=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        root=Path(d)
        for size in SCORES:
            for formula in (False,True):
                pair=fixture(root/f"{size}-{formula}",size,formula)
                for lang in ("omnis","python"):
                    work=root/f"{size}-{formula}-{lang}"
                    work.mkdir()
                    item=trial(work,pair,[size,formula,lang,"value",None],None,counts,None)
                    assert item["success"] and item["response"] is None
                    records.append(item)
    out.mkdir(parents=True,exist_ok=True)
    data={"modelCalls":0,"scope":"Selected by editor, known operation. Test client accepts 1-5 decimal digits.",
          "tools":{n:digest(STAGE/n) for n in FILES},"records":records}
    (out/"direct.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(records),"known-operation decisions")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=OUT/"models")
    selection=p.add_mutually_exclusive_group()
    selection.add_argument("--replay",action="store_true")
    selection.add_argument("--direct",action="store_true")
    p.add_argument("--model",choices=MODELS)
    a=p.parse_args()
    models=[a.model] if a.model else MODELS
    if a.direct:
        direct(a.out)
    elif a.replay:
        for name in models:
            run(a.out,name,None,True)
    else:
        with server() as tags:
            for name in models:
                run(a.out,name,tags[name],False)
                model_trials.api("/api/generate",{"model":name,"keep_alive":0})
