"""Measure a selected channel against the complete native trace for the same question."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import random
import statistics
import subprocess
import tempfile
import time

from benchmark import Counts, measure
from compare import wire
from model_trials import MODEL, OPTIONS, api
from omnis_view import EXE, ROOT
from test_channels import fn
from channel_view import select_channel
from wait_trials import score


KEYS = ("accepted", "handedOff", "read", "recovered", "close")
ANSWERS = {
    "dinner": (2, 0, 2, 0, "closed"),
    "direct": (0, 2, 2, 0, "closed"),
    "buffered-cancel": (1, 0, 0, 1, "peer_cancelled"),
    "parked-cancel": (0, 0, 0, 0, "peer_cancelled"),
    "direct-committed-cancel": (0, 1, 1, 0, "peer_cancelled"),
}
SEEDS = (17, 29)
MODES = ("full", "facts")
RULE = ("For only the specified channel of one completed Omnis trace, return its counts of buffered "
        "acceptances, direct handoffs, reads and recoveries, and the observed close reason. "
        "Use unobserved if there is no close event. A permit or a park does not deliver a value.")
SCHEMA = {"type":"object","properties":{k:{"type":"string" if k=="close" else "integer"} for k in KEYS},
          "required":list(KEYS),"additionalProperties":False}


def prepare_sizes(out):
    for n in (1, 16, 96):
        body = [f"loop mode:times count:{n}\n@-1 const rx value:propagate(channel.open<boolean>())"
                "\n@-2 const ready value:propagate(channel.arm(rx))"
                "\n@-3 const sent value:propagate(channel.send(channel.sender(rx),false))"
                "\n@-4 const got value:propagate(channel.receive(rx))"
                "\n@-5 const closed0 value:propagate(channel.close(rx))",f"return ok({n})"]
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            source = Path(tmp)/"main.omni"
            source.write_text(fn(1,"main",[],"result<integer,channel.error>",body),encoding="utf8")
            raw = subprocess.run([EXE,"trace-tasks",source],capture_output=True,check=True,timeout=30).stdout
        assert json.loads(raw.splitlines()[-1])["value"] == f"성공({n})"
        (out/f"size-{n}.jsonl").write_bytes(raw)


def sample(out, name, mode):
    raw = (out/(name+".jsonl")).read_bytes()
    number = int(name.split("-")[1]) if name.startswith("size-") else 1
    digest = hashlib.sha256(raw).hexdigest()
    request = {"tool":"trace_channel" if mode=="facts" else "read_trace",
               "captureSha256":digest}
    if mode == "full":
        packet = list(map(json.loads,raw.splitlines()))
    else:
        request["channel"] = number
        packet = select_channel(io.BytesIO(raw),number,expected_digest=digest)
    return number, request, packet


def counts_for_cases(out, count):
    rows = {}
    expected = {**ANSWERS, **{f"size-{s}":(1,0,1,0,"closed") for s in (1,16,96)}}
    for name, answer in expected.items():
        modes = {}
        for mode in MODES:
            measures = []
            for _ in range(3):
                (number,request,data), stats = measure(lambda:sample(out,name,mode))
                measures.append(stats)
                if mode == "facts":
                    assert tuple(data[k] for k in KEYS) == answer
            modes[mode] = {"replyTokens":count(wire(data)),"requestAndReplyTokens":count(wire([request,data])),
                           "lookup":measures}
        raw = (out/(name+".jsonl")).read_bytes()
        detail = select_channel(io.BytesIO(raw),number,details=True)
        assert detail["events"] == [[i,r] for i,r in enumerate(map(json.loads,raw.splitlines()),1)
                                    if r.get("channel")==number]
        assert tuple(detail[k] for k in KEYS)==answer
        rows[name] = {"wanted":dict(zip(KEYS,answer)),**modes}
    return rows


def check_rejections(out):
    raw=(out/"direct.jsonl").read_bytes()
    rows=raw.splitlines(keepends=True)
    read=next(i for i,line in enumerate(rows) if json.loads(line)["event"]=="channel-read")
    scenarios=[(rows,0,None),(rows,2,None),(rows,1,"0"*64),(rows[:-1],1,None),
               (rows+rows[-1:],1,None),(rows[:read]+rows[read+1:],1,None),
               ([rows[0],*rows],1,None)]
    for lines,number,fingerprint in scenarios:
        try:
            select_channel(lines,number,expected_digest=fingerprint)
        except ValueError:
            continue
        raise AssertionError("invalid address, altered record or incomplete trace accepted")
    return len(scenarios)


def model_job(out, name, mode, seed, count):
    (number, request, data), lookup = measure(lambda:sample(out,name,mode))
    question = f"연결 {number}의 한 칸 접수, 직접 인계, 수신, 회수 횟수와 종료 사유를 알려줘."
    return trace_question(name,mode,seed,count,request,data,lookup,question,RULE,SCHEMA,dict(zip(KEYS,ANSWERS[name])))


def trace_question(name,mode,seed,count,request,data,lookup,question,rule,schema,wanted):
    messages = [{"role":"system","content":rule},{"role":"user","content":question+"\n"+wire(data)}]
    exchange = [request,data]
    attempts = []
    start = time.perf_counter()
    for _ in range(2):
        body = {"model":MODEL,"messages":messages.copy(),"options":{**OPTIONS,"seed":seed},
                "format":schema,"keep_alive":"10m","stream":False}
        assert count(wire(body))["qwen"]+OPTIONS["num_predict"]+64 < OPTIONS["num_ctx"]
        response = api("/api/chat",body)
        reply = response["message"]["content"]
        ok = score(reply,wanted)
        attempts.append({"reply":reply,"correct":ok,"input":response["prompt_eval_count"],"output":response["eval_count"]})
        exchange.extend([body,response["message"],{"verified":ok}])
        if ok:
            break
        messages.extend([{"role":"assistant","content":reply},{"role":"user","content":"검산 결과가 다릅니다. 다시 답해주세요."}])
    elapsed = time.perf_counter()-start+lookup["wall_ms"]/1000
    sizes = [count(wire(x)) for x in exchange]
    return {"case":name,"seed":seed,"mode":mode,"attempts":attempts,"seconds":elapsed,"lookup":lookup,
            "exchangeTokens":{k:sum(s[k] for s in sizes) for k in sizes[0]}}


def summarize(rows, answers=ANSWERS, keys=KEYS):
    expected = {(name,mode,seed) for name in answers for mode in MODES for seed in SEEDS}
    assert len(rows)==len(expected) and {(r["case"],r["mode"],r["seed"]) for r in rows}==expected
    for r in rows:
        wanted=dict(zip(keys,answers[r["case"]]))
        assert all(score(a["reply"],wanted)==a["correct"] for a in r["attempts"])
        assert len(r["attempts"]) == (1 if r["attempts"][0]["correct"] else 2)
    summary = {}
    for mode in MODES:
        group=[r for r in rows if r["mode"]==mode]
        correct=sum(r["attempts"][-1]["correct"] for r in group)
        tokens=sum(a["input"]+a["output"] for r in group for a in r["attempts"])
        summary[mode]={"trials":len(group),"correct":correct,"retries":sum(len(r["attempts"])-1 for r in group),
                       "modelTokens":tokens,"modelTokensPerSuccess":tokens/correct if correct else None,
                       "exchangePerSuccess":{k:sum(r["exchangeTokens"][k] for r in group)/correct if correct else None
                                              for k in group[0]["exchangeTokens"]},
                       "medianSeconds":statistics.median(r["seconds"] for r in group)}
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True,help="directory containing the five test_channels captures")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--model",action="store_true")
    group.add_argument("--replay",action="store_true")
    args=parser.parse_args()
    out=args.out
    log=out/"model-trials.jsonl"
    summary=out/"model-summary.json"
    meta=out/"model-config.json"
    config={"rule":RULE,"schema":SCHEMA,"seeds":list(SEEDS),"options":OPTIONS,"model":MODEL,
            "captures":{k:hashlib.sha256((out/(k+".jsonl")).read_bytes()).hexdigest() for k in ANSWERS}}
    if args.replay:
        saved=json.loads(meta.read_bytes())
        assert all(saved[k]==v for k,v in config.items())
        assert summarize(list(map(json.loads,log.read_bytes().splitlines())))==json.loads(summary.read_bytes())
        print("Re-scored 20 model tasks.")
        return
    count=Counts()
    if not args.model:
        prepare_sizes(out)
        result=counts_for_cases(out,count)
        (out/"channel-costs.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        print("Verified 8 questions, 3 direct lookups each, every expanded event, and",
              check_rejections(out),"invalid inputs.")
        return
    config["installation"]=next(m for m in api("/api/tags")["models"] if m["name"]==MODEL)
    config["server"]=api("/api/version")
    if log.exists() and json.loads(meta.read_bytes()) != config:
        raise ValueError("saved trials belong to different inputs or model")
    meta.write_text(wire(config),encoding="utf8")
    rows=list(map(json.loads,log.read_bytes().splitlines())) if log.exists() else []
    done={(r["case"],r["mode"],r["seed"]) for r in rows}
    api("/api/chat",{"model":MODEL,"messages":[{"role":"user","content":"Return an empty JSON object."}],
                     "format":"json","stream":False,"options":OPTIONS})
    for seed in SEEDS:
        jobs=[(name,mode,seed) for name in ANSWERS for mode in MODES]
        random.Random(seed).shuffle(jobs)
        for job in jobs:
            if job not in done:
                row=model_job(out,*job,count)
                with log.open("a",encoding="utf8",newline="\n") as stream:
                    stream.write(wire(row)+"\n")
                rows.append(row)
    summary.write_text(json.dumps(summarize(rows),indent=2),encoding="utf8")
    print("Scored 20 model tasks.")


if __name__=="__main__":
    main()
