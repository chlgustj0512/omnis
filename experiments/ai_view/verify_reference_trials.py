"""Replay the recorded edits without a model and recompute cost and success from the raw exchanges."""
import argparse
import json
from pathlib import Path
import tempfile

from benchmark import Counts
from compare import wire
from reference_trials import MODELS, candidate, context, summarize
from review_reference_edits import EXE, ROOT, fixtures, packages, sha


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    out=parser.parse_args().out
    rows=[json.loads(line) for line in (out/"model-trials.jsonl").read_bytes().splitlines()]
    meta=json.loads((out/"model-config.json").read_bytes())
    assert meta["executable"]==sha(EXE.read_bytes())
    cases=fixtures()
    expected={(name,mode,model,seed) for name in cases for mode in ("full","focused") for model in MODELS for seed in meta["seeds"]}
    assert len(rows)==len(expected)==24 and {(r["case"],r["mode"],r["model"],r["seed"]) for r in rows}==expected
    count=Counts()
    responses=accepted=output_only=0
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work=Path(tmp)
        docs={}
        for name,case in cases.items():
            folder=work/name
            folder.mkdir()
            docs[name]=packages(folder,name,case)
        for i,row in enumerate(rows):
            name=row["case"]
            folder=work/f"attempts-{i}"
            folder.mkdir()
            pkg,answer=docs[name]
            traffic=row["traffic"]
            view,rev,opening=context(pkg,cases[name],row["mode"])
            assert rev==row["revision"] and traffic[:len(opening)]==opening
            messages=[item for item in traffic if "message" in item]
            requests=[item for item in traffic if "messages" in item]
            assert requests[0]["messages"][-1]["content"]==cases[name]["task"]+"\n"+wire(view)
            assert len(messages)==len(requests)==len(row["attempts"])
            assert all(r["model"]==row["model"] and r["options"]["seed"]==row["seed"] for r in requests)
            assert row["modelTokens"]==sum(m["prompt_eval_count"]+m["eval_count"] for m in messages)
            assert row["wire"]==count(wire(traffic))
            cursor=len(opening)
            for attempt,(message,stored) in enumerate(zip(messages,row["attempts"],strict=True)):
                receipt,checks=candidate(message["message"]["content"],pkg,answer,cases[name],name,folder,attempt)
                assert receipt==stored
                block=[requests[attempt],message,*checks,receipt]
                assert traffic[cursor:cursor+len(block)]==block
                cursor+=len(block)
                responses+=1
                accepted+=bool(checks and "receipt" in receipt)
                output_only+=bool("receipt" in receipt and receipt["receipt"]["expectedOutcomesMatch"] and not receipt["receipt"]["exactEdit"])
            assert cursor==len(traffic) and row["verified"]==row["attempts"][-1]["verified"]
            assert not any(a["verified"] for a in row["attempts"][:-1])
    assert json.loads((out/"model-summary.json").read_bytes())==summarize(rows)
    (out/"replay.json").write_text(json.dumps({"jobs":len(rows),"replayedResponses":responses,
        "nativeCandidates":accepted,"observedOutputOnly":output_only,"models":list(MODELS)},indent=2),encoding="utf8")
    print("Rescored",len(rows),"jobs and replayed",responses,"raw responses.")


if __name__=="__main__":
    main()
