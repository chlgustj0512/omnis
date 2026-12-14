"""Compare two read-only retrieval policies on the same effect questions and local model."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random
import time

from benchmark import Counts, measure
from compare import wire
from model_trials import MODEL, OPTIONS, api
from omnis_view import EXE, ROOT, native, parse_reply


PREFIX=["effects-linked","2","examples/effects/후보.lock","examples/effects/안내판.omni","examples/effects/후보.ons"]
RULE="Use the supplied OMNIS tool replies. Return a JSON object with a rows array of strings. Preserve the requested order. Do not translate identifiers."
SHAPE={"type":"object","properties":{"rows":{"type":"array","items":{"type":"string"}}},
       "required":["rows"],"additionalProperties":False}
CASES={
    "operations":("List every effect in the tool's order. Each row is operation, one space, then context.",
                  ["file.open_read scope","file.byte_at scope","task.scope current","task.wait current"]),
    "read_path":("Find the file.open_read effect in scope context. For each route step, starting at the caller, "
                 "write function.name, @, and statement.path.",
                 ["주함수@2-3","안내@1-4","예상@2-3","읽기@3-3"]),
    "all_paths":("For every effect in the tool's order, write operation, one space, and the FINAL "
                 "statement.path in its route.",["file.open_read 3-3","file.byte_at 3-4","task.scope 2-3","task.wait 2-4"])}


def collect(task,mode):
    exchanges=[]
    def lookup(options):
        argv=PREFIX+options
        reply=json.loads(native(*argv))
        if exchanges:
            first=exchanges[0]["reply"]
            assert all(reply[key]==first[key] for key in ("units","lockSha256","selected"))
        exchanges.append({"argv":argv,"reply":reply})
        return reply["effects"]
    if mode=="full":
        lookup([])
    elif task=="read_path":
        lookup(["--route","file.open_read","scope"])
    else:
        pairs=lookup(["--summary"])
        if task=="all_paths":
            for pair in pairs:
                lookup(["--route",pair["operation"],pair["context"]])
    return exchanges


def trial(task,mode,seed,counter):
    question,answer=CASES[task]
    exchanges,metrics=measure(lambda:collect(task,mode))
    feed=[{"role":"system","content":RULE},{"role":"user","content":
          question+"\n"+wire([x["reply"] for x in exchanges])}]
    traffic=list(exchanges)
    attempts=[]
    start=time.perf_counter()
    for attempt in range(2):
        request={"model":MODEL,"messages":list(feed),"format":SHAPE,"stream":False,
                 "keep_alive":"5m","options":{**OPTIONS,"seed":seed}}
        reply=api("/api/chat",request)
        raw=reply["message"]["content"]
        try:
            good=parse_reply(raw)=={"rows":answer}
        except (ValueError,TypeError):
            good=False
        traffic.extend([request,reply,{"verified":good}])
        attempts.append({"response":reply,"verified":good})
        if good or attempt:
            break
        feed.extend([{"role":"assistant","content":raw},{"role":"user","content":
                     "Verification failed. Recheck precisely which fields and order the question requested. Retry once."}])
    return {"task":task,"mode":mode,"seed":seed,"verified":good,"attempts":attempts,"native_metrics":metrics,
            "native_calls":len(exchanges),"chat_wall_s":time.perf_counter()-start,"wire":counter(wire(traffic))}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    out=parser.parse_args().out
    out.mkdir(parents=True,exist_ok=True)
    counter=Counts()
    digest=hashlib.sha256(EXE.read_bytes()).hexdigest()
    meta={"executable":digest,"model":next(row for row in api("/api/tags")["models"] if row["name"]==MODEL),
          "server":api("/api/version"),"options":OPTIONS,"rule":RULE,"schema":SHAPE,
          "cases":CASES,"seeds":[17,29],"maxRetries":1}
    jobs=[(task,mode,seed) for task in CASES for mode in ("full","targeted") for seed in meta["seeds"]]
    random.Random(19).shuffle(jobs)
    totals=defaultdict(lambda:{"jobs":0,"verified":0,"retries":0,"modelTokens":0,"wireTokens":defaultdict(int)})
    def accumulate(key,result):
        stats=totals[key]
        stats["jobs"]+=1
        stats["verified"]+=result["verified"]
        stats["retries"]+=len(result["attempts"])-1
        for attempt in result["attempts"]:
            resp=attempt["response"]
            stats["modelTokens"]+=resp["prompt_eval_count"]+resp["eval_count"]
        for tokenizer,value in result["wire"].items():
            stats["wireTokens"][tokenizer]+=value
    with (out/"model-trials.jsonl").open("w",encoding="utf8") as stream:
        for task,mode,seed in jobs:
            row=trial(task,mode,seed,counter)
            stream.write(wire(row)+"\n"); stream.flush()
            accumulate(mode,row); accumulate(task+"/"+mode,row)
            print(task,mode,seed,row["verified"],flush=True)
    for stats in totals.values():
        n=stats["verified"]
        stats["modelTokensPerVerified"]=stats["modelTokens"]/n if n else None
        stats["wireTokensPerVerified"]={k:v/n if n else None for k,v in stats["wireTokens"].items()}
    (out/"model-comparison.json").write_text(json.dumps({"config":meta,"summary":totals},ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
