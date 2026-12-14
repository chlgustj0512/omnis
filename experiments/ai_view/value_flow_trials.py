"""Measure real scope-specific edits with full or focused context, under identical tasks."""
import argparse
import io
import itertools
import json
from pathlib import Path
import random
import statistics
import tempfile
import time

from benchmark import Counts,measure
from compare import wire
from file_offset_sources import choice_ticket,resolve_choice,scope_choices,value_flow
from file_site_trials import SEEDS,sha
from file_sites import select_reads
from model_trials import MODEL,OPTIONS,api
from omnis_view import EXE,native,parse_reply
from repair_file_offset import repair
import value_flow_control as py


# oracle keys identify independently verified native candidates. Python's row is
# checked as well as the output, so two equivalent repairs do not score as equal.
TASKS={
    "use":("shared","here","read","4","색인을 읽는 문장 자체만 첫 위치(0)로 고정하세요. 공통 위치는 보존하세요."),
    "common":("shared","common","definition","7","두 파일의 표식이 모두 첫 위치(0)로 옮겨졌습니다. 두 읽기에 전달되는 공통값의 선언 한 곳을 고치세요."),
    "caller":("caller","specific","argument","5","색인 표식을 읽는 호출에서 위치 인자만 0으로 바꾸세요. 본문 표식과 공유 함수 본문은 보존하세요."),
    "variable":("variable","lastWrite","definition","4","색인 위치의 초기값은 보존하고, 초기화 뒤 그 위치에 다시 대입하는 값을 0으로 고치세요."),
    "scale":("scale","common","definition","2","전달 사슬 전체가 첫 위치(0)를 가리키게 맨 처음 숫자가 적힌 선언만 고치세요.")}
RULE=("Choose exactly one edit at the shown revision. read: replace the offset reference at the file read. "
      "definition: edit a literal initializer or assignment. argument: edit the literal in a caller's named "
      "argument, using row, zero-based function call index, and formal (Omnis input row or Python parameter name). "
      "For read or definition omit call and formal. The new file offset is 0 for all requests. Return JSON only.")
SCHEMA={"type":"object","properties":{"scope":{"type":"string","enum":["read","definition","argument"]},
        "row":{"type":"string"},"call":{"type":"integer"},"formal":{"type":"string"}},
        "required":["scope","row"],"additionalProperties":False}
PICK_RULE=("Choose the index of one listed edit that exactly matches the request. read changes the file read itself; "
           "definition changes an initializer or assignment; argument changes a single caller's named input. "
           "Use -1 if no option matches. Reply only with the integer in the choice field.")
LANGS=("omnis","python")
MODES=("full","choices")


def paths(out,name):
    root=out.parent/"file-sites-0.23"
    return [root/"색인.bin"] if name=="scale" else [root/"본문.bin",root/"색인.bin"]


def prepare(out,name,lang,mode):
    if lang=="python":
        src=py.source(name)
        if mode=="choices":
            _,_,focused,_,before=py.inspect(src,paths(out,name))
            end=focused["statement"]
            view=focused
        else:
            events,before=py.run_python(src,paths(out,name))
            end,={e["row"] for e in events if e["state"]=="end"}
            view=[f"{i} {line}" for i,line in enumerate(src.splitlines(),1)]
        ticket=sha(wire([src,[sha(p.read_bytes()) for p in paths(out,name)]]).encode())
    else:
        cap=(out/(name+".jsonl")).read_bytes()
        pkg=out/(name+".ons")
        facts=select_reads(io.BytesIO(cap),"end",include_result=True)
        assert facts["artifactSha256"]==sha(pkg.read_bytes())
        match,=facts["matches"]
        end=match["statement"]["path"]
        before=facts["result"]
        ticket=facts["captureSha256"]
        lines=native("show",pkg,"--compact").splitlines()
        if mode=="choices":
            flow=value_flow(EXE,pkg,match["statement"]["id"])
            assert flow["revision"]==facts["packageRevision"] and flow["selected"]["path"]==end
            view=scope_choices(flow,lines)
        else:
            view=lines
    return {"lookup":mode,"language":lang,"snapshot":ticket},{"endRow":end,"before":before,"view":view}


def check(out,task,lang,raw,oracle,*,snapshot=None,choice=None):
    proposal=parse_reply(raw)
    if not isinstance(proposal,dict):
        return False
    scope=proposal.get("scope")
    keys={"scope","row","formal","call"} if scope=="argument" else {"scope","row"}
    if (set(proposal)!=keys or scope not in ("definition","read","argument") or type(proposal["row"]) is not str
            or (scope=="argument" and (type(proposal["call"]) is not int or type(proposal["formal"]) is not str))):
        return False
    name,gold,required,py_row,_=TASKS[task]
    expected=oracle[name][gold]
    files=paths(out,name)
    if lang=="python":
        if snapshot is not None and sha(wire([py.source(name),[sha(p.read_bytes()) for p in files]]).encode())!=snapshot:
            raise ValueError("the source or test inputs changed after lookup")
        value=73 if name=="scale" else ([97,73] if task=="common" else [65,73])
        return py.verify(py.source(name),files,proposal,0,value,required,py_row)
    args={"use_here":True,"statement":proposal["row"]} if scope=="read" else {"definition":proposal["row"]}
    if scope=="argument":
        args={"argument":(proposal["row"],str(proposal["call"]),proposal["formal"])}
    if choice is not None:
        args={"choice":choice}
    options=[v for path in files for v in ("--read-file",path)]
    with tempfile.TemporaryDirectory() as folder:
        receipt=repair(out/(name+".jsonl"),out/(name+".ons"),Path(folder)/"candidate.ons",None,0,
                       expected["verifiedOutput"],options,digest=snapshot,**args)
        return receipt["revision"]==expected["revision"] and required==scope


def trial(out,job,count,oracle,saved=None):
    task,lang,mode,seed=job
    name,_,_,_,question=TASKS[task]
    start=time.perf_counter()
    selecting=mode=="pick"
    (query,context),lookup=measure(lambda:prepare(out,name,lang,"choices" if selecting else mode))
    schema=SCHEMA
    tool_response=context
    if selecting:
        query={**query,"lookup":"pick"}
        view=context["view"]
        options=view["staticOptions"]
        ticket=choice_ticket(query["snapshot"],view["statement"],options)
        context={**context,"view":{**view,"staticOptions":[{"index":i,**opt} for i,opt in enumerate(options)]}}
        tool_response={"choiceSet":ticket,"context":context}
        schema={"type":"object","properties":{"choice":{"type":"integer","enum":[-1,*range(len(options))]}},
                "required":["choice"],"additionalProperties":False}
    feed=[{"role":"system","content":PICK_RULE if selecting else RULE},{"role":"user","content":question+"\n"+wire(context)}]
    traffic=[query,tool_response]
    attempts=[]
    for i in range(2):
        body={"model":MODEL,"messages":list(feed),"format":schema,"stream":False,"keep_alive":"10m","options":{**OPTIONS,"seed":seed}}
        assert count(wire(body))["qwen"]+OPTIONS["num_predict"]+64<OPTIONS["num_ctx"]
        if saved is None:
            reply=api("/api/chat",body)
            message=reply["message"]
            inp,generated=reply["prompt_eval_count"],reply["eval_count"]
        else:
            attempt=saved["attempts"][i]
            message,inp,generated=attempt["message"],attempt["input"],attempt["output"]
        raw=message["content"]
        try:
            selection=None
            command=raw
            if selecting:
                reply=parse_reply(raw)
                if not isinstance(reply,dict) or set(reply)!={"choice"}:
                    raise ValueError("expected one index")
                selection=(ticket,reply["choice"])
                command=wire(resolve_choice(selection,query["snapshot"],view["statement"],options))
            ok=check(out,task,lang,command,oracle,snapshot=query["snapshot"],choice=selection)
        except ValueError:
            ok=False
        dispatch={"snapshot":query["snapshot"],"new":0,"reply":raw}
        if selecting: dispatch["choiceSet"]=ticket
        receipt={"verified":ok}
        traffic.extend([body,message,dispatch,receipt])
        attempts.append({"message":message,"input":inp,"output":generated,"verified":ok})
        if ok: break
        feed.extend([message,{"role":"user","content":"검증을 통과하지 못했습니다. 한 번 더 선택해 주세요."}])
    costs=[count(wire(x)) for x in traffic]
    result={"job":list(job),"attempts":attempts,"exchange":{k:sum(c[k] for c in costs) for k in costs[0]},
            "context":costs[1],"exchangeSha256":sha(wire(traffic).encode())}
    if saved is not None:
        assert all(saved[k]==v for k,v in result.items()),job
    return {**result,"lookup":lookup,"seconds":time.perf_counter()-start}


def summary(rows,modes):
    totals={}
    for lang,mode in itertools.product(LANGS,modes):
        group=[r for r in rows if r["job"][1:3]==[lang,mode]]
        successes=sum(r["attempts"][-1]["verified"] for r in group)
        totals[lang+"-"+mode]={"trials":len(group),"correct":successes,
            "retry":sum(len(r["attempts"])-1 for r in group),
            "modelTokens":sum(a["input"]+a["output"] for r in group for a in r["attempts"]),
            "exchangePerSuccess":{k:sum(r["exchange"][k] for r in group)/successes if successes else None for k in group[0]["exchange"]},
            "medianSeconds":statistics.median(r["seconds"] for r in group)}
    return totals


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--pick",action="store_true",help="same cases with a snapshot-bound single-choice reply")
    mode=p.add_mutually_exclusive_group(required=True)
    for flag in ("control","model","replay"):
        mode.add_argument("--"+flag,action="store_true")
    args=p.parse_args()
    out=args.out
    oracle=json.loads((out/"verification.json").read_bytes())["cases"]
    count=Counts()
    controls={}
    manifest={"model":MODEL,"options":OPTIONS,"seeds":list(SEEDS),"tasks":TASKS,"schema":SCHEMA,"rule":RULE,
              "runtime":sha(EXE.read_bytes()),"pythonSources":{},"views":{}}
    for task,(name,_,scope,_,_) in TASKS.items():
        manifest["pythonSources"][name]=py.source(name)
        for lang in LANGS:
            for mode in MODES:
                query,context=prepare(out,name,lang,mode)
                manifest["views"][f"{name}/{lang}/{mode}"]={"query":query,"response":context,"contextTokens":count(wire(context))}
            options=context["view"]["staticOptions"]
            matches=[opt for opt in options if opt["scope"]==scope]
            verified=[opt for opt in matches if valid_control(out,task,lang,opt,oracle)]
            assert len(verified)==1,(task,lang,options)
            controls[f"{task}/{lang}"]={"scopeGiven":scope,"matchesChecked":len(matches),"verifiedChoice":verified[0]}
    config=out/"scope-views.json"
    if args.control:
        config.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf8")
        (out/"direct-checks.json").write_text(json.dumps(controls,ensure_ascii=False,indent=2),encoding="utf8")
        print("Verified a real edit for each of 5 tasks in both languages.")
        return
    assert json.loads(config.read_bytes())==json.loads(wire(manifest))
    modes=("pick",) if args.pick else MODES
    prefix="pick-" if args.pick else "model-"
    log,settings,report=(out/(prefix+f) for f in ("trials.jsonl","config.json","summary.json"))
    rows=[json.loads(line) for line in log.read_bytes().splitlines()] if log.exists() else []
    if args.model:
        meta={"server":api("/api/version"),"model":next(m for m in api("/api/tags")["models"] if m["name"]==MODEL),
              "viewsSha256":sha(config.read_bytes()),"seeds":list(SEEDS),"retryLimit":1,"options":OPTIONS}
        if args.pick: meta.update(rule=PICK_RULE,protocol="offset-choice/1")
        if settings.exists(): assert json.loads(settings.read_bytes())==meta
        settings.write_text(wire(meta),encoding="utf8")
        api("/api/chat",{"model":MODEL,"messages":[{"role":"user","content":"Return {}."}],"stream":False,"format":"json","options":OPTIONS})
    else:
        assert json.loads(settings.read_bytes())["viewsSha256"]==sha(config.read_bytes())
    done={tuple(row["job"]):row for row in rows}
    jobs=[]
    for seed in SEEDS:
        batch=list(itertools.product(TASKS,LANGS,modes,[seed]))
        random.Random(seed).shuffle(batch)
        jobs.extend(batch)
    for job in jobs:
        if args.replay:
            trial(out,job,count,oracle,done[job])
        elif job not in done:
            row=trial(out,job,count,oracle)
            with log.open("a",encoding="utf8",newline="\n") as f: f.write(wire(row)+"\n")
            rows.append(row)
    assert len(rows)==len(jobs)==len({tuple(row["job"]) for row in rows})
    if args.replay: assert json.loads(report.read_bytes())==summary(rows,modes)
    else: report.write_text(json.dumps(summary(rows,modes),indent=2),encoding="utf8")
    print(f"Verified {len(rows)} scope-edit sessions.")


def valid_control(out,task,lang,opt,oracle):
    try:
        return check(out,task,lang,wire(opt),oracle)
    except ValueError:
        return False


if __name__=="__main__":
    main()
