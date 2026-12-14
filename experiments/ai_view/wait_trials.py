"""Matched wait-source questions using an archived baseline and native captures."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import random
import statistics
import time

from benchmark import Counts, measure
from compare import wire
from model_trials import MODEL, OPTIONS, api
from wait_view import select_waits

CASES = ("size-1","size-16","size-96","dinner","two-pcs","failed","interrupted")
MODES = ("prior","full","selected")
SEEDS = (17,29)
RULE = ("The user selected a task ticket from a completed execution. Find the hierarchy path of its first "
        "observed wait statement and count park and read events targeting that ticket (not actor). "
        "Use outcome done, failed, cancelled, resource, child-failed, or unread if no read occurred. "
        "A producer may finish even when nobody read it. Return only the requested JSON.")
SCHEMA = {"type":"object","properties":{"path":{"type":"string"},"parks":{"type":"integer"},"reads":{"type":"integer"},
          "outcome":{"type":"string"}}, "required":["path","parks","reads","outcome"],"additionalProperties":False}


def prepare(out, case, mode):
    meta = json.loads((out/(case+"-control.json")).read_bytes())
    ticket = meta["ticket"]
    raw = (out/(case+".jsonl")).read_bytes()
    if mode == "prior":
        data = meta["control"]
    elif mode == "full":
        data = list(map(json.loads, raw.splitlines()))
    else:
        data = select_waits(io.BytesIO(raw), "ticket", ticket)
    request = {"tool":{"prior":"task_ticket_events_and_compact_source","full":"read_wait_capture","selected":"select_waits"}[mode],
               "capture":meta["control"]["events"]["sha256"] if mode=="prior" else hashlib.sha256(raw).hexdigest()}
    if mode!="full":
        request["ticket"] = ticket
    return ticket, meta["wanted"], request, data


def score(reply, wanted):
    try:
        return json.dumps(json.loads(reply),sort_keys=True)==json.dumps(wanted,sort_keys=True)
    except ValueError:
        return False


def run_case(out, case, mode, seed, count):
    (ticket,wanted,request,data), lookup = measure(lambda:prepare(out,case,mode))
    question = f"작업표 {ticket}의 첫 기다림 문장 번호, 멈춘 횟수, 읽은 횟수, 읽은 결과를 알려줘."
    messages = [{"role":"system","content":RULE},{"role":"user","content":question+"\n"+wire(data)}]
    exchange = [request,data]
    attempts = []
    started = time.perf_counter()
    for attempt in range(2):
        body = {"model":MODEL,"messages":messages.copy(),"format":SCHEMA,"stream":False,"keep_alive":"15m",
                "options":{**OPTIONS,"seed":seed}}
        # Reject a comparison that would silently drop part of its evidence.
        if count(wire(body))["qwen"] + OPTIONS["num_predict"] + 64 >= OPTIONS["num_ctx"]:
            raise ValueError("trial exceeds model context")
        answer = api("/api/chat",body)
        reply = answer["message"]["content"]
        good = score(reply,wanted)
        attempts.append({"reply":reply,"correct":good,"input":answer["prompt_eval_count"],"output":answer["eval_count"],
                         "model_ns":answer["total_duration"]})
        exchange.extend([body,answer["message"],{"verified":good}])
        if good or attempt==1:
            break
        messages.extend([{"role":"assistant","content":reply},{"role":"user","content":"검산 결과가 다릅니다. 한 번 다시 답해주세요."}])
    seconds = time.perf_counter()-started + lookup["wall_ms"]/1000
    # Count application messages at both interfaces; inference token counts are reported independently.
    sizes = [count(wire(piece)) for piece in exchange]
    return {"case":case,"mode":mode,"seed":seed,"ticket":ticket,"wanted":wanted,"attempts":attempts,
            "packetTokens":count(wire(data)),"exchangeTokens":{k:sum(s[k] for s in sizes) for k in sizes[0]},
            "seconds":seconds,"lookup":lookup}


def summarize(records):
    if {(r["case"],r["mode"],r["seed"]) for r in records}!={(c,m,s) for c in CASES for m in MODES for s in SEEDS} or len(records)!=len(CASES)*len(MODES)*len(SEEDS):
        raise ValueError("incomplete or repeated trials")
    summary = {}
    for mode in MODES:
        group = [r for r in records if r["mode"]==mode]
        for r in group:
            assert all(score(a["reply"],r["wanted"])==a["correct"] for a in r["attempts"])
            assert len(r["attempts"])==(1 if r["attempts"][0]["correct"] else 2)
        first = sum(r["attempts"][0]["correct"] for r in group)
        successes = sum(r["attempts"][-1]["correct"] for r in group)
        tokens = sum(a["input"]+a["output"] for r in group for a in r["attempts"])
        summary[mode] = {"runs":len(group),"first":first,"successes":successes,"retries":len(group)-first,
                         "modelTokens":tokens,"modelTokensPerSuccess":tokens/successes if successes else None,
                         "medianSeconds":statistics.median(r["seconds"] for r in group),
                         "exchangePerSuccess":{k:sum(r["exchangeTokens"][k] for r in group)/successes if successes else None
                                              for k in group[0]["exchangeTokens"]}}
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--replay",action="store_true")
    args = parser.parse_args()
    out = args.out
    log = out/"model-trials.jsonl"
    fingerprint = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for c in CASES for p in
                   (out/(c+".jsonl"),out/(c+"-control.json"))}
    config = {"captures":fingerprint,"driver":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "rule":RULE,"schema":SCHEMA,"model":MODEL,"options":OPTIONS,"seeds":SEEDS}
    meta = out/"model-config.json"
    if args.replay:
        saved = json.loads(meta.read_bytes())
        assert all(saved[k]==v for k,v in json.loads(wire(config)).items())
        records = list(map(json.loads,log.read_bytes().splitlines()))
        for r in records:
            assert r["wanted"]==prepare(out,r["case"],r["mode"])[1]
        assert summarize(records)==json.loads((out/"model-summary.json").read_bytes())
        print("Re-scored",len(records),"model trials.")
        return
    config["installation"] = next(x for x in api("/api/tags")["models"] if x["name"]==MODEL)
    config["server"] = api("/api/version")
    if meta.exists() and json.loads(meta.read_bytes())!=json.loads(wire(config)):
        raise ValueError("settings or evidence changed")
    meta.write_text(wire(config),encoding="utf8")
    count = Counts()
    records = list(map(json.loads,log.read_bytes().splitlines())) if log.exists() else []
    done = {(r["case"],r["mode"],r["seed"]) for r in records}
    api("/api/chat",{"model":MODEL,"messages":[{"role":"user","content":"Return an empty JSON object."}],
                     "format":"json","stream":False,"options":OPTIONS})
    for seed in SEEDS:
        jobs = [(c,m,seed) for c in CASES for m in MODES]
        random.Random(seed).shuffle(jobs)
        for job in jobs:
            if job in done:
                continue
            row = run_case(out,*job,count)
            with log.open("a",encoding="utf8",newline="\n") as stream:
                stream.write(wire(row)+"\n")
            records.append(row)
            print(*job,row["attempts"][-1]["correct"],flush=True)
    summary = summarize(records)
    (out/"model-summary.json").write_text(json.dumps(summary,indent=2),encoding="utf8")
    print(summary)


if __name__=="__main__":
    main()
