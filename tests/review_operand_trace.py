"""Reproduce operand capture costs, and optionally a paired local-model read task."""
import argparse
import io
import json
from pathlib import Path
import random
import statistics
import tempfile
import time
import zipfile

from test_operand_trace import ROOT, PRIOR, EXAMPLE, FILES, call, forms, sha, explain, terms
from review_value_watch import program
from test_files import fn
from operand_history import select_inputs, named_terms
from benchmark import Counts, measure
from compare import wire
from model_trials import api, MODEL, OPTIONS


def save(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf8")


def bench(out):
    exe = ROOT/"build/omnis.exe"
    count = Counts()
    report = {"runtime":sha(exe.read_bytes()),"fixtures":[]}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        work = Path(temp)
        old = work/"old.exe"
        with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as z:
            old.write_bytes(z.read("build/omnis.exe"))
        report["previous"] = sha(old.read_bytes())
        for repeats in (1,11,171):
            source = program(repeats).replace("file.byte_at(r,pos)","file.byte_at(r,pos+diff(b:2,a:5))")
            source += fn(7,"diff",[("a","integer"),("b","integer")],"integer",["return a-b"])
            _,pkg,img = forms(exe,work,f"scale-{repeats}",source)
            trace = call(exe,"trace-operands",pkg,*FILES)
            packet,query = measure(lambda:explain(io.BytesIO(trace),file_read=2))
            short = terms(packet)
            assert packet["allDataOriginsTraced"] and packet["fileRead"]["offset"]==3 and len(short["steps"])==5
            result = json.loads(trace.splitlines()[-1])
            assert result["fileObservations"]==3*repeats and result["value"]==f"성공(성공({75*repeats}))"
            timings = {}
            jobs=list(range(3))*5
            random.Random(202).shuffle(jobs)
            for k in jobs:
                name=("oldRun","run","trace")[k]
                start=time.perf_counter_ns()
                if k==2: assert call(exe,"trace-operands",pkg,*FILES)==trace
                else: assert call(old if k==0 else exe,"run",pkg,*FILES).decode().strip()==result["value"]
                timings.setdefault(name,[]).append((time.perf_counter_ns()-start)/1e6)
            row={"reads":result["fileObservations"],"definitions":result["operandDefinitions"],"outcome":result["value"],
                 "bytecodeBytes":img.stat().st_size,"rawBytes":len(trace),"tokens":{
                     "raw":count(trace.decode()),"slice":count(wire(packet)),"terms":count(wire(short)),
                     "named":count(wire(named_terms(packet)))},
                 "query":query,"milliseconds":timings,"medianMs":{k:statistics.median(v) for k,v in timings.items()}}
            report["fixtures"].append(row)
    source = (out/"computed.operands.jsonl").read_bytes()
    direct = []
    for i in (1,2,3):
        packet = explain(io.BytesIO(source),file_read=i)
        paths = ["1","2.1","2.2"]
        answer = select_inputs(packet,paths)
        expected = [next(row[0] for row in packet["steps"] if row[1]=="literal" and row[7]==digit)
                    for digit in (("1","0","1")[i-1],"5","2")]
        assert [item["event"] for item in answer["inputs"]]==expected
        request = {"tool":"operand_history","fileRead":i,"inputs":paths,"captureSha256":sha(source)}
        direct.append({"request":request,"answer":answer,"verified":True,"modelTokens":0,
                       "exchangeTokens":sum(count(wire(t))["qwen"] for t in (request,answer,{"verified":True}))})
    report["directQueries"]=direct
    save(out/"costs.json",report)


def model_bench(out, view_group):
    """Compare two views of the same three reads, with an independent known answer."""
    count=Counts()
    source=(out/"computed.operands.jsonl").read_bytes()
    packets=[explain(io.BytesIO(source),file_read=i) for i in (1,2,3)]
    values=[("1","5","2"),("0","5","2"),("1","5","2")]
    cases=["computed"]*3
    if view_group=="heldout":
        original=EXAMPLE.read_text(encoding="utf8")
        early=original.replace("2-4 변수 기준 종류:정수 값:1",
            "2-4 상수 미리값 값:차이(큰수:6,작은수:3)\n2-5 변수 기준 종류:정수 값:1").replace(
            "2-5 변수 표식들","2-6 변수 표식들").replace("2-6-","2-7-").replace(
            "2-6 반복","2-7 반복").replace("2-7 반환","2-8 반환").replace("보정 값:차이(작은수:2,큰수:5)","보정 값:미리값")
        fixtures=[("reordered",original.replace("작은수:2,큰수:5","큰수:4,작은수:1"),("0","4","1")),
                  ("equal",original.replace("기준 값:0","기준 값:2").replace("작은수:2,큰수:5","큰수:2,작은수:2"),("2","2","2")),
                  ("precomputed",early,("0","6","3"))]
        packets,values,cases=[],[],[]
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            for name,text,wanted in fixtures:
                _,pkg,_=forms(ROOT/"build/omnis.exe",Path(tmp),name,text)
                raw=call(ROOT/"build/omnis.exe","trace-operands",pkg,*FILES)
                p=explain(io.BytesIO(raw),file_read=2)
                assert p["allDataOriginsTraced"] and p["fileRead"]["offset"]==int(wanted[0])+int(wanted[1])-int(wanted[2])
                packets.append(p)
                values.append(wanted)
                cases.append(name)
                (out/(name+".operands.jsonl")).write_bytes(raw)
    fields=("base","minuend","subtrahend")
    schema={"type":"object","properties":{k:{"type":"integer"} for k in fields},
            "required":list(fields),"additionalProperties":False}
    rules=("Trace the integer offset as base + (minuend - subtrahend). Return the three literal EVENT NUMBERS, "
           "not the integers those events produced. Each steps row follows columns. inputs are ordered event numbers. "
           "read, write, argument, return and unpack forward their input. OptionalDetail is the operator or literal.")
    tags=api("/api/tags")["models"]
    model=next(m for m in tags if m["name"]==MODEL)
    arms=("refs",) if view_group=="heldout" else (view_group,) if view_group!="model" else ("slice","terms")
    jobs=[(i,arm,seed) for i in range(3) for arm in arms for seed in (29,71)]
    random.Random(31).shuffle(jobs)
    trials=[]
    for i,arm,seed in jobs:
        full=packets[i]
        short=terms(full)
        nodes={r[0]:r for r in short["steps"]}
        base,sub=nodes[short["root"]][6]
        high,low=nodes[sub][6]
        assert [nodes[k][7] for k in (base,high,low)]==list(values[i])
        if cases[i]=="equal":
            assert len({base,high,low})==3 and high<low
        if cases[i]=="precomputed":
            assert high<low<base
        correct=dict(zip(fields,(base,high,low),strict=True))
        packet=named_terms(full,event_refs=arm=="refs") if arm in ("named","refs") else short if arm=="terms" else full
        query={"tool":"operand_history","fileRead":full["fileRead"]["occurrence"],"view":arm,"captureSha256":full["captureSha256"]}
        shape,system=schema,rules
        if arm=="refs":
            candidates=sorted(r["eventId"] for r in packet["steps"] if r["kind"]=="literal")
            shape={**schema,"properties":{k:{"type":"string","enum":candidates} for k in fields}}
            correct={k:f"e{v}" for k,v in correct.items()}
            system=("Trace the integer offset as base + (minuend - subtrahend). Return the three literal eventId "
                    "strings. Follow leftEventId and rightEventId in that order for each math node.")
        feed=[{"role":"system","content":system},{"role":"user","content":wire(packet)}]
        exchanges=[query,packet]
        attempts=[]
        for attempt in range(2):
            request={"model":MODEL,"messages":feed.copy(),"format":shape,"stream":False,"keep_alive":"5m",
                     "options":{**OPTIONS,"seed":seed}}
            answer=api("/api/chat",request)
            content=answer["message"]["content"]
            try: reply=json.loads(content)
            except ValueError: reply=None
            passed=(isinstance(reply,dict) and reply.keys()==correct.keys() and
                    all(type(reply[k]) is type(correct[k]) and reply[k]==correct[k] for k in fields))
            receipt={"verified":passed}
            exchanges.extend([request,answer["message"],receipt])
            attempts.append({"request":request,"reply":content,"verified":passed,
                             **{k:answer[k] for k in ("prompt_eval_count","eval_count","total_duration")}})
            if passed: break
            feed.extend([{"role":"assistant","content":content},{"role":"user","content":"One or more event numbers are incorrect. Retry."}])
        trials.append({"case":cases[i],"read":full["fileRead"]["occurrence"],"view":arm,"seed":seed,"correct":correct,"verified":passed,
                       "attempts":attempts,"exchangeTokens":sum(count(wire(v))["qwen"] for v in exchanges)})
        save(out/(view_group+"-trials.json"),{"model":MODEL,"digest":model["digest"],"trials":trials})
    summary={}
    for view in arms:
        group=[t for t in trials if t["view"]==view]
        success=sum(t["verified"] for t in group)
        server=sum(a["prompt_eval_count"]+a["eval_count"] for t in group for a in t["attempts"])
        exchange=sum(t["exchangeTokens"] for t in group)
        summary[view]={"tasks":len(group),"success":success,"retries":sum(len(t["attempts"])-1 for t in group),
                       "modelTokens":server,"exchangeTokens":exchange,"modelPerSuccess":server/success if success else None,
                       "exchangePerSuccess":exchange/success if success else None}
    save(out/(view_group+"-summary.json"),summary)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--model",action="store_true")
    mode.add_argument("--named-model",action="store_true")
    mode.add_argument("--ref-model",action="store_true")
    mode.add_argument("--heldout",action="store_true")
    args=p.parse_args()
    if args.model or args.named_model or args.ref_model or args.heldout:
        model_bench(args.out,"heldout" if args.heldout else "refs" if args.ref_model else "named" if args.named_model else "model")
    else: bench(args.out)
