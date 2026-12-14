"""Matched preselected edits where the caller gives a desired output but no replacement literal."""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import random
import tempfile

from compare import SELECTED_ARMS, wire
from fixtures import fixtures, package
from model_trials import MODEL, OPTIONS, api, perform
from omnis_view import EXE


def derived():
    base={c.name:c for c in fixtures()}
    return [
        replace(base["integer-loop"],new=12,after="120000",
                task="Change the selected increment so that main returns 120000. Keep the number of iterations unchanged."),
        replace(base["modules"],new=7,after="[17, 30]",
                task="Set the selected 경기 bonus so that 주함수 returns [17, 30]. Keep the players and 훈련 unchanged."),
        replace(base["97-functions"],new=126,after="25400",
                task="Set the selected f96 increment so that 주함수 returns 25400. Keep f1 and the iteration count unchanged."),
    ]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    seeds=[17,29]
    config={"suite":"preselected-derived","model":next(m for m in api("/api/tags")["models"] if m["name"]==MODEL),
            "server":api("/api/version"),"seeds":seeds,"options":OPTIONS,"retry_limit":1,
            "executable_sha256":hashlib.sha256(EXE.read_bytes()).hexdigest(),
            "runner_sha256":{p:hashlib.sha256(Path(__file__).with_name(p).read_bytes()).hexdigest()
                             for p in ("derived_trials.py","model_trials.py","compare.py","fixtures.py","omnis_view.py")}}
    meta=args.out/"model-config.json"
    if meta.exists() and json.loads(meta.read_bytes())!=config:
        raise ValueError("model or runner changed; use another output directory")
    meta.write_text(json.dumps(config,indent=2),encoding="utf8")
    log=args.out/"model-trials.jsonl"
    done={(r["case"],r["arm"],r["seed"]) for r in map(json.loads,log.read_bytes().splitlines())} if log.exists() else set()
    with tempfile.TemporaryDirectory() as tmp:
        pkgs={}
        for case in derived():
            folder=Path(tmp)/case.name
            folder.mkdir()
            pkgs[case.name]=package(case,folder)
        api("/api/chat",{"model":MODEL,"messages":[{"role":"user","content":"Return an empty JSON object."}],
                        "format":"json","options":OPTIONS,"stream":False})
        for seed in seeds:
            jobs=[(case,arm) for case in derived() for arm in SELECTED_ARMS]
            random.Random(seed).shuffle(jobs)
            for case,arm in jobs:
                if (case.name,arm,seed) in done:
                    continue
                trial=perform(case,pkgs[case.name],arm,seed,True)
                with log.open("a",encoding="utf8",newline="\n") as stream:
                    stream.write(wire(trial)+"\n")
                print(case.name,arm,seed,trial["success"],flush=True)
    (args.out/"model-residency.json").write_text(wire(api("/api/ps")),encoding="utf8")


if __name__=="__main__":
    main()
