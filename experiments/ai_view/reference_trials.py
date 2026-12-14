"""Compare two local models using full or function-focused context for verified one-read edits."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
import re
import statistics
import subprocess
import tempfile
import time

from benchmark import Counts
from compare import wire
from model_trials import OPTIONS, api
from omnis_view import parse_reply
from reader_view import ReaderView
from review_reference_edits import EXE, ROOT, call, fixtures, packages, run_cases, sha


MODELS = ("qwen2.5-coder:7b", "llama3.1:8b")
RULE = ("Change one value read in the specified OMNIS function. Read the Korean request. "
        "Use the displayed numeric tree paths, as strings. statement = statement to edit. "
        "index = zero-based occurrence of a value read within that statement, left to right; "
        "don't count field names, function names or argument labels. old and new are paths of declarations. "
        "Return only these four fields.")
SCHEMA = {"type":"object","properties":{k:{"type":"integer","minimum":0} if k=="index" else {"type":"string"}
                                      for k in ("statement","index","old","new")},
          "required":["statement","index","old","new"],"additionalProperties":False}


def context(pkg,case,mode):
    name=case["function"]
    find=["find","package","--kind","function","--name",name]
    found=json.loads(call(EXE,find[0],pkg,*find[2:]).stdout)
    function,=found["matches"]
    focus=function["declaration"]["id"]
    review=["review-readers","package",focus]
    diagnostic=subprocess.run([EXE,review[0],pkg,focus],capture_output=True,timeout=15)
    if diagnostic.returncode not in (0,1):
        raise RuntimeError(diagnostic.stderr.decode())
    view=ReaderView(diagnostic.stdout)
    assert view.report["revision"]==found["revision"]
    show=["show","package",*([focus] if mode=="focused" else []),"--lang","ko","--compact"]
    source=call(EXE,show[0],pkg,*show[2:]).stdout.decode().replace("\r\n","\n")
    received=view.overview() if mode=="focused" else view.report
    # The local client always reads the complete native diagnostic. Meter that
    # transfer too, then record the possibly smaller payload entering the model.
    exchanges=[{"request":find,"response":found},{"request":review,"response":view.report},
               {"request":show,"response":source}]
    return {"function":name,"source":source,"diagnostic":received},found["revision"],exchanges


def candidate(reply,pkg,answer,case,name,folder,attempt):
    def reject(reason):
        return {"verified":False,"reason":reason}
    try:
        edit=parse_reply(reply)
        if set(edit)!=set(SCHEMA["required"]) or type(edit["index"]) is not int or edit["index"]<0:
            return reject("invalid edit fields"),[]
        if not all(isinstance(edit[k],str) and re.fullmatch(r"[1-9][0-9]*(?:-[1-9][0-9]*)*",edit[k]) for k in ("statement","old","new")):
            return reject("use displayed numeric paths"),[]
    except (TypeError,ValueError):
        return reject("invalid JSON"),[]
    dest=folder/f"candidate-{attempt}.ons"
    revision=json.loads(pkg.read_bytes())["revision"]
    op=["replace-ref","package",revision,"candidate",edit["statement"],str(edit["index"]),edit["old"],edit["new"]]
    r=subprocess.run([EXE,op[0],pkg,revision,dest,*op[4:]],timeout=15,capture_output=True)
    exchanges=[{"request":op,"response":r.stdout.decode().strip() if r.returncode==0 else
                re.sub(r"^.*? (E_[A-Z_]+):",r"\1:",r.stderr.decode().strip())}]
    if r.returncode!=0:
        return reject(exchanges[-1]["response"]),exchanges
    check=subprocess.run([EXE,"review-readers",dest],capture_output=True,timeout=15)
    if check.returncode not in (0,1):
        raise RuntimeError(check.stderr.decode())
    diagnostic=json.loads(check.stdout)
    exchanges.append({"request":["review-readers","candidate"],"response":diagnostic})
    bytecode=folder/f"candidate-{attempt}.obc"
    call(EXE,"build",dest,bytecode)
    actual=run_cases(EXE,dest,name,folder)
    encoded=run_cases(EXE,bytecode,name,folder)
    assert actual==encoded
    exact=dest.read_bytes()==answer.read_bytes()
    clean=not diagnostic["findings"] and not diagnostic["conditional"]
    matches=actual["outcomes"]==case["after"]
    # The validator exports one receipt; full traces are kept as local evidence.
    receipt={"exactEdit":exact,"outcomes":actual["outcomes"],"expectedOutcomesMatch":matches,"noDiagnostics":clean,
             "bytecodeAgrees":True}
    exchanges.append({"request":["verify","candidate","canonical-edit","bytecode","outcomes"],"response":receipt})
    return {"verified":exact and matches and clean,"reason":"accepted" if exact and matches and clean else
            "candidate failed requested edit or execution checks","receipt":receipt},exchanges


def run(folder,pkg,answer,name,case,mode,model,seed,count):
    start=time.perf_counter()
    view,revision,traffic=context(pkg,case,mode)
    task=case["task"]
    feed=[{"role":"system","content":RULE},{"role":"user","content":task+"\n"+wire(view)}]
    model_tokens=0
    attempts=[]
    for attempt in range(2):
        request={"model":model,"messages":list(feed),"format":SCHEMA,"stream":False,"keep_alive":"5m","options":{**OPTIONS,"seed":seed}}
        response=api("/api/chat",request)
        model_tokens+=response["prompt_eval_count"]+response["eval_count"]
        raw=response["message"]["content"]
        receipt,checks=candidate(raw,pkg,answer,case,name,folder,attempt)
        traffic.extend([request,response,*checks,receipt])
        attempts.append(receipt)
        if receipt["verified"]:
            break
        feed.extend([{"role":"assistant","content":raw},{"role":"user","content":receipt["reason"]+" Recheck the exact use and retry once."}])
    return {"case":name,"mode":mode,"model":model,"seed":seed,"revision":revision,"verified":attempts[-1]["verified"],
            "attempts":attempts,"modelTokens":model_tokens,"wire":count(wire(traffic)),"seconds":time.perf_counter()-start,"traffic":traffic}


def summarize(rows):
    groups=defaultdict(list)
    for r in rows:
        groups[r["model"]+"/"+r["mode"]].append(r)
    result={}
    for key,group in groups.items():
        ok=sum(r["verified"] for r in group)
        result[key]={"jobs":len(group),"verified":ok,"retries":sum(len(r["attempts"])-1 for r in group),
                     "modelTokensPerSuccess":sum(r["modelTokens"] for r in group)/ok if ok else None,
                     "wireTokensPerSuccess":{k:sum(r["wire"][k] for r in group)/ok if ok else None for k in group[0]["wire"]},
                     "medianSeconds":statistics.median(r["seconds"] for r in group)}
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    out=args.out
    out.mkdir(parents=True,exist_ok=True)
    cases=fixtures()
    counter=Counts()
    models=api("/api/tags")["models"]
    meta={"executable":sha(EXE.read_bytes()),"models":{m:next(v for v in models if v["name"]==m) for m in MODELS},
          "server":api("/api/version"),"options":OPTIONS,"seeds":[17,29],"data":{k:sha(v["broken"].encode()) for k,v in cases.items()},
          "rule":RULE,"schema":SCHEMA,"maxRetries":1,"driver":sha(Path(__file__).read_bytes())}
    config=out/"model-config.json"
    if config.exists() and json.loads(config.read_bytes())!=meta:
        raise ValueError("Configuration changed. Choose a new output folder.")
    config.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf8")
    log=out/"model-trials.jsonl"
    rows=[json.loads(s) for s in log.read_bytes().splitlines()] if log.exists() else []
    done={(r["case"],r["mode"],r["model"],r["seed"]) for r in rows}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        work=Path(temp)
        docs={}
        for name,case in cases.items():
            folder=work/name
            folder.mkdir()
            docs[name]=packages(folder,name,case)
        for model in MODELS:
            jobs=[(name,mode,model,seed) for name in cases for mode in ("full","focused") for seed in meta["seeds"]]
            random.Random(503).shuffle(jobs)
            for name,mode,m,seed in jobs:
                if (name,mode,m,seed) in done:
                    continue
                folder=work/f"job-{len(rows)}"
                folder.mkdir()
                row=run(folder,*docs[name],name,cases[name],mode,m,seed,counter)
                rows.append(row)
                with log.open("a",encoding="utf8",newline="\n") as dest:
                    dest.write(wire(row)+"\n")
                print(m,name,mode,seed,row["verified"],round(row["seconds"],1),flush=True)
    (out/"model-summary.json").write_text(json.dumps(summarize(rows),ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
