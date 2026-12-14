"""Measure two installed local models on identical structural edits; count failures and retries."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random
import tempfile
import time

from benchmark import Counts
from compare import wire
from model_trials import api
from omnis_view import EXE, parse_reply
from refactor import Refactor, summary
from refactor_cases import held_out, oracle, prepare, tasks

MODELS = ("qwen2.5-coder:7b","qwen2.5-coder:1.5b")
ADDRESSES = ("id","number","path")
SEEDS = (17,29)
OPTIONS = {"temperature":0.2,"num_ctx":8192,"num_predict":256}
RULE = ("요청한 구조 편집 하나를 JSON으로 답하세요. code의 문장 번호는 위치입니다. addresses가 있으면 "
        "각 쌍의 첫째 값이 답에 넣을 주소이고 둘째 값이 code의 위치입니다. path 방식에서는 해당 위치 자체가 주소입니다. "
        "rename의 old와 new는 원이름과 새 이름입니다. move의 rows는 옮길 순서이며 anchor는 위치 기준입니다. "
        "before/after는 기준 앞/뒤, first/last는 기준 안 첫째/마지막 자식입니다. 판본은 도구가 검사합니다.")


def run_trial(model,task,pkg,address,seed,inline=False,selected=False):
    start=time.perf_counter()
    session=Refactor(pkg,task.operation,address=address,layout="inline" if inline else "table",
                     selection=task.targets if selected else ())
    packet={**session.packet,"base":session.doc["revision"]}
    rule=RULE+" lines의 각 쌍은 [편집 주소, 원래 문장]입니다." if inline else RULE
    if selected:
        rule+=" 사용자가 selected에 있는 대상을 이미 골랐습니다. rename은 새 이름만, move는 위치와 기준 주소만 제출하세요."
    messages=[{"role":"system","content":rule},{"role":"user","content":task.request+"\n"+wire(packet)}]
    logs=[]
    success=False
    for i in range(2):
        result=api("/api/chat",{"model":model,"stream":False,"messages":messages,"format":session.schema,
                                "options":{**OPTIONS,"seed":seed},"keep_alive":"10m"})
        raw=result["message"]["content"]
        report=None
        with tempfile.TemporaryDirectory() as tmp:
            candidate=Path(tmp)/"new.ons"
            try:
                command=parse_reply(raw)
                report=summary(session.apply(command,candidate))
                oracle(task,pkg,candidate,report["changed"])
                success=True
                check={"status":"verified"}
            except (ValueError,TypeError) as exc:
                check={"status":"rejected","reason":str(exc)}
        logs.append({"messages":list(messages),"schema":session.schema,"reply":raw,"candidate":report,
                     "oracle":check,"counts":{k:result[k] for k in ("prompt_eval_count","eval_count","done_reason","total_duration")}})
        if success:
            break
        messages.extend([{"role":"assistant","content":raw},{"role":"user","content":wire(check)+" 한 번 다시 선택하세요."}])
    return {"model":model,"case":task.name,"address":address,"seed":seed,"success":success,"attempts":logs,
            "seconds":time.perf_counter()-start}


def aggregate(records,expected,cases,addresses):
    count=Counts()
    keys={(r["model"],r["case"],r["address"],r["seed"]) for r in records}
    if keys!=expected or len(keys)!=len(records):
        raise ValueError("incomplete or duplicate trials")
    totals=defaultdict(dict)
    for model in MODELS:
        for address in addresses:
            rows=[r for r in records if (model,address)==(r["model"],r["address"])]
            attempts=[a for r in rows for a in r["attempts"]]
            done=sum(r["success"] for r in rows)
            tokens=sum(a["counts"]["prompt_eval_count"]+a["counts"]["eval_count"] for a in attempts)
            serialized=defaultdict(int)
            for a in attempts:
                payload={k:v for k,v in a.items() if k!="counts"}
                for k,v in count(wire(payload)).items():
                    serialized[k]+=v
            totals[model][address]={"tasks":len(rows),"success":done,"retries":len(attempts)-len(rows),
                "wrong_candidates":sum(a["candidate"] is not None and a["oracle"]["status"]!="verified" for a in attempts),
                "tokens":tokens,"tokens_per_success":tokens/done if done else None,"wire_tokens":dict(serialized),
                "wire_per_success":{k:v/done if done else None for k,v in serialized.items()},
                "wall_seconds":sum(r["seconds"] for r in rows),
                "max_input":max(a["counts"]["prompt_eval_count"] for a in attempts),
                "by_case":{t.name:sum(r["success"] for r in rows if r["case"]==t.name) for t in cases}}
    return totals


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--summarize",action="store_true")
    parser.add_argument("--held-out",action="store_true")
    parser.add_argument("--inline-control",action="store_true",help="repeat the fixed-ID arm with IDs next to each statement")
    parser.add_argument("--preselected",action="store_true",help="simulate an editor selection on all eight tasks, using displayed paths")
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    log=args.out/"runs.jsonl"
    records=[json.loads(x) for x in log.read_bytes().splitlines()] if log.exists() else []
    done={(r["model"],r["case"],r["address"],r["seed"]) for r in records}
    if args.preselected and (args.held_out or args.inline_control):
        parser.error("the selection control already includes both sets and uses path addressing")
    cases=tasks()+held_out() if args.preselected else held_out() if args.held_out else tasks()
    addresses=("path",) if args.preselected else ("id",) if args.inline_control else ADDRESSES
    expected={(m,t.name,a,s) for m in MODELS for t in cases for a in addresses for s in SEEDS}
    if not args.summarize:
        registry={m["name"]:m["digest"] for m in api("/api/tags")["models"]}
        meta={"models":{m:registry[m] for m in MODELS},"seeds":SEEDS,"options":OPTIONS,"server":api("/api/version"),
              "exe_sha256":hashlib.sha256(EXE.read_bytes()).hexdigest(),"retry_limit":1,"rule":RULE}
        config=args.out/"config.json"
        if args.held_out:
            meta["suite"]="alternative-scopes"
        if args.inline_control:
            meta["layout"]="inline"
        if args.preselected:
            meta["suite"]="target-selected-by-caller"
        data=json.dumps(meta,indent=2,ensure_ascii=False).encode()
        if config.exists() and config.read_bytes()!=data:
            raise ValueError("model or settings changed")
        config.write_bytes(data)
        with tempfile.TemporaryDirectory() as tmp:
            pkgs={}
            for task in cases:
                folder=Path(tmp)/task.name
                folder.mkdir()
                pkgs[task.name]=prepare(task,folder)
            for model in MODELS:
                if all(k in done for k in expected if k[0]==model):
                    continue
                api("/api/chat",{"model":model,"stream":False,"messages":[{"role":"user","content":"Return {}."}],
                                 "format":"json","options":OPTIONS})
                for seed in SEEDS:
                    jobs=[(task,address) for task in cases for address in addresses]
                    random.Random(seed).shuffle(jobs)
                    for task,address in jobs:
                        if (model,task.name,address,seed) in done:
                            continue
                        row=run_trial(model,task,pkgs[task.name],address,seed,args.inline_control,args.preselected)
                        with log.open("ab") as stream:
                            stream.write(wire(row).encode()+b"\n")
                        records.append(row)
                        print(model,task.name,address,seed,row["success"],flush=True)
    totals=aggregate(records,expected,cases,addresses)
    (args.out/"summary.json").write_text(json.dumps(totals,indent=2,ensure_ascii=False),encoding="utf8")


if __name__=="__main__":
    main()
