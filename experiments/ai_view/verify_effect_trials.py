"""Replay captured answers with the original verifier and an independent structured reader."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

from benchmark import Counts
from compare import wire
from effect_trials import CASES, EXE, MODEL, OPTIONS, RULE, SHAPE, collect
from omnis_view import parse_reply


def display(task,exchanges):
    effects=[effect for ex in exchanges for effect in ex["reply"]["effects"]]
    if task=="operations":
        return [r["operation"]+" "+r["context"] for r in effects]
    routes=[e for e in effects if "route" in e]
    if task=="read_path":
        chosen,=(r for r in routes if (r["operation"],r["context"])==("file.open_read","scope"))
        return [s["function"]["name"]+"@"+s["statement"]["path"] for s in chosen["route"]]
    return [r["operation"]+" "+r["route"][-1]["statement"]["path"] for r in routes]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    dest=parser.parse_args().out
    report=json.loads((dest/"model-comparison.json").read_bytes())
    config=report["config"]
    assert config["executable"]==hashlib.sha256(EXE.read_bytes()).hexdigest()
    count=Counts()
    answers={}
    sums=defaultdict(lambda:{"jobs":0,"ok":0,"retries":0,"model":0,"wire":defaultdict(int)})
    rows=[json.loads(line) for line in (dest/"model-trials.jsonl").read_bytes().splitlines()]
    expected={(k,m,s) for k in CASES for m in ("full","targeted") for s in config["seeds"]}
    assert len(rows)==len(expected) and {(r["task"],r["mode"],r["seed"]) for r in rows}==expected
    for row in rows:
        task,mode,seed=row["task"],row["mode"],row["seed"]
        q,answer=CASES[task]
        packets=collect(task,mode)
        values=display(task,packets)
        assert values==answer
        answers[task+"/"+mode]={"rows":values,"modelCalls":0,"nativeCalls":len(packets)}
        feed=[{"role":"system","content":RULE},{"role":"user","content":q+"\n"+wire([p["reply"] for p in packets])}]
        traffic=list(packets)
        model_tokens=0
        attempts=row["attempts"]
        assert 1<=len(attempts)<=2
        for index,attempt in enumerate(attempts):
            req={"model":MODEL,"messages":list(feed),"format":SHAPE,"stream":False,"keep_alive":"5m","options":{**OPTIONS,"seed":seed}}
            resp=attempt["response"]
            raw=resp["message"]["content"]
            try:
                ok=parse_reply(raw)=={"rows":values}
            except (ValueError,TypeError):
                ok=False
            assert ok==attempt["verified"] and (not ok or index==len(attempts)-1)
            model_tokens+=resp["prompt_eval_count"]+resp["eval_count"]
            traffic.extend([req,resp,{"verified":ok}])
            feed.extend([{"role":"assistant","content":raw},{"role":"user","content":
                         "Verification failed. Recheck precisely which fields and order the question requested. Retry once."}])
        assert row["verified"]==ok and row["wire"]==count(wire(traffic))
        for key in (mode,task+"/"+mode):
            total=sums[key]
            total["jobs"]+=1; total["ok"]+=ok; total["retries"]+=len(attempts)-1; total["model"]+=model_tokens
            for tokenizer,n in row["wire"].items():
                total["wire"][tokenizer]+=n
    for key,t in sums.items():
        s=report["summary"][key]
        assert (t["jobs"],t["ok"],t["retries"],t["model"],t["wire"])==(s["jobs"],s["verified"],s["retries"],s["modelTokens"],s["wireTokens"])
        assert s["modelTokensPerVerified"]==(t["model"]/t["ok"] if t["ok"] else None)
    audit={"jobs":len(rows),"attempts":sum(len(r["attempts"]) for r in rows),"directAnswers":answers,
           "semanticNote":"Exact interface score. In targeted/read_path seed 17 all four names and paths were right; delimiters differed."}
    (dest/"model-audit.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding="utf8")
    print("Replayed all recorded attempts, three token counts and six deterministic result views.")


if __name__=="__main__":
    main()
