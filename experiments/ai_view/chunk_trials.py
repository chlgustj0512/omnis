"""Compare native trace and deterministic file-read lookup on identical result questions."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import random

from benchmark import Counts, measure
from channel_trials import MODES, SEEDS, summarize, trace_question
from compare import wire
from file_lifetime import chunk_reads
from model_trials import MODEL, OPTIONS, api

KEYS = ("bytes", "ends", "errors", "last")
# Independent answers from controlled file lengths, forced error and cancellation.
ANSWERS = {"size-0":(0,1,0,"end"), "size-8193":(8193,1,0,"end"), "short":(19,1,0,"end"),
           "read-second":(4096,0,1,"error"), "cancel":(4096,0,0,"data"), "no-room":(0,0,0,"unobserved")}
RULE = ("For only the selected file ticket count bytes returned by all observed file-read-chunk operations, "
        "explicit end observations and OS read failures. Report the last read state as data, end, error or "
        "unobserved. A closed file or channel does not imply an end read. Return only the requested JSON.")
QUESTION = "파일표 2에서 읽은 총 바이트 수, 끝과 읽기 오류 횟수, 마지막 읽기 상태를 알려줘."
SCHEMA = {"type":"object","properties":{k:{"type":"string" if k=="last" else "integer"} for k in KEYS},
          "required":list(KEYS),"additionalProperties":False}

BUDGET_KEYS = ("bytes", "parks", "refusals", "peak")
BUDGET_ANSWERS = {"serial":(8193,3,0,4144), "mixed":(8193,0,0,4194), "relay":(8193,3,0,4144),
                  "refusal":(4096,1,1,4144), "eof-held":(4096,1,0,4144), "cancel":(3,0,0,4144)}
BUDGET_RULE = ("For the chosen file ticket, sum actual delivered file-read-chunk bytes and count only "
               "chunk-park and chunk-refused events. For peak return the highest reserved chunk bytes for "
               "the whole run. Channel parks, scratch probes and cancelled tasks do not deliver bytes.")
BUDGET_QUESTION = "파일표 2가 읽은 바이트 수와 조각 공간 대기·거절 횟수, 실행 전체의 최대 조각 보관량을 알려줘."
BUDGET_SCHEMA = {"type":"object","properties":{k:{"type":"integer"} for k in BUDGET_KEYS},
                 "required":list(BUDGET_KEYS),"additionalProperties":False}


def prepare(path, mode, digest, ticket=2):
    query={"tool":"read_trace" if mode=="full" else "file_chunk_reads","sha256":digest}
    if mode=="facts":
        query["ticket"]=ticket
        with path.open("rb") as stream:
            data=chunk_reads(stream,ticket,digest)
    else:
        raw=path.read_bytes()
        assert hashlib.sha256(raw).hexdigest()==digest
        data=list(map(json.loads,raw.splitlines()))
    return query,data


def verify_exchange(row,path,digest,ticket,question,rule,schema,count):
    query,data=prepare(path,row["mode"],digest,ticket)
    messages=[{"role":"system","content":rule},{"role":"user","content":question+"\n"+wire(data)}]
    exchange=[query,data]
    for attempt in row["attempts"]:
        body={"model":MODEL,"messages":messages.copy(),"options":{**OPTIONS,"seed":row["seed"]},
              "format":schema,"keep_alive":"10m","stream":False}
        reply={"role":"assistant","content":attempt["reply"]}
        exchange.extend([body,reply,{"verified":attempt["correct"]}])
        messages.extend([reply,{"role":"user","content":"검산 결과가 다릅니다. 다시 답해주세요."}])
    sizes=[count(wire(item)) for item in exchange]
    assert row["exchangeTokens"]=={key:sum(s[key] for s in sizes) for key in sizes[0]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--model",action="store_true",help="run the installed loopback model")
    parser.add_argument("--replay",action="store_true",help="verify saved replies without model access")
    suites=parser.add_mutually_exclusive_group()
    suites.add_argument("--budget",action="store_true",help="ask about memory reservations and ticket pressure")
    suites.add_argument("--cross-ticket",action="store_true",help="ask separately about two leases in the same capture")
    opts=parser.parse_args()
    out=opts.out
    budget=opts.budget or opts.cross_ticket
    if budget:
        keys,answers,rule,question,schema=BUDGET_KEYS,BUDGET_ANSWERS,BUDGET_RULE,BUDGET_QUESTION,BUDGET_SCHEMA
    else:
        keys,answers,rule,question,schema=KEYS,ANSWERS,RULE,QUESTION,SCHEMA
    if opts.cross_ticket:
        answers={"first":(4096,0,0,4144),"second":(0,1,1,4144)}
        tickets={"first":2,"second":3}
        paths={k:out/"two-readers.jsonl" for k in answers}
        out=out/"cross-ticket"
        out.mkdir(exist_ok=True)
    else:
        tickets={k:2 for k in answers}
        paths={k:out/(k+".jsonl") for k in answers}
    questions={k:question.replace("파일표 2",f"파일표 {t}") for k,t in tickets.items()}
    digests={k:hashlib.sha256(p.read_bytes()).hexdigest() for k,p in paths.items()}
    cfg={"model":MODEL,"options":OPTIONS,"seeds":SEEDS,"question":question,"rule":rule,
         "schema":schema,"captures":digests}
    if opts.cross_ticket:
        cfg.update(tickets=tickets,question=questions)
    meta, log, summary=(out/f for f in ("model-config.json","model-trials.jsonl","model-summary.json"))
    if opts.replay:
        saved=json.loads(meta.read_bytes())
        assert all(saved[k]==v for k,v in json.loads(wire(cfg)).items())
        rows=list(map(json.loads,log.read_bytes().splitlines()))
        if budget:
            count=Counts()
            for row in rows:
                name=row["case"]
                verify_exchange(row,paths[name],digests[name],tickets[name],questions[name],rule,schema,count)
        assert summarize(rows,answers,keys)==json.loads(summary.read_bytes())
        print(f"Verified {len(rows)} model tasks, replies and aggregate costs.")
        return
    count=Counts()
    if not opts.model:
        samples={}
        for name,path in paths.items():
            modes={}
            for mode in MODES:
                times=[]
                for _ in range(3):
                    (query,data),stats=measure(lambda:prepare(path,mode,digests[name],tickets[name]))
                    times.append(stats)
                if mode=="facts":
                    last=data["lastRead"]
                    answer=data["readBytes"],data["reads"]["end"],data["reads"]["error"],last["state"] if isinstance(last,dict) else last
                    if budget:
                        pressure=data["chunkBudget"]
                        answer=data["readBytes"],pressure["ticketParks"],pressure["ticketRefusals"],pressure["runPeakBytes"]
                        evidence=pressure["lastPressure"]
                        if evidence:
                            event=json.loads(path.read_bytes().splitlines()[evidence["line"]-1])
                            assert event["ticket"]==tickets[name] and all(event[k]==evidence[k] for k in ("event","offset"))
                    assert answer==answers[name]
                    if isinstance(last,dict):
                        event=json.loads(path.read_bytes().splitlines()[last["line"]-1])
                        assert all(event[key]==last[key] for key in ("state","offset","bytes","osCode"))
                sizes=[count(wire(x)) for x in (query,data)]
                modes[mode]={"requestPlusReply":{k:sizes[0][k]+sizes[1][k] for k in sizes[0]},
                             "replyTokens":sizes[1],"processSamples":times}
            samples[name]=modes
        (out/"lookup.json").write_text(json.dumps(samples,indent=2),encoding="utf8")
        print(f"Verified {len(answers)} answers, three tokenizers, three timed samples per condition.")
        return
    cfg["installation"]=next(m for m in api("/api/tags")["models"] if m["name"]==MODEL)
    cfg["server"]=api("/api/version")
    if log.exists() and json.loads(meta.read_bytes())!=json.loads(wire(cfg)):
        raise ValueError("captures or model differ from previous measurements")
    meta.write_text(wire(cfg),encoding="utf8")
    rows=list(map(json.loads,log.read_bytes().splitlines())) if log.exists() else []
    done={(r["case"],r["mode"],r["seed"]) for r in rows}
    api("/api/chat",{"model":MODEL,"messages":[{"role":"user","content":"Return an empty JSON object."}],
                     "format":"json","options":OPTIONS,"stream":False})
    for seed in SEEDS:
        jobs=[(name,mode,seed) for name in answers for mode in MODES]
        random.Random(seed).shuffle(jobs)
        for name,mode,seed in jobs:
            if (name,mode,seed) in done:
                continue
            (query,data),lookup=measure(lambda:prepare(paths[name],mode,digests[name],tickets[name]))
            row=trace_question(name,mode,seed,count,query,data,lookup,questions[name],rule,schema,dict(zip(keys,answers[name])))
            with log.open("a",encoding="utf8",newline="\n") as stream:
                stream.write(wire(row)+"\n")
            rows.append(row)
    summary.write_text(json.dumps(summarize(rows,answers,keys),indent=2),encoding="utf8")
    print(f"Scored {len(rows)} matched local model tasks.")


if __name__=="__main__":
    main()
