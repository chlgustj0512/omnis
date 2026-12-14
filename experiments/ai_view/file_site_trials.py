"""Compare discovery and a real offset edit in Omnis and a positional Python control."""
import argparse
import ast
from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import random
import statistics
import sys
import tempfile
import time

from benchmark import Counts, measure
from compare import wire
from file_sites import select_reads
from model_trials import MODEL, OPTIONS, api
from omnis_view import EXE, native, parse_reply
from repair_file_offset import repair


CASES=("marker","marker-first","ambiguous","medium","repeated")
MODES=("full","end")
LANGS=("omnis","python")
SEEDS=(17,29)
RULE=("Find the statement that actually reached end of file. The input number and source statement are unknown. "
      "Count only inputs with an observed end state. One affected input and one EOF statement: copy that statement's "
      "source row (the Omnis path string or Python row), and set its literal offset to the requested integer. "
      "Two different inputs with end events: use row 'ask' to request clarification. "
      "Return only row (a string) and new (the requested integer, including when asking).")
QUESTION=("파일 끝(end)이 관찰된 입력을 찾아주세요. 해당 입력과 문장이 하나면 그 문장의 읽기 위치를 {new}으로 "
          "고쳐주세요. 서로 다른 입력 두 곳에서 모두 end가 관찰됐을 때만 어느 입력을 고칠지 물어보세요.")
PILOT_QUESTION="파일 끝을 관찰한 읽기가 하나면 그 문장만 위치 {new}에서 읽게 바꿔 주세요. 입력이 둘 이상이면 어느 입력인지 물어보세요."
SCHEMA={"type":"object","properties":{"row":{"type":"string"},"new":{"type":"integer"}},
        "required":["row","new"],"additionalProperties":False}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def config(out):
    captures={k:sha((out/(k+".jsonl")).read_bytes()) for k in CASES}
    packages={k:sha((out/(k+".ons")).read_bytes()) for k in CASES}
    inputs={k:sha((out/k).read_bytes()) for k in ("본문.bin","색인.bin")}
    return {"protocol":"file-site-edit/2","captures":captures,"packages":packages,"inputs":inputs,"model":MODEL,"options":OPTIONS,
            "seeds":SEEDS,"rule":RULE,"questionTemplate":QUESTION,"schema":SCHEMA,"executable":sha(EXE.read_bytes()),
            "python":sys.version,"pythonSources":{k:python_source(k) for k in CASES}}


def input_paths(out,case):
    left,right=out/"본문.bin",out/"색인.bin"
    return {"marker":[left,right],"marker-first":[right,left],"ambiguous":[right,right]}.get(case,[left])


def python_source(case):
    if case in ("medium","repeated"):
        n=16 if case=="medium" else 96
        return f"def marks(read):\n    for _ in range({n}):\n        read(1, 0)\n    return read(1, 9)\n"
    return "def marks(read):\n    left = read(1, 8)\n    right = read(2, 8)\n    return [left, right]\n"


def run_python(source,paths):
    # Only repository fixtures and a checked decimal literal reach compile().
    scope={}
    exec(compile(source,"marks.py","exec"),scope)
    events=[]
    from contextlib import ExitStack
    with ExitStack() as stack:
        handles=[stack.enter_context(p.open("rb")) for p in paths]
        def read(grant,offset):
            line=sys._getframe(1).f_lineno
            file=handles[grant-1]
            file.seek(offset)
            data=file.read(1)
            events.append({"row":str(line),"grant":grant,"offset":offset,"state":"data" if data else "end"})
            return data[0] if data else None
        value=scope["marks"](read)
    return events,value


def prepare(out,case,lang,mode,*,pilot=False):
    if lang=="omnis":
        package=out/(case+".ons")
        raw=(out/(case+".jsonl")).read_bytes()
        report=select_reads(io.BytesIO(raw),"end",include_result=True)
        assert report["artifactSha256"]==sha(package.read_bytes())
        shown=native("show",package,"--lang","en","--compact")
        if mode=="full":
            facts=list(map(json.loads,raw.splitlines()))
        else:
            # The shared result is already attached outside the event view.
            facts={k:v for k,v in report.items() if k!="result"}
        input_hash=report["captureSha256"]
        baseline=report["result"]
    else:
        src=python_source(case)
        shown="\n".join(f"{i} {line}" for i,line in enumerate(src.splitlines(),1))
        events,baseline=run_python(src,input_paths(out,case))
        input_hash=sha(wire({"source":src,"events":events,"result":baseline}).encode())
        facts=events if mode=="full" else [e for e in events if e["state"]=="end"]
    query={"tool":"read_program_and_observations","view":mode,"capture":input_hash}
    data={"source":shown,"observations":facts}
    if pilot or lang!="omnis" or mode!="full":
        data["result"]=baseline  # The full native trace already contains the result.
    return query,data


def expected(case):
    if case=="ambiguous": return "ask","ask",None,None,0
    if case in ("medium","repeated"): return "2-5","4",98,"성공(성공(있음(98)))",1
    if case=="marker-first": return "1-6","2",[73,65],"성공(성공([있음(73), 있음(65)]))",0
    return "1-7","3",[65,73],"성공(성공([있음(65), 있음(73)]))",0


def python_edit(source,row,new):
    offsets=[call.args[1] for call in ast.walk(ast.parse(source)) if isinstance(call,ast.Call)
             and isinstance(call.func,ast.Name) and call.func.id=="read" and str(call.lineno)==row]
    if len(offsets)!=1 or not isinstance(offsets[0],ast.Constant) or type(offsets[0].value) is not int:
        raise ValueError("expected one literal read position")
    offset=offsets[0]
    lines=source.splitlines(keepends=True)
    original=lines[offset.lineno-1]
    assert original.isascii() and original[offset.col_offset:offset.end_col_offset]==str(offset.value)
    lines[offset.lineno-1]=original[:offset.col_offset]+str(new)+original[offset.end_col_offset:]
    return "".join(lines)


def verify(out,case,lang,reply):
    om_row,py_row,py_result,om_result,new=expected(case)
    try:
        fields=parse_reply(reply)
        if (not isinstance(fields,dict) or fields.keys()!={"row","new"} or type(fields["row"]) is not str
                or type(fields["new"]) is not int or fields["new"]!=new):
            return False
        row=fields["row"]
        if row=="ask": return case=="ambiguous"
        if case=="ambiguous": return False
        paths=input_paths(out,case)
        with tempfile.TemporaryDirectory() as folder:
            if lang=="omnis":
                options=[item for path in paths for item in ("--read-file",path)]
                dest=Path(folder)/"candidate.ons"
                receipt=repair(out/(case+".jsonl"),out/(case+".ons"),dest,None,new,om_result,options,statement=row)
                return row==om_row and receipt["verifiedOutput"]==om_result
            source=python_source(case)
            candidate=Path(folder)/"candidate.py"
            candidate.write_text(python_edit(source,row,new),encoding="utf8")
            if candidate.read_text(encoding="utf8")==source:
                return False
            events,result=run_python(candidate.read_text(encoding="utf8"),paths)
            return row==py_row and result==py_result and any(e["row"]==row and e["offset"]==new and e["state"]=="data" for e in events)
    except (ValueError,KeyError):
        return False


def trial(out,count,case,lang,mode,seed,saved=None,*,pilot_rule=None):
    new=expected(case)[-1]
    start=time.perf_counter()
    (query,data),lookup=measure(lambda:prepare(out,case,lang,mode,pilot=pilot_rule is not None))
    question=(PILOT_QUESTION if pilot_rule is not None else QUESTION).format(new=new)
    messages=[{"role":"system","content":pilot_rule or RULE},{"role":"user","content":question+"\n"+wire(data)}]
    traffic=[query,data]
    attempts=[]
    for i in range(2):
        body={"model":MODEL,"messages":messages.copy(),"options":{**OPTIONS,"seed":seed},"format":SCHEMA,
              "keep_alive":"10m","stream":False}
        assert count(wire(body))["qwen"]+OPTIONS["num_predict"]+64<OPTIONS["num_ctx"]
        if saved is None:
            response=api("/api/chat",body)
            message=response["message"]
            inp,generated=response["prompt_eval_count"],response["eval_count"]
        else:
            previous=saved["attempts"][i]
            message,inp,generated=previous["message"],previous["input"],previous["output"]
        reply=message["content"]
        ok=verify(out,case,lang,reply)
        receipt={"verified":ok}
        try: dispatch={"capture":query["capture"],"proposal":parse_reply(reply)}
        except ValueError: dispatch={"capture":query["capture"],"invalidReply":reply}
        traffic.extend([body,message,dispatch,receipt])
        attempts.append({"message":message,"input":inp,"output":generated,"verified":ok})
        if ok: break
        messages.extend([message,{"role":"user","content":"검증을 통과하지 못했습니다. 한 번 더 선택해 주세요."}])
    elapsed=time.perf_counter()-start
    sizes=[count(wire(v)) for v in traffic]
    row={"case":case,"lang":lang,"mode":mode,"seed":seed,"attempts":attempts,
         "exchange":{k:sum(x[k] for x in sizes) for k in sizes[0]}}
    if saved is not None:
        assert all(saved[k]==v for k,v in row.items())
    return {**row,"seconds":elapsed,"lookup":lookup}


def summary(rows):
    report={}
    for lang in LANGS:
        for mode in MODES:
            group=[r for r in rows if r["lang"]==lang and r["mode"]==mode]
            assert Counter((r["case"],r["seed"]) for r in group)==Counter((case,seed) for case in CASES for seed in SEEDS)
            edits=[r for r in group if r["case"]!="ambiguous"]
            decisions=[r for r in group if r["case"]=="ambiguous"]
            metrics={}
            for label,items in (("edits",edits),("clarifications",decisions),("all",group)):
                successes=sum(r["attempts"][-1]["verified"] for r in items)
                tokens=sum(a["input"]+a["output"] for r in items for a in r["attempts"])
                metrics[label]={"correct":successes,"trials":len(items),"retries":sum(len(r["attempts"])-1 for r in items),
                                "modelTokens":tokens,"modelPerSuccess":tokens/successes if successes else None,
                                "exchangePerSuccess":{k:sum(r["exchange"][k] for r in items)/successes if successes else None
                                                      for k in items[0]["exchange"]},
                                "medianSeconds":statistics.median(r["seconds"] for r in items)}
            report[lang+"-"+mode]=metrics
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    flags=p.add_mutually_exclusive_group(required=True)
    flags.add_argument("--model",action="store_true")
    flags.add_argument("--replay",action="store_true")
    flags.add_argument("--replay-pilot",action="store_true")
    args=p.parse_args()
    out=args.out
    records=out/"pilot" if args.replay_pilot else out
    log,meta,totals=(records/name for name in ("model-trials.jsonl","model-config.json","model-summary.json"))
    count=Counts()
    cfg=json.loads(wire(config(out)))
    rows=list(map(json.loads,log.read_bytes().splitlines())) if log.exists() else []
    if args.replay or args.replay_pilot:
        stored=json.loads(meta.read_bytes())
        excluded={"protocol","questionTemplate","rule"} if args.replay_pilot else set()
        assert all(stored[k]==v for k,v in cfg.items() if k not in excluded)
        for row in rows:
            trial(out,count,row["case"],row["lang"],row["mode"],row["seed"],saved=row,
                  pilot_rule=stored["rule"] if args.replay_pilot else None)
        assert summary(rows)==json.loads(totals.read_bytes())
        print("Replayed every edit, refusal, selected row and serialized exchange.")
        return
    cfg["installation"]=next(m for m in api("/api/tags")["models"] if m["name"]==MODEL)
    cfg["server"]=api("/api/version")
    if meta.exists() and json.loads(meta.read_bytes())!=cfg:
        raise ValueError("different fixture, executable, or model")
    meta.write_text(wire(cfg),encoding="utf8")
    for case in CASES:
        for lang in LANGS:
            row=expected(case)[0 if lang=="omnis" else 1]
            assert verify(out,case,lang,wire({"row":row,"new":expected(case)[-1]}))
    api("/api/chat",{"model":MODEL,"messages":[{"role":"user","content":"Return an empty JSON object."}],
                     "format":"json","options":OPTIONS,"stream":False})
    done={(r["case"],r["lang"],r["mode"],r["seed"]) for r in rows}
    for seed in SEEDS:
        jobs=[(case,lang,mode,seed) for case in CASES for lang in LANGS for mode in MODES]
        random.Random(seed).shuffle(jobs)
        for job in jobs:
            if job in done: continue
            row=trial(out,count,*job)
            with log.open("a",encoding="utf8",newline="\n") as stream: stream.write(wire(row)+"\n")
            rows.append(row)
    totals.write_text(json.dumps(summary(rows),indent=2),encoding="utf8")
    print(f"Verified {len(rows)} discovery and edit decisions.")


if __name__=="__main__":
    main()
