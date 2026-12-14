"""Two candidate packages both execute successfully. Change the intent and reverse the menu."""
import argparse
import json
from pathlib import Path
import tempfile
import time

from benchmark import Counts, measure
from compare import wire
from model_trials import OPTIONS, api
from omnis_view import native, parse_reply
from reference_trials import MODELS, summarize
from repair_reader import alternatives, repair
from review_reference_edits import EXE, ROOT, call, choice_probe, run_cases, sha


RULE="Choose which record the final byte read should use. Return its exact declaration name in new. Both candidates are in scope and pass static checks; use the user's intention and the function code."
TASKS={"이후":"마지막 읽기가 인계받은 새 주표를 쓰게 해 줘. 별도로 연 예비표를 읽으면 안 돼.",
       "대안":"마지막 읽기는 별도로 연 예비표를 주표 칸에 넣은 보관함을 써야 해. 인계받은 새 표를 쓰면 안 돼."}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--replay",action="store_true")
    p.add_argument("--open-response",action="store_true",help="show the identical menu but allow any response string")
    a=p.parse_args()
    out=a.out
    config=json.loads((out/"model-config.json").read_bytes())
    assert sha(EXE.read_bytes())==config["executable"]
    if not a.replay:
        models={m["name"]:m["digest"] for m in api("/api/tags")["models"]}
        assert all(models[m]==config["models"][m]["digest"] for m in MODELS)
    count=Counts()
    prefix="choice-open" if a.open_response else "choice"
    mode="open-choice" if a.open_response else "choices"
    log=out/(prefix+"-trials.jsonl")
    rows=[json.loads(s) for s in log.read_bytes().splitlines()] if log.exists() else []
    saved={(r["case"],r["model"],r["seed"]):r for r in rows}
    expected={(n,m,s) for n in TASKS for m in MODELS for s in config["seeds"]}
    if a.replay: assert len(rows)==len(expected) and set(saved)==expected
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        folder=Path(tmp)
        choice_probe(folder)
        pkg=folder/"choices.ons"
        rev=json.loads(pkg.read_bytes())["revision"]
        menu,lookup_metrics=measure(lambda:alternatives(pkg,"넘긴뒤확인",rev))
        uid=menu["function"]
        source=native("show",pkg,uid,"--lang","ko","--compact")
        for model in MODELS:
            for seed in config["seeds"]:
                choices=list(menu["choices"])
                if seed==config["seeds"][-1]: choices.reverse()
                by_name={c["declaration"]["name"]:c for c in choices}
                assert set(by_name)==set(TASKS)
                schema={"type":"object","properties":{"new":{"type":"string","enum":list(by_name)}},
                        "required":["new"],"additionalProperties":False}
                if a.open_response:
                    del schema["properties"]["new"]["enum"]
                for name,task in TASKS.items():
                    key=name,model,seed
                    if key in saved and not a.replay: continue
                    opened=[{"request":["choices",rev,uid],"response":{**menu,"choices":choices}},
                            {"request":["show",uid],"response":source}]
                    feed=[{"role":"system","content":RULE},{"role":"user","content":task+"\n"+wire([list(by_name),source])}]
                    requests=list(opened)
                    attempts=[]
                    tokens=0
                    before=time.perf_counter()
                    cached=[t for t in saved[key]["traffic"] if "message" in t] if a.replay else []
                    for i in range(2):
                        req={"model":model,"messages":list(feed),"format":schema,"stream":False,"keep_alive":"5m","options":{**OPTIONS,"seed":seed}}
                        resp=cached[i] if a.replay else api("/api/chat",req)
                        requests.extend([req,resp])
                        tokens+=resp["prompt_eval_count"]+resp["eval_count"]
                        raw=resp["message"]["content"]
                        try:
                            selected=parse_reply(raw)
                            valid=isinstance(selected,dict) and set(selected)=={"new"} and selected["new"] in by_name
                        except (ValueError,TypeError):
                            valid=False
                        good=False
                        if valid:
                            choice=by_name[selected["new"]]
                            target=choice["declaration"]["id"]
                            dest=folder/"last-candidate.ons"
                            if dest.exists(): dest.unlink()
                            change=repair(pkg,dest,"넘긴뒤확인",target,rev,new_id=target)
                            assert change["revision"]==choice["candidateRevision"]
                            obc=folder/"last-candidate.obc"
                            if obc.exists(): obc.unlink()
                            call(EXE,"build",dest,obc)
                            trace=run_cases(EXE,dest,"box",folder)
                            assert run_cases(EXE,obc,"box",folder)==trace
                            outputs=trace["outcomes"]
                            assert outputs==['성공(성공("읽음"))']*2
                            # The oracle was packed from an independently changed source expression.
                            good=dest.read_bytes()==(folder/(name+"-oracle.ons")).read_bytes()
                            requests.append({"request":["repair","--id",target,rev],"response":change,
                                             "validation":{"outcomes":outputs,"bytecodeAgrees":True,"requestedBinding":good}})
                        attempts.append({"verified":good})
                        requests.append(attempts[-1])
                        if good: break
                        feed.extend([{"role":"assistant","content":raw},{"role":"user","content":"Recheck the requested reader and retry once."}])
                    row={"model":model,"mode":mode,"case":name,"seed":seed,"attempts":attempts,"verified":good,
                         "modelTokens":tokens,"wire":count(wire(requests)),"traffic":requests}
                    if a.replay:
                        assert row=={k:v for k,v in saved[key].items() if k!="seconds"}
                    else:
                        row["seconds"]=time.perf_counter()-before
                        rows.append(row)
                        with log.open("a",encoding="utf8",newline="\n") as stream: stream.write(wire(row)+"\n")
                        print(model,seed,name,good,flush=True)
        summary=summarize(rows)
        if a.replay:
            assert summary==json.loads((out/(prefix+"-summary.json")).read_bytes())["summary"]
            print("Replayed eight candidate-menu jobs, including both reader intentions.")
        else:
            (out/(prefix+"-summary.json")).write_text(json.dumps({"summary":summary,"menuProbe":lookup_metrics,
                "wireScope":"application requests and receipts, excluding internal CLI calls","revision":rev},ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
