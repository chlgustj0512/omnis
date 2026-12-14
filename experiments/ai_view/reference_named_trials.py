"""Same diagnosed tasks and focused context, with the use address bound by the tool."""
import argparse
import json
from pathlib import Path
import random
import subprocess
import tempfile
import time
from unittest.mock import patch

from benchmark import Counts
from compare import wire
from model_trials import OPTIONS, api
from omnis_view import parse_reply
from reference_trials import MODELS, context, summarize
from repair_reader import repair
from review_reference_edits import EXE, ROOT, call, fixtures, packages, run_cases, sha


RULE="The tool selected the diagnosed variable read in the named OMNIS function. Return new: the declared VARIABLE NAME whose value should be read there. Use its exact spelling from the Korean code."
SHAPE={"type":"object","properties":{"new":{"type":"string"}},"required":["new"],"additionalProperties":False}


def apply_name(raw,pkg,answer,case,name,folder,attempt,rev):
    traffic=[]
    receipt={"verified":False}
    system_run=subprocess.run
    dest=folder/f"candidate-{attempt}.ons"
    image=folder/f"candidate-{attempt}.obc"
    # Collapse host-specific path spellings, including the private staging
    # directory, to transport handles. Keep command, values and output bytes.
    def label(arg):
        return {"broken.ons":"package","candidate.ons":"stage",dest.name:"candidate",image.name:"image",
                "A.bin":"input-A","B.bin":"input-B"}.get(Path(arg).name,str(arg))
    def capture(argv,*args,**kwargs):
        result=system_run(argv,*args,**kwargs)
        response=result.stdout.decode().strip() if result.returncode in (0,1) else result.stderr.decode().strip()
        if result.returncode>1 and " E_" in response:
            response="E_"+response.split(" E_",1)[1]
        traffic.append({"request":[label(x) for x in argv[1:]],"status":result.returncode,"response":response})
        return result
    try:
        edit=parse_reply(raw)
        if not isinstance(edit,dict) or set(edit)!={"new"} or not isinstance(edit["new"],str) or not edit["new"]:
            raise ValueError("Expected the new variable name.")
        with patch("subprocess.run",capture):
            receipt["change"]=repair(pkg,dest,case["function"],edit["new"],rev)
            call(EXE,"build",dest,image)
            actual=run_cases(EXE,dest,name,folder)
            assert run_cases(EXE,image,name,folder)==actual
        receipt["outcomes"]=actual["outcomes"]
        receipt["verified"]=dest.read_bytes()==answer.read_bytes() and actual["outcomes"]==case["after"]
        receipt["reason"]="accepted" if receipt["verified"] else "candidate failed requested edit or execution checks"
    except (TypeError,ValueError) as exc:
        reason=str(exc)
        receipt["reason"]="E_"+reason.split(" E_",1)[1] if " E_" in reason else reason
    return receipt,traffic


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--replay",action="store_true")
    a=p.parse_args()
    out=a.out
    count=Counts()
    cases={k:v for k,v in fixtures().items() if v["diagnostic"]}
    config=json.loads((out/"model-config.json").read_bytes())
    assert sha(EXE.read_bytes())==config["executable"]
    log=out/"named-trials.jsonl"
    rows=[json.loads(l) for l in log.read_bytes().splitlines()] if log.exists() else []
    saved={(r["case"],r["model"],r["seed"]):r for r in rows}
    expected={(n,m,s) for n in cases for m in MODELS for s in config["seeds"]}
    if a.replay: assert set(saved)==expected and len(rows)==len(expected)
    else:
        models={m["name"]:m["digest"] for m in api("/api/tags")["models"]}
        assert all(models[m]==config["models"][m]["digest"] for m in MODELS)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        corp={}
        for name,case in cases.items():
            d=Path(tmp)/name
            d.mkdir()
            corp[name]=packages(d,name,case)
        for model in MODELS:
            jobs=[(n,model,s) for n in cases for s in config["seeds"]]
            random.Random(503).shuffle(jobs)
            for name,m,seed in jobs:
                key=name,m,seed
                if not a.replay and key in saved: continue
                folder=Path(tmp)/(name+"-"+model.split(":")[0]+"-"+str(seed))
                folder.mkdir()
                pkg,answer=corp[name]
                case=cases[name]
                start=time.perf_counter()
                view,rev,traffic=context(pkg,case,"focused")
                feed=[{"role":"system","content":RULE},{"role":"user","content":case["task"]+"\n"+wire(view)}]
                cached=[o for o in saved[key]["traffic"] if "message" in o] if a.replay else []
                tokens=0
                attempts=[]
                for i in range(2):
                    req={"model":m,"messages":list(feed),"format":SHAPE,"stream":False,"keep_alive":"5m","options":{**OPTIONS,"seed":seed}}
                    resp=cached[i] if a.replay else api("/api/chat",req)
                    raw=resp["message"]["content"]
                    tokens+=resp["prompt_eval_count"]+resp["eval_count"]
                    receipt,actions=apply_name(raw,pkg,answer,case,name,folder,i,rev)
                    traffic.extend([req,resp,*actions,receipt])
                    attempts.append(receipt)
                    if receipt["verified"]: break
                    feed.extend([{"role":"assistant","content":raw},{"role":"user","content":receipt["reason"]+" Recheck the name and retry once."}])
                row={"case":name,"model":m,"mode":"named","seed":seed,"verified":attempts[-1]["verified"],
                     "attempts":attempts,"modelTokens":tokens,"wire":count(wire(traffic)),"traffic":traffic}
                if a.replay:
                    assert row=={k:v for k,v in saved[key].items() if k!="seconds"},key
                else:
                    row["seconds"]=time.perf_counter()-start
                    rows.append(row)
                    with log.open("a",encoding="utf8",newline="\n") as stream:
                        stream.write(wire(row)+"\n")
                    print(name,m,seed,row["verified"],flush=True)
    summary=summarize(rows)
    target=out/"named-summary.json"
    if a.replay:
        assert json.loads(target.read_bytes())==summary
        print("Replayed all eight name-selection jobs.")
    else:
        target.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
