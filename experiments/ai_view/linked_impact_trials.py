"""Measure a preselected public field across an offline package boundary."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import statistics
import tempfile
import time

from benchmark import Counts, measure
from compare import wire
from fixtures import pin
from model_trials import MODEL, OPTIONS, api
from omnis_view import EXE, ROOT, native, parse_reply


RULE = ("Return consumer (unit 0) source paths only. direct is the set of paths in directUses, "
        "roots is the set in affectedRoots. Read the unit of each entry. Return each path once, as a string. "
        "The selected declaration and units table are metadata.")
SHAPE = {"type":"object", "properties":{k:{"type":"array","items":{"type":"string"}} for k in ("direct","roots")},
         "required":["direct","roots"],"additionalProperties":False}


def fn(i, name, body, result="integer", opts=""):
    return f"{i} function {name} {opts}\n{i}-1 output {result}\n{i}-2 return {body}\n"


def cases(base):
    imports = ROOT/"examples/imports"
    game = ROOT/"examples/modules/점수.ons"
    yield ("score", imports/"점수.lock", imports/"시작.omni", game, "기록", ["1-2"], ["1"])
    for name, functions in [("nested", 15), ("chain", 97)]:
        libsrc, lib, lock, src = (base/(name+s) for s in (".lib.omni", ".ons", ".lock", ".omni"))
        code = ("1 record R module:M visibility:public\n1-1 field v type:option<integer>\n"
                "2 record Other module:M visibility:public\n2-1 field v type:integer\n")
        code += fn(3,"score","R(v:있음(7)).v","option<integer>","module:M visibility:public")
        for i in range(1, functions):
            body = "score()" if i<=12 else "없음()"
            code += fn(i+3,f"rule{i}",body,"option<integer>","module:M")
        libsrc.write_bytes(pin(code, "linked-"+name, 1, True).encode())
        native("pack",lib,libsrc)
        native("lock",lock,lib,"M","A")
        if name=="nested":
            consumer = (fn(1,"main","omitted().v","option<integer>")+fn(2,"omitted","A::R()","A::R")+
                        fn(3,"nested","[]","list<option<A::R>>")+fn(4,"other","A::Other(v:11).v"))
            direct,roots = ["1-2"],["1","2","3"]
        else:
            consumer = (fn(1,"entry","A::score()","option<integer>")+fn(2,"middle","entry()","option<integer>")+
                        fn(3,"main","middle()","option<integer>")+fn(4,"constant",17))
            direct,roots = [],["1","2","3"]
        src.write_bytes(consumer.encode())
        yield name,lock,src,lib,"R",direct,roots
        if name=="chain":
            yield "unused",lock,src,lib,"Other",[],[]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def consumer_paths(packet):
    return {key:[n["path"] for n in packet[field] if n["unit"]==0]
            for key,field in (("direct","directUses"),("roots","affectedRoots"))}


def collect(base,count):
    results = {}
    for name, lock, src, lib, record, direct, roots in cases(base):
        doc = json.loads(lib.read_bytes())
        record_api = next(x for x in json.loads(native("exports",lib,"--ids")) if x["name"]==record)
        field = record_api["fields"][0]["id"]
        local = json.loads(native("impact",lib,field))
        expected = {"direct":direct,"roots":roots}
        case = {"answer":expected, "library_functions":sum(n["kind"]=="function" for n in doc["nodes"]),
                "target":field,"consumer":src.read_text(encoding="utf8"),"lock":json.loads(lock.read_bytes()),
                "local":local,"modes":{}}
        for mode,flags in (("linked",[]),("consumer",["--consumer-only"])):
            metrics = []
            for _ in range(3):
                packet, cost = measure(lambda:json.loads(native("impact-linked",field,lock,src,lib,*flags)))
                if consumer_paths(packet)!=expected or packet["scope"]!=mode:
                    raise ValueError(f"{name}/{mode} returned different paths")
                metrics.append(cost)
            if packet["units"][0]["sourceTextSha256"]!=digest(src.read_bytes()) or packet["lockSha256"]!=digest(lock.read_bytes()):
                raise ValueError("source or lock mismatch")
            if mode=="consumer":
                full = case["modes"]["linked"]["packet"]
                projected = {**full, "scope":"consumer", **{key:[n for n in full[key] if n["unit"]==0]
                             for key in ("directUses","affectedRoots")}}
                if projected!=packet:
                    raise ValueError("consumer view changed the answer or snapshot")
            case["modes"][mode] = {"packet":packet,"response_tokens":count(wire(packet)),"measurements":metrics}
        results[name]=case
    return results


def correct(reply,expected):
    try:
        parsed=parse_reply(reply)
        return (isinstance(parsed,dict) and parsed.keys()==expected.keys() and
                all(isinstance(parsed[k],list) and sorted(parsed[k])==sorted(v) for k,v in expected.items()))
    except (ValueError,TypeError):
        return False


def run_trial(name,case,mode,seed,count):
    packet=case["modes"][mode]["packet"]
    lookup={"tool":"impact-linked","id":case["target"],"lockSha256":packet["lockSha256"],
            "units":packet["units"],"scope":mode}
    feed=[{"role":"system","content":RULE},{"role":"user","content":wire(packet)}]
    transcript=[lookup,packet,{"instruction":RULE,"schema":SHAPE}]
    attempts=[]
    start=time.perf_counter()
    for _ in range(2):
        response=api("/api/chat",{"model":MODEL,"messages":feed,"format":SHAPE,"stream":False,
                     "keep_alive":"15m","options":{**OPTIONS,"seed":seed}})
        reply=response["message"]["content"]
        good=correct(reply,case["answer"])
        attempts.append({"reply":reply,"prompt":response["prompt_eval_count"],"generated":response["eval_count"],
                         "duration_ns":response["total_duration"],"stop":response.get("done_reason"),"verified":good})
        receipt={"verified":good}
        transcript.extend([reply,receipt])
        if good or len(attempts)==2:
            break
        retry="Verification failed. Recheck unit 0 and retry once."
        feed.extend([{"role":"assistant","content":reply},{"role":"user","content":retry}])
        transcript.append(retry)
    return {"case":name,"mode":mode,"seed":seed,"success":good,"attempts":attempts,
            "chat_seconds":time.perf_counter()-start,"wire_tokens":count(wire(transcript))}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--model",action="store_true",help="include local model trials")
    args=parser.parse_args()
    out=args.out
    out.mkdir(parents=True,exist_ok=True)
    count=Counts()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        corpus=collect(Path(temp),count)
    def save(name,value):
        (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf8")
    save("cases.json",corpus)
    config={"exe_sha256":digest(EXE.read_bytes()),"script_sha256":digest(Path(__file__).read_bytes()),
            "verified_queries":len(corpus)*2*3}
    if not args.model:
        save("native-config.json",config)
        return
    seeds=[17,29]
    config.update({"model":next(m for m in api("/api/tags")["models"] if m["name"]==MODEL),
                   "server":api("/api/version"),"seeds":seeds,"options":OPTIONS,"max_retries":1,"rule":RULE,"schema":SHAPE})
    save("config.json",config)
    rows=[]
    with (out/"trials.jsonl").open("w",encoding="utf8",newline="\n") as log:
        for seed in seeds:
            jobs=[(name,mode) for name in corpus for mode in ("linked","consumer")]
            random.Random(seed).shuffle(jobs)
            for name,mode in jobs:
                row=run_trial(name,corpus[name],mode,seed,count)
                log.write(wire(row)+"\n"); log.flush()
                rows.append(row)
                print(name,mode,seed,row["success"],flush=True)
    summary={}
    for mode in ("linked","consumer"):
        samples=[r for r in rows if r["mode"]==mode]
        passed=sum(r["success"] for r in samples)
        attempts=[a for r in samples for a in r["attempts"]]
        tokens=sum(a["prompt"]+a["generated"] for a in attempts)
        summary[mode]={"runs":len(samples),"passed":passed,"retries":len(attempts)-len(samples),
                       "model_tokens":tokens,"model_tokens_per_success":tokens/passed if passed else None,
                       "median_chat_seconds":statistics.median(r["chat_seconds"] for r in samples),
                       "wire_per_success":{k:sum(r["wire_tokens"][k] for r in samples)/passed if passed else None
                                           for k in samples[0]["wire_tokens"]}}
    save("summary.json",summary)


if __name__=="__main__":
    main()
